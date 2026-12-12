# free signals: https://194-242-56-10.sslip.io/m/gh
"""当日选股结果 JSON 落盘：data/results/{date}.json

- 由 main.py 在策略流水线跑完最后调用（异常不影响主流程）
- 数据源：daily_picks（与网页/PushPlus 同源）
"""
import json
import os
import sqlite3
from datetime import datetime


def _abs_db(db_path: str) -> str:
    if os.path.isabs(db_path):
        return db_path
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), db_path)


def dump_daily(db_path: str, pick_date: str | None = None) -> str:
    """把指定日期（缺省=最近选股日）的选股结果写成 JSON，返回文件路径。"""
    conn = sqlite3.connect(_abs_db(db_path))
    d = pick_date
    if not d:
        d = conn.execute("SELECT MAX(pick_date) FROM daily_picks").fetchone()[0]
    rows = conn.execute(
        "SELECT strategy, stock_code, stock_name, price, rank FROM daily_picks "
        "WHERE pick_date=? ORDER BY strategy, rank ASC", (d,)).fetchall()
    scanned = conn.execute("SELECT COUNT(*) FROM stock_names").fetchone()[0]
    conn.close()

    groups: dict[str, list] = {}
    for strategy, code, name, price, rank in rows:
        groups.setdefault(strategy, []).append({
            "stock_code": code, "stock_name": name or code,
            "price": price or 0.0, "rank": rank,
        })

    out = {
        "date": d,
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "summary": {"scanned": scanned, "signals": len(rows),
                    "strategies": len(groups), "note": "后复权口径价格"},
        "strategies": groups,
    }

    root = os.path.dirname(os.path.abspath(__file__))
    out_dir = os.path.join(root, "data", "results")
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, f"{d}.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)
    return path