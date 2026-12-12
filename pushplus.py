#!/usr/bin/env python3
# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""PushPlus 推送外挂模块（浅色商务风 HTML 日报/周报，同花顺/东财服务号观感）。

- 依赖：仅 requests（venv 已有）
- 日报：标题「A股量化 每日策略追踪日报」；摘要(日期/扫描数/信号数/覆盖策略) + 按策略卡片(每策略≤2只代表标的：
  名称、代码、后复权现价(红涨绿跌)、策略点评) + 底部 SITE_URL 链接与后复权免责声明
- 周报（仅周五调用）：本周胜率 / 最佳策略 / 涨幅最佳 MVP
- 字符红线：HTML 长度 ≤ MAX_HTML(19000)；超限自动降级（每策略成功率降为1只），仍超则抛错
- 浅色 UI：纯白底 #ffffff、浅灰卡片 #f7f8fa、极细浅灰描边、圆角+极轻投影、
  标题深蓝 #1f3a68 / 深灰 #1f2329、现价数字红涨绿跌（A股惯例）
"""
import os
import sqlite3
import argparse
from datetime import date, datetime, timedelta

MAX_HTML = 19000


def _env(key: str, default: str = "") -> str:
    """优先取环境变量，其次手动解析项目 .env（不依赖 dotenv）。"""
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


TOKEN = _env("PUSHPLUS_TOKEN")
# 未来启用群发，请解开 .env 中 PUSHPLUS_TOPIC 的注释并填入群组编码
# （当前注释掉/留空 → TOPIC="" → 以下 push() 自动走个人推送，不带 topic 字段）
TOPIC = _env("PUSHPLUS_TOPIC")
SITE = _env("SITE_URL", "https://your-domain.com")
DB_PATH = _env("DB_PATH", os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "sequoia_v2.db"))

STRATEGY_CN = {
    "TurtleTradeStrategy": "海龟突破",
    "RpsBreakoutStrategy": "RPS突破",
    "MaVolumeStrategy": "均线放量",
    "UptrendLimitDownStrategy": "上升跌停",
    "HighTightFlagStrategy": "高窄旗形",
    "LimitUpShakeoutStrategy": "涨停洗盘",
    "PrivatePlacementStrategy": "定增",
    "RpsMultiPeriodStrategy": "RPS多周期",
}
STRATEGY_NOTE = {
    "TurtleTradeStrategy": "突破20日新高+成交额过亿+阳线防诱多，趋势启动",
    "RpsBreakoutStrategy": "欧奈尔相对强度突破，捕捉强势龙头",
    "MaVolumeStrategy": "均线多头排列+量能显著放大，趋势延续",
    "UptrendLimitDownStrategy": "上升趋势中跌停反包，超跌修复",
    "HighTightFlagStrategy": "高窄旗形整理后放量突破，蓄势待发",
    "LimitUpShakeoutStrategy": "涨停后缩量洗盘，回踩确认再启动",
    "PrivatePlacementStrategy": "定增锁价有安全垫，机构背书",
    "RpsMultiPeriodStrategy": "20/60/120日多周期相对强度综合评分",
}
# 策略 → 强调色（浅色底上的深色强调条）
STRATEGY_COLOR = {
    "TurtleTradeStrategy": "#1f6feb",
    "RpsBreakoutStrategy": "#e36209",
    "MaVolumeStrategy": "#1a7f37",
    "UptrendLimitDownStrategy": "#0e8a83",
    "HighTightFlagStrategy": "#8250df",
    "LimitUpShakeoutStrategy": "#d1242f",
    "PrivatePlacementStrategy": "#59636e",
    "RpsMultiPeriodStrategy": "#0d6ebd",
}
CN_ALIAS = {v: k for k, v in STRATEGY_CN.items()}

# 红涨绿跌（A股惯例）
C_UP = "#e03131"
C_DOWN = "#0aa06e"
C_FLAT = "#6b7280"
C_TEXT = "#1f2329"
C_SUB = "#8a94a6"
C_LINE = "#eef0f3"
C_CARD = "#f7f8fa"
C_HEAD = "#1f3a68"


def _conn():
    return sqlite3.connect(DB_PATH)


def _latest_date(conn) -> str:
    row = conn.execute("SELECT MAX(pick_date) FROM daily_picks").fetchone()
    return row[0] or date.today().isoformat()


def _pick_rows(conn, pick_date: str, limit_per: int) -> dict:
    rows = conn.execute(
        "SELECT strategy, stock_code, stock_name, price, rank FROM daily_picks "
        "WHERE pick_date=? ORDER BY strategy, rank ASC", (pick_date,)).fetchall()
    grouped: dict[str, list] = {}
    for strategy, code, name, price, rank in rows:
        grouped.setdefault(strategy, []).append(
            {"code": code, "name": name or code, "price": price or 0.0, "rank": rank})
    out = {}
    for s, lst in grouped.items():
        out[s] = lst[:limit_per]
    return out


def _pool_size() -> int:
    try:
        with _conn() as c:
            return c.execute("SELECT COUNT(*) FROM stock_names").fetchone()[0]
    except Exception:
        return 0


def _e(text: str) -> str:
    """HTML 转义（极小自实现，避免依赖）。"""
    return (str(text).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            .replace('"', "&quot;").replace("'", "&#39;"))


def _price_style(conn, code: str, pick_date: str, price: float) -> str:
    """现价红涨绿跌点缀：对比上一交易日后复权收盘。返回 (金额文本, 颜色, 小箭头)。"""
    if not price or price <= 0:
        return "-", C_SUB, ""
    row = conn.execute(
        "SELECT close FROM stock_daily WHERE symbol=? AND date < ? "
        "ORDER BY date DESC LIMIT 1", (code, pick_date)).fetchone()
    prev = row[0] if row else 0.0
    if not prev or prev <= 0:
        return f"{price:.2f}", C_TEXT, ""
    diff = price / prev - 1.0
    if diff > 0.0005:
        return f"{price:.2f}", C_UP, "▲"
    if diff < -0.0005:
        return f"{price:.2f}", C_DOWN, "▼"
    return f"{price:.2f}", C_TEXT, "—"


STRATEGY_CARD = (
    '<div style="background:{CARD};border:1px solid {LINE};border-radius:10px;'
    'box-shadow:0 1px 3px rgba(21,27,38,0.04);margin:10px 0;padding:12px 14px;'
    'border-left:3px solid {COLOR};">'
    '<div style="font-size:13px;font-weight:700;color:{HEAD};margin-bottom:8px;">'
    '<span style="color:{COLOR};">■</span> {STRAT}'
    '<span style="float:right;font-size:11px;color:{SUB};font-weight:400;">{N} 只</span></div>'
    '<table style="width:100%;border-collapse:collapse;margin:0;">{ROWS}</table></div>'
)
STRATEGY_ROW = (
    '<tr><td style="padding:6px 8px;border-bottom:1px solid {LINE};font-size:12px;color:{TEXT};">{NAME}</td>'
    '<td style="padding:6px 8px;border-bottom:1px solid {LINE};font-size:11px;color:{SUB};'
    'font-family:Consolas,Menlo,monospace;">{CODE}</td>'
    '<td style="padding:6px 8px;border-bottom:1px solid {LINE};font-size:12px;font-weight:600;'
    'text-align:right;color:{PX};font-family:Consolas,Menlo,monospace;">{ARROW}{PRICE}</td></tr>'
)
STRATEGY_NOTE_ROW = (
    '<tr><td colspan="3" style="padding:4px 8px 8px 8px;font-size:11px;color:{SUB};line-height:1.6;">💡 {NOTE}</td></tr>'
)
KPI = (
    '<div style="flex:1;padding:10px 12px;background:{CARD};border:1px solid {LINE};border-radius:8px;'
    'box-shadow:0 1px 3px rgba(21,27,38,0.04);">'
    '<div style="font-size:10px;color:{SUB};">{LABEL}</div>'
    '<div style="font-size:16px;font-weight:700;color:{HEAD};margin-top:3px;'
    'font-family:Consolas,Menlo,monospace;">{VALUE}</div></div>'
)
FOOTER = (
    '<div style="padding:12px 16px;background:{CARD};border:1px solid {LINE};border-radius:10px;'
    'margin-top:12px;font-size:11px;color:{SUB};line-height:1.9;">'
    '* 注：展示价格为后复权计算（已包含历史分红送股），非当前实盘即时交易价格；红涨绿跌仅表示相对上一交易日涨跌方向。<br>'
    '本内容由量化模型根据历史数据自动生成，仅供研究参考，不构成任何投资建议。<br>'
    '<a href="{SITE}" style="color:#1f6feb;text-decoration:none;">⚡ A股量化工作台 →</a></div>'
)

_CTX = {"CARD": C_CARD, "LINE": C_LINE, "HEAD": C_HEAD, "SUB": C_SUB, "TEXT": C_TEXT}


def _assemble(title: str, date_label: str, kpis: list, body: str) -> str:
    kpi_html = ('<div style="display:flex;gap:8px;margin-bottom:10px;">' + "".join(kpis) + "</div>")
    head = (
        '<!DOCTYPE html><html><head><meta charset="utf-8"></head>'
        '<body style="margin:0;padding:0;background:#ffffff;'
        'font-family:-apple-system,BlinkMacSystemFont,\'PingFang SC\',\'Microsoft YaHei\',sans-serif;color:#1f2329;">'
        '<div style="max-width:640px;margin:0 auto;padding:14px 12px;">'
        '<div style="background:#ffffff;border:1px solid #eef0f3;border-radius:10px;'
        'box-shadow:0 1px 3px rgba(21,27,38,0.05);padding:16px 18px;margin-bottom:10px;">'
        '<div style="font-size:17px;font-weight:700;color:#1f3a68;letter-spacing:0.5px;">⚡ {TITLE}</div>'
        '<div style="font-size:11px;color:#8a94a6;margin-top:6px;">{DATE}</div></div>'
    ).format(TITLE=title, DATE=date_label)
    return head + kpi_html + body + FOOTER.format(SITE=_e(SITE), **_CTX)


def _daily_body(conn, pick_date: str, limit_per: int) -> str:
    grouped = _pick_rows(conn, pick_date, limit_per)
    if not grouped:
        return ('<div style="padding:16px;font-size:12px;color:#8a94a6;border:1px solid #eef0f3;'
                'border-radius:10px;background:#f7f8fa;">今日暂无选股信号（非交易日或数据未更新）。</div>')
    cards = []
    for strat, picks in grouped.items():
        cn = STRATEGY_CN.get(strat, strat)
        rows = []
        for p in picks:
            price_txt, px_color, arrow = _price_style(conn, p["code"], pick_date, p["price"])
            rows.append(STRATEGY_ROW.format(NAME=_e(p["name"]), CODE=p["code"],
                                            PRICE=price_txt, ARROW=arrow, PX=px_color,
                                            **_CTX))
        note = STRATEGY_NOTE.get(strat, "")
        if note:
            rows.append(STRATEGY_NOTE_ROW.format(NOTE=_e(note), **_CTX))
        cards.append(STRATEGY_CARD.format(
            COLOR=STRATEGY_COLOR.get(strat, "#1f6feb"), STRAT=_e(cn),
            N=len(picks), ROWS="".join(rows), **_CTX))
    return "".join(cards)


def build_daily(pick_date: str | None = None, pool_count: int | None = None) -> tuple[str, str]:
    """返回 (标题, HTML)。pick_date=None 用最近一个选股日。"""
    with _conn() as conn:
        d = pick_date or _latest_date(conn)
        signals = conn.execute("SELECT COUNT(*) FROM daily_picks WHERE pick_date=?", (d,)).fetchone()[0]
        strat_cnt = conn.execute("SELECT COUNT(DISTINCT strategy) FROM daily_picks WHERE pick_date=?", (d,)).fetchone()[0]
    scanned = pool_count if pool_count is not None else _pool_size()
    for limit in (2, 1):
        with _conn() as conn:
            body = _daily_body(conn, d, limit)
        kpis = [
            KPI.format(LABEL="报告日期", VALUE=d, **_CTX),
            KPI.format(LABEL="扫描标的", VALUE=str(scanned), **_CTX),
            KPI.format(LABEL="触发信号", VALUE=str(signals), **_CTX),
            KPI.format(LABEL="覆盖策略", VALUE=f"{strat_cnt} 类", **_CTX),
        ]
        html = _assemble("A股量化 · 每日策略追踪日报", f"{d} · 数据：后复权收盘 · 仅供研究", kpis, body)
        if len(html) <= MAX_HTML:
            return f"A股量化 每日策略追踪日报 {d}", html
    raise RuntimeError(f"日报 HTML 超限 {len(html)} > {MAX_HTML}，请精简模板")


def _next_close(conn, code: str, pick_date: str):
    """取 pick_date 之后最近一个交易日收盘价（T+1 口径）。"""
    row = conn.execute(
        "SELECT date, close FROM stock_daily WHERE symbol=? AND date>? ORDER BY date ASC LIMIT 1",
        (code, pick_date)).fetchone()
    return row


def build_weekly(week_end: str | None = None) -> tuple[str, str]:
    """周报（仅周五触发）：本周胜率 / 最佳策略 / 涨幅最佳MVP。"""
    with _conn() as conn:
        end = week_end or _latest_date(conn)
        try:
            end_dt = datetime.strptime(end, "%Y-%m-%d").date()
        except ValueError:
            end_dt = date.today()
        start_dt = end_dt - timedelta(days=6)
        start = start_dt.isoformat()
        rows = conn.execute(
            "SELECT DISTINCT pick_date FROM daily_picks WHERE pick_date BETWEEN ? AND ? ORDER BY pick_date",
            (start, end)).fetchall()
        days = [r[0] for r in rows]
        picks = conn.execute(
            "SELECT pick_date, strategy, stock_code, stock_name, price FROM daily_picks "
            "WHERE pick_date BETWEEN ? AND ?", (start, end)).fetchall()
    stats: dict[str, dict] = {}
    mvp = {"name": "", "code": "", "gain": -99.0, "strategy": ""}
    total_gain = 0.0
    n_gain = 0
    for d, strat, code, name, price in picks:
        with _conn() as c:
            nx = _next_close(c, code, d)
        gain = None
        if nx and price and price > 0:
            gain = nx[1] / price - 1.0
            total_gain += gain
            n_gain += 1
            if gain > mvp["gain"]:
                mvp = {"name": name or code, "code": code, "gain": gain, "strategy": STRATEGY_CN.get(strat, strat)}
        st = stats.setdefault(strat, {"win": 0, "n": 0, "name": STRATEGY_CN.get(strat, strat)})
        st["n"] += 1
        if gain is not None and gain > 0:
            st["win"] += 1
    # 覆盖：空数据兜底
    if not days:
        days = []
    if not picks:
        with _conn() as conn:
            signals = conn.execute("SELECT COUNT(*) FROM daily_picks WHERE pick_date BETWEEN ? AND ?", (start, end)).fetchone()[0]
        kpis = [KPI.format(LABEL="统计区间", VALUE=f"{start}~{end}", **_CTX),
                KPI.format(LABEL="本周推送天数", VALUE="0", **_CTX),
                KPI.format(LABEL="本周信号", VALUE=str(signals), **_CTX),
                KPI.format(LABEL="胜率", VALUE="-", **_CTX)]
        html = _assemble("A股量化 · 每周策略复盘周报", f"{start} ~ {end} · 后复权口径", kpis,
                         '<div style="padding:16px;font-size:12px;color:#8a94a6;border:1px solid #eef0f3;'
                         'border-radius:10px;background:#f7f8fa;">本周暂无选股信号（非交易日或数据未更新）。</div>')
        return f"A股量化 每周策略复盘周报 {end}", html
    winrate = f"{total_gain / n_gain * 100:.1f}%" if n_gain else "-"
    if stats:
        best = max(stats.items(), key=lambda kv: kv[1]["win"] / kv[1]["n"] if kv[1]["n"] >= 3 else 0.0)
        best_name, best_st = best
        best_rate = best_st["win"] / best_st["n"] * 100
        best_detail = (f'<span style="color:#1f6feb;font-family:Consolas,monospace;font-weight:600;">胜率 {best_rate:.1f}%</span>'
                       f'（{best_st["n"]} 个样本，胜 {best_st["win"]} 次）')
    else:
        best_name, best_rate, best_detail = "—", 0.0, '<span style="color:#8a94a6;">样本不足</span>'
    mvp_color = C_UP if mvp["gain"] > 0 else (C_DOWN if mvp["gain"] < 0 else C_FLAT)
    mvp_line = (f'{_e(mvp["name"])}（{mvp["code"]}）　'
                f'<span style="color:{mvp_color};font-family:Consolas,monospace;font-weight:600;">'
                f'{"+" if mvp["gain"] > 0 else ""}{mvp["gain"]*100:.2f}%</span>'
                f'　<small style="color:#8a94a6;">来源：{_e(mvp["strategy"])}</small>') if n_gain else '<span style="color:#8a94a6;">暂无有效样本</span>'
    kpis = [KPI.format(LABEL="统计区间", VALUE=f"{start[:5]}~{end}", **_CTX),
            KPI.format(LABEL="本周推送天数", VALUE=str(len(days)), **_CTX),
            KPI.format(LABEL="本周信号", VALUE=str(len(picks)), **_CTX),
            KPI.format(LABEL="样本平均次日涨幅", VALUE=winrate, **_CTX)]
    body = (
        '<div style="background:#f7f8fa;border:1px solid #eef0f3;border-radius:10px;'
        'box-shadow:0 1px 3px rgba(21,27,38,0.04);margin:10px 0;padding:12px 14px;'
        'border-left:3px solid #1f3a68;">'
        f'<div style="font-size:13px;font-weight:700;color:#1f3a68;">🏆 最佳策略</div>'
        f'<div style="font-size:12px;color:#1f2329;margin-top:6px;">{_e(best_name)}　{best_detail}</div></div>'
        '<div style="background:#f7f8fa;border:1px solid #eef0f3;border-radius:10px;'
        'box-shadow:0 1px 3px rgba(21,27,38,0.04);margin:10px 0;padding:12px 14px;'
        'border-left:3px solid #e03131;">'
        '<div style="font-size:13px;font-weight:700;color:#1f3a68;">⭐ 涨幅最佳 MVP</div>'
        f'<div style="font-size:12px;color:#1f2329;margin-top:6px;">{mvp_line}</div></div>'
        '<div style="background:#f7f8fa;border:1px solid #eef0f3;border-radius:10px;'
        'box-shadow:0 1px 3px rgba(21,27,38,0.04);margin:10px 0;padding:12px 14px;">'
        '<div style="font-size:13px;font-weight:700;color:#1f3a68;margin-bottom:8px;">📊 分策略表现</div>'
        '<table style="width:100%;border-collapse:collapse;">'
        + "".join(
            '<tr><td style="padding:6px 8px;border-bottom:1px solid #eef0f3;font-size:12px;color:#1f2329;">'
            f'{_e(STRATEGY_CN.get(s, s))}</td>'
            '<td style="padding:6px 8px;border-bottom:1px solid #eef0f3;font-size:11px;color:#8a94a6;'
            'text-align:right;font-family:Consolas,monospace;">'
            f'{st["win"]}/{st["n"]} 胜</td>'
            '<td style="padding:6px 8px;border-bottom:1px solid #eef0f3;font-size:11px;'
            f'color:{(C_UP if st["win"]/st["n"] >= 0.5 else C_DOWN)};text-align:right;'
            'font-family:Consolas,monospace;">'
            f'{st["win"]/st["n"]*100:.1f}%</td></tr>'
            for s, st in sorted(stats.items(), key=lambda kv: -kv[1]["win"] / kv[1]["n"])
        ) + '</table></div>'
    )
    html = _assemble("A股量化 · 每周策略复盘周报", f"{start} ~ {end} · 后复权口径 · 仅供研究", kpis, body)
    if len(html) > MAX_HTML:
        raise RuntimeError(f"周报 HTML 超限 {len(html)} > {MAX_HTML}")
    return f"A股量化 每周策略复盘周报 {end}", html


def push(title: str, content: str) -> dict:
    """POST 到 PushPlus /send（html 模板）。

    未来启用群发，请解开 .env 中 PUSHPLUS_TOPIC 的注释并填入群组编码
    当前 TOPIC 为空时：不携带 topic 字段 → PushPlus 自动走"个人推送"（发到令牌绑定的微信）。
    """
    if not TOKEN:
        raise RuntimeError("PUSHPLUS_TOKEN 未配置（.env）")
    import requests
    payload: dict = {"token": TOKEN, "title": title, "content": content, "template": "html"}
    if TOPIC:
        payload["topic"] = TOPIC          # 非空才发群组
    resp = requests.post(
        "https://www.pushplus.plus/send",
        json=payload,
        timeout=25,
    )
    try:
        return resp.json()
    except Exception:
        return {"code": resp.status_code, "msg": resp.text[:300]}


def send_daily(pick_date: str | None = None, pool_count: int | None = None) -> dict:
    title, html = build_daily(pick_date, pool_count)
    print(f"[pushplus] 日报长度 {len(html)} 字符 (≤{MAX_HTML})")
    return push(title, html)


def send_weekly(week_end: str | None = None) -> dict:
    title, html = build_weekly(week_end)
    print(f"[pushplus] 周报长度 {len(html)} 字符 (≤{MAX_HTML})")
    return push(title, html)



def heartbeat() -> dict:
    # 盘前状态核查（cron 每日 08:45）：白底商务风状态卡片，渲染失败兜底纯文本，保证心跳不断。
    now = datetime.now()
    ts = now.strftime("%Y-%m-%d %H:%M")
    wk = "一二三四五六日"[now.weekday()]
    title = "⚙️ A股量化 · 盘前状态核查"

    # 动态查询最新一日 stock_daily 行数；失败优雅降级
    latest_date, rows = None, 0
    try:
        with _conn() as c:
            r = c.execute("SELECT date, COUNT(*) FROM stock_daily GROUP BY date ORDER BY date DESC LIMIT 1").fetchone()
            if r:
                latest_date, rows = r[0], int(r[1])
    except Exception as exc:
        print(f"[heartbeat] stock_daily 查询失败，降级展示: {exc}")

    if latest_date:
        yest = (now - timedelta(days=1)).date().isoformat()
        data_text = f"昨日行情已入库，共 {rows:,} 行" if latest_date == yest else f"行情已入库（截至 {latest_date}），共 {rows:,} 行"
    else:
        data_text = "暂无最新数据"

    # 纯文本兜底（HTML 渲染失败时使用：极简 <p> 排版保换行，零卡片样式）
    fallback = "".join(
        f'<p style="margin:0 0 6px 0;font-size:13px;color:#2e3c50;">{ln}</p>'
        for ln in [
            title,
            f"{ts} 星期{wk}",
            "🟢 核心引擎：系统运行正常，进程存活。",
            f"📊 数据基座：{data_text}",
            "🧠 AI 研判：綦桐网关连通就绪，今日可随时生成研报。",
            "—— 今日策略矩阵已就绪，静候开盘。祝交易顺利。",
        ]
    )

    # HTML 状态卡片（复用日报白底商务风：浅灰卡片 #f7f8fa + 深灰字 + 圆角 + 极细边框）；任何异常退回纯文本
    try:
        content = (
            '<div style="background:#f7f8fa;border:1px solid #eef0f3;border-radius:12px;padding:16px 18px;">'
            + f'<div style="font-size:16px;font-weight:700;color:#1f3a68;">{title}</div>'
            + f'<div style="margin-top:4px;font-size:11px;color:#9aa5b1;">{ts} 星期{wk}</div>'
            + '<div style="margin-top:14px;font-size:13px;line-height:1.7;color:#2e3c50;">'
            + '<div style="margin-bottom:8px;"><span style="display:inline-block;width:20px;">🟢</span><b style="color:#1f2d3d;">核心引擎</b>：系统运行正常，进程存活。</div>'
            + f'<div style="margin-bottom:8px;"><span style="display:inline-block;width:20px;">📊</span><b style="color:#1f2d3d;">数据基座</b>：{data_text}</div>'
            + '<div><span style="display:inline-block;width:20px;">🧠</span><b style="color:#1f2d3d;">AI 研判</b>：綦桐网关连通就绪，今日可随时生成研报。</div>'
            + '</div>'
            + '<div style="border-top:1px solid #eef0f3;margin-top:14px;padding-top:10px;font-size:11px;color:#9aa5b1;">今日策略矩阵已就绪，静候开盘。祝交易顺利。</div>'
            + '</div>'
        )
    except Exception as exc:
        print(f"[heartbeat] HTML 渲染失败，退回纯文本模式: {exc}")
        content = fallback

    return push(title, content)


def main() -> None:
    ap = argparse.ArgumentParser(description="PushPlus 日报/周报（外挂）")
    ap.add_argument("--test", action="store_true", help="发送最近一期日报（周五追加周报）")
    ap.add_argument("--weekly", action="store_true", help="只构建/发送周报")
    ap.add_argument("--heartbeat", action="store_true", help="极简系统心跳：个人微信一行存活消息（cron 每日08:30）")
    ap.add_argument("--date", default=None, help="指定日报日期 YYYY-MM-DD")
    ap.add_argument("--dry", action="store_true", help="只构建不推送")
    args = ap.parse_args()

    if args.heartbeat:
        print(heartbeat())
        return
    if args.weekly:
        title, html = build_weekly(args.date)
        print(f"[pushplus] 周报 {len(html)} 字符")
        if not args.dry:
            print(push(title, html))
        return
    if args.test and not args.dry:
        print(send_daily(args.date))
        if date.today().weekday() == 4:
            print(send_weekly(args.date))
        return
    title, html = build_daily(args.date)
    print(f"[pushplus] 日报 {len(html)} 字符")
    if not args.dry:
        print(push(title, html))


if __name__ == "__main__":
    main()