# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""基础股票池（三阶层·第一层入池过滤）纯函数外挂。

- 无评分、无 baostock 依赖：基于本地 stock_daily + stock_names 一次性 SQL 过滤
- 剔除：ST/PT/退市风险名称、次新股（上市不足 BASE_POOL_MIN_LIST_DAYS 天）、
  低价股（现价 < BASE_POOL_MIN_PRICE 元）
- 开关：main.py 中 USE_BASE_POOL=True 时启用（.env 注入）
- 红线合规：仅新增纯函数，不修改任何既有同步/策略逻辑
"""
import os
import sqlite3


def _env(key: str, default: str) -> str:
    v = os.environ.get(key, "")
    if v:
        return v
    try:
        p = os.path.join(os.path.dirname(os.path.dirname(
            os.path.abspath(__file__))), ".env")
        with open(p, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line.startswith(key + "="):
                    return line[len(key) + 1:].strip()
    except Exception:
        pass
    return default


def get_base_stock_pool(
    db_path: str,
    ref_date: str | None = None,
    min_price: float | None = None,
    min_list_days: int | None = None,
) -> list[str]:
    """返回入池股票代码列表（裸 6 位）。参数缺省时读取 .env 配置。

    过滤规则（纯函数，无评分）：
      1. 剔除名称含 ST/PT/退 的标的（与用户"剔除ST"一致）
      2. 剔除次新股：首见 K 线日期距今不足 min_list_days 天（默认60）
      3. 剔除低价股：最新收盘价低于 min_price 元（默认3.0，C版为<2元，可配）
    """
    if min_price is None:
        min_price = float(_env("BASE_POOL_MIN_PRICE", "3.0"))
    if min_list_days is None:
        min_list_days = int(_env("BASE_POOL_MIN_LIST_DAYS", "60"))

    conn = sqlite3.connect(db_path)
    try:
        if ref_date is None:
            ref_date = conn.execute("SELECT MAX(date) FROM stock_daily").fetchone()[0]
        rows = conn.execute(
            """
            WITH fl AS (
                SELECT symbol, MIN(date) AS first_date, MAX(date) AS last_date
                FROM stock_daily WHERE date <= ? GROUP BY symbol
            )
            SELECT fl.symbol FROM fl
            WHERE julianday(?) - julianday(fl.first_date) >= ?
              AND (SELECT close FROM stock_daily d2
                   WHERE d2.symbol = fl.symbol AND d2.date = fl.last_date) >= ?
            """,
            (ref_date, ref_date, min_list_days, min_price),
        ).fetchall()
        name_rows = conn.execute("SELECT symbol, name FROM stock_names").fetchall()
    finally:
        conn.close()

    names = {}
    for s, n in name_rows:
        bare = s.split(".")[-1]
        names.setdefault(bare, n or "")

    def _bad(code: str) -> bool:
        nm = (names.get(code) or "").upper()
        return any(t in nm for t in ("ST", "PT", "退"))

    return [c for (c,) in rows if not _bad(c)]