# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""备用行情数据源：akshare → 腾讯ifzq → 新浪 → 东财 逐级回退，并对齐 DB 既有后复权口径。

触发时机：engine._bs_fetch_batch 的 try/except（仅当 baostock 拉取失败时调用）。
红线保证：
  - baostock 成功路径零改动；
  - 回退写入值经"锚点因子校准"对齐到 stock_daily 既有后复权序列，避免口径跳变。

校准原理：
  1. 取备用源"不复权"原始价（akshare adjust="" / 腾讯 day / 新浪 / 东财 fqt=0）；
  2. 锚点 = stock_daily 中该标的 backfill 起始日前最近一根 K 线的后复权收盘价；
  3. 因子 k = 锚点DB后复权收盘 / 锚点日备用源不复权收盘；
  4. 回退行 OHLC 全部 × k；量统一为"股"（手×100）；成交额各源未必提供，缺省置 0。
  ⚠️ 需人工确认：
  - 各数据商后复权因子基准不同（实测 000001：东财/DB≈1.30、腾讯/DB≈1.57 且随时间微漂移），
    本模块用锚点法消除量纲差异；跨除权日的成交量口径漂移对应急回退可接受；
  - 东财 push2his 在本服务器被网络阻断（2026-10-26 验证 000），保留为最后一级；
  - 新浪仅支持最近约 30 根，无法覆盖长区间，仅作短窗口兜底；
  - 若锚点缺失（新股无历史行）则 k=1 直出不复权原值，该行口径与库不一致（日志标记）。
"""
import logging
import os
import sqlite3

import requests

logger = logging.getLogger("backup_source")

_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
       "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36")


def _env(key: str, default: str) -> str:
    v = os.environ.get(key, "")
    if v:
        return v
    try:
        p = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env")
        with open(p, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line.startswith(key + "="):
                    return line[len(key) + 1:].strip()
    except Exception:
        pass
    return default


def _ymd(d: str) -> str:
    return str(d).replace("-", "")


def _pfix(code: str) -> str:
    """裸 6 位代码 → 交易所前缀（腾讯/新浪）。"""
    if code.startswith(("6", "9")):
        return "sh"
    if code.startswith(("4", "8")):
        return "bj"
    return "sz"


def _get(url: str, headers: dict | None = None, **kw) -> requests.Response:
    merged = {"User-Agent": _UA}
    if headers:
        merged.update(headers)
    last = None
    for i in range(3):
        try:
            r = requests.get(url, timeout=20, headers=merged, **kw)
            r.raise_for_status()
            return r
        except Exception as exc:
            last = exc
            logger.warning("HTTP 重试 %d/%d %s: %s", i + 1, 3, url[:80], exc)
    raise last


def _ak_raw(symbol: str, start: str, end: str) -> list:
    import akshare as ak
    df = ak.stock_zh_a_hist(symbol=symbol, period="daily",
                            start_date=_ymd(start), end_date=_ymd(end), adjust="")
    out = []
    for _, r in df.iterrows():
        out.append([str(r["日期"])[:10],
                    float(r["开盘"]), float(r["最高"]), float(r["最低"]), float(r["收盘"]),
                    int(r["成交量"]) * 100, float(r["成交额"])])
    return out


def _tx_raw(symbol: str, start: str, end: str) -> list:
    """腾讯 ifzq 不复权日K：["day"] 元素 [date, open, close, high, low, volume(手)]。"""
    pfx = _pfix(symbol)
    url = ("https://web.ifzq.gtimg.cn/appstock/app/fqkline/get"
           f"?param={pfx}{symbol},day,{start},{end},800,")
    data = _get(url).json()
    node = ((data.get("data") or {}).get(f"{pfx}{symbol}") or {})
    bars = node.get("day") or []
    out = []
    for b in bars:
        if not b or len(b) < 6:
            continue
        out.append([b[0], float(b[1]), float(b[3]), float(b[4]), float(b[2]),
                    int(float(b[5])) * 100, 0.0])   # day: date,开,收,高,低,量(手)
    return out


def _sina_raw(symbol: str, start: str, end: str) -> list:
    """新浪 kline（仅最近 ~30 根，不复权，volume 就是股）。"""
    pfx = _pfix(symbol)
    url = ("https://money.finance.sina.com.cn/quotes_service/api/json_v2.php/"
           f"CN_MarketData.getKLineData?symbol={pfx}{symbol}&scale=240&ma=no&datalen=30")
    data = _get(url, headers={"Referer": "https://finance.sina.com.cn"}).json()
    out = []
    for r in data or []:
        d = str(r.get("day", ""))[:10]
        if d < start or d > end:
            continue
        out.append([d, float(r["open"]), float(r["high"]), float(r["low"]),
                    float(r["close"]), int(float(r["volume"])), 0.0])
    return out


def _em_raw(symbol: str, start: str, end: str) -> list:
    """东财不复权日K（fqt=0）——本服务器网络阻断时不可用，保留最后一级。"""
    mkt = "1" if symbol.startswith(("6", "9")) else "0"
    url = ("https://push2his.eastmoney.com/api/qt/stock/kline/get"
           f"?secid={mkt}.{symbol}&klt=101&fqt=0"
           "&fields1=f1,f2,f3,f4,f5,f6"
           "&fields2=f51,f52,f53,f54,f55,f56,f57,f58,f59,f60,f61"
           f"&beg={_ymd(start)}&end={_ymd(end)}")
    data = _get(url).json()
    klines = (data.get("data") or {}).get("klines") or []
    out = []
    for line in klines:
        p = line.split(",")   # f51日期,f52开,f53收,f54高,f55低,f56量(手),f57额(元)
        out.append([p[0], float(p[1]), float(p[3]), float(p[4]),
                   float(p[2]), int(float(p[5])) * 100, float(p[6])])
    return out


_SOURCES = [
    ("akshare", _ak_raw),
    ("tencent", _tx_raw),
    ("sina", _sina_raw),
    ("eastmoney", _em_raw),
]


def _fetch_raw(symbol: str, start: str, end: str) -> list:
    last_exc = None
    for name, fn in _SOURCES:
        try:
            rows = fn(symbol, start, end)
            if rows:
                logger.info("备用源命中: %s (%d 条)", name, len(rows))
                return rows
            raise RuntimeError(f"{name} 返回空")
        except Exception as exc:
            logger.warning("备用源 %s 失败: %s", name, exc)
            last_exc = exc
    raise RuntimeError(f"所有备用源均失败: {last_exc}")


def fetch_kline_hfq(symbol: str, start: str, end: str) -> list:
    """备用源回退主入口：返回与 baostock worker 行格式一致的已校准行。

    行格式：[symbol, date, open, high, low, close, volume(股), amount(元)]
    价格已按 stock_daily 既有后复权基准校准（锚点因子法）。
    """
    db = _env("DB_PATH", os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "sequoia_v2.db"))
    anchor = None
    conn = sqlite3.connect(db, timeout=15)
    try:
        anchor = conn.execute(
            "SELECT date, close FROM stock_daily WHERE symbol=? AND date < ? "
            "ORDER BY date DESC LIMIT 1", (symbol, start)).fetchone()
    finally:
        conn.close()

    lo = anchor[0] if anchor else start
    raw = _fetch_raw(symbol, lo, end)

    k = 1.0
    if anchor:
        a_raw_close = next((r[4] for r in raw if r[0] == anchor[0]), None)
        if a_raw_close and a_raw_close > 0:
            k = anchor[1] / a_raw_close
        else:
            logger.warning("[%s] 锚点日 %s 在备用源缺失，k=1 直出不复权原值（口径与库可能不一致）",
                          symbol, anchor[0])

    out = [[symbol, d, o * k, h * k, l * k, c * k, v, amt]
           for (d, o, h, l, c, v, amt) in raw if d >= start]
    if not out:
        raise RuntimeError(f"{symbol} 备用源在 {start}~{end} 无数据")
    logger.info("[%s] 备用源回退完成: k=%.6f, %d 条 (%s~%s)", symbol, k, len(out), start, end)
    return out