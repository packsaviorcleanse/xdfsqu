# 策略实盘跟踪复盘（纯模拟）：系统历史选股在 T+1 / T+3 / T+5 个交易日后的后复权收益率
# 用法：盘后运行 venv/bin/python perf_tracker.py（幂等 upsert，每次刷新全部历史）
# 红线：只读行情库计算，不改数据同步、不改后复权口径
import os
import sqlite3
import sys
from datetime import datetime

DB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "sequoia_v2.db")

DDL = '''CREATE TABLE IF NOT EXISTS picks_performance (
    pick_date TEXT NOT NULL,
    stock_code TEXT NOT NULL,
    stock_name TEXT,
    strategy TEXT,
    price REAL,
    ret_t1 REAL,
    ret_t3 REAL,
    ret_t5 REAL,
    updated_at TEXT,
    PRIMARY KEY (pick_date, stock_code, strategy)
)'''


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    rw = sqlite3.connect(DB)
    rw.execute(DDL)
    ro = sqlite3.connect("file:" + DB + "?mode=ro", uri=True, timeout=20)
    dates = [r[0] for r in ro.execute("SELECT DISTINCT pick_date FROM daily_picks ORDER BY pick_date")]
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    total = 0
    for d in dates:
        picks = ro.execute(
            "SELECT strategy, stock_code, stock_name, price FROM daily_picks WHERE pick_date=?",
            (d,)).fetchall()
        if not picks:
            continue
        uniq = {}
        for strat, code, name, price in picks:
            uniq.setdefault(str(code), {"name": name, "price": price or 0.0})
        perf = {}
        for code, meta in uniq.items():
            closes = [r[0] for r in ro.execute(
                "SELECT close FROM stock_daily WHERE symbol=? AND date>? ORDER BY date ASC LIMIT 5",
                (str(code)[-6:], d)).fetchall()]
            p0 = meta["price"]

            def rr(n):
                if p0 and p0 > 0 and len(closes) >= n and closes[n - 1]:
                    return round((closes[n - 1] / p0 - 1.0) * 100.0, 4)
                return None

            perf[code] = (rr(1), rr(3), rr(5))
        for strat, code, name, price in picks:
            r1, r3, r5 = perf[str(code)]
            rw.execute(
                "INSERT INTO picks_performance(pick_date, stock_code, stock_name, strategy, price, ret_t1, ret_t3, ret_t5, updated_at) "
                "VALUES(?,?,?,?,?,?,?,?,?) "
                "ON CONFLICT(pick_date, stock_code, strategy) DO UPDATE SET "
                "stock_name=excluded.stock_name, price=excluded.price, "
                "ret_t1=excluded.ret_t1, ret_t3=excluded.ret_t3, ret_t5=excluded.ret_t5, updated_at=excluded.updated_at",
                (d, str(code), name, strat, price, r1, r3, r5, now))
            total += 1
        ready = sum(1 for v in perf.values() if v[2] is not None)
        print("[perf] " + str(d) + ": " + str(len(picks)) + " 条选择, T+5 完备 " + str(ready) + "/" + str(len(perf)))
    rw.commit()
    ro.close()
    rw.close()
    print("[perf] 完成：写入 " + str(total) + " 行，覆盖 " + str(len(dates)) + " 个选股日")


if __name__ == "__main__":
    main()
