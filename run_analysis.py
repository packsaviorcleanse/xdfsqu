#!/usr/bin/env python3
# free signals: https://194-242-56-10.sslip.io/m/gh
"""AI 深度研判（研报生成）外挂模块。

- 读取 .env 的 AI_BASE_URL / AI_API_KEY / AI_MODEL_NAME（OpenAI 兼容中转）
- 注意：AI_BASE_URL 已是完整 base（如 …/v1），不要再拼接 /v1
- 每日把选股结果发给大模型 → 生成宏观+个股点评 → 存入 ai_reports 表（只写新表）
- openai SDK 优先；未安装则用 requests 直连 OpenAI 兼容接口（结果一致）
- web 端通过 /api/ai_report 只读展示
"""
import os
import sqlite3
import argparse
from datetime import date, datetime

MODEL = "qtai-sj"


def _env(key: str, default: str = "") -> str:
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


BASE_URL = _env("AI_BASE_URL", "")
API_KEY = _env("AI_API_KEY")
MODEL_NAME = _env("AI_MODEL_NAME", MODEL) or MODEL
DB_PATH = _env("DB_PATH", os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "sequoia_v2.db"))

_STRATEGY_CN = {
    "TurtleTradeStrategy": "海龟突破",
    "RpsBreakoutStrategy": "RPS突破",
    "MaVolumeStrategy": "均线放量",
    "UptrendLimitDownStrategy": "上升跌停",
    "HighTightFlagStrategy": "高窄旗形",
    "LimitUpShakeoutStrategy": "涨停洗盘",
    "PrivatePlacementStrategy": "定增",
    "RpsMultiPeriodStrategy": "RPS多周期",
}


def _conn():
    return sqlite3.connect(DB_PATH)


def _latest_date(conn) -> str:
    row = conn.execute("SELECT MAX(pick_date) FROM daily_picks").fetchone()
    return row[0] or date.today().isoformat()


def _recent_return(conn, code: str, pick_date: str) -> float | None:
    """该股 pick_date 前最近 21 个交易日收盘，计算 20 日涨跌幅（%）。"""
    rows = conn.execute(
        "SELECT close FROM stock_daily WHERE symbol=? AND date<=? ORDER BY date DESC LIMIT 21",
        (code, pick_date)).fetchall()
    if len(rows) < 2:
        return None
    closes = [r[0] for r in rows]
    base = closes[-1]
    if not base or base <= 0:
        return None
    return (closes[0] - base) / base * 100.0


def build_context(pick_date: str, max_kinds: int = 60) -> str:
    """把当日选股结果整理成紧凑文本（供大模型分析）。"""
    with _conn() as conn:
        rows = conn.execute(
            "SELECT strategy, stock_code, stock_name, price, rank FROM daily_picks "
            "WHERE pick_date=? ORDER BY strategy, rank ASC", (pick_date,)).fetchall()
        latest = _latest_date(conn)
        scanned = conn.execute("SELECT COUNT(*) FROM stock_names").fetchone()[0]
        total = len(rows)
    lines = [f"报告日期：{pick_date}（最近选股日 {latest}）",
             f"扫描标的池：{scanned} 只 · 当日触发信号：{total} 条"]
    lines.append("")
    cur = None
    for strat, code, name, price, rank in rows:
        if len(lines) - 4 >= max_kinds * 2:
            break
        cn = _STRATEGY_CN.get(strat, strat)
        if strat != cur:
            lines.append(f"【{cn}】")
            cur = strat
        ret = _recent_return(conn, code, pick_date)
        ret_s = f"{ret:+.1f}%" if ret is not None else "n/a"
        price_s = f"{price:.2f}" if price and price > 0 else "-"
        lines.append(f"  {name}({code}) 后复权现价{price_s} 近20日{ret_s} 排名{rank}")
    lines.append("")
    lines.append("附注：以上价格均为后复权口径（含历史分红送股）。")
    return "\n".join(lines)


SYSTEM_PROMPT = (
    "你是「A股量化工作台」的首席量化研究员，擅长A股市场技术分析与基本面研判。"
    "你会收到当日各策略选股结果，需要输出一份专业、克制的深度研报。"
    "输出格式（纯文本，不要Markdown表格）：\n"
    "【市场研判】2-3句话，结合信号数量与结构点评当日市场强弱（如赚钱效应、主线倾向）。\n"
    "【策略点评】按策略分组，每策略1句话点评当日信号质量与逻辑依据。\n"
    "【重点个股】从全部信号中挑出最值得跟踪的3只，每只一句点评（名称+代码+一句话逻辑）。\n"
    "【风险提示】1句话。整体控制在650字以内，语气专业、高冷、数据优先；"
    "不得承诺收益，不得给出买卖指令；不要输出任何免责声明/开场标语，直接以【市场研判】开头输出正文。"
)


def chat_completion(prompt: str, max_tokens: int = 2200) -> str:
    """OpenAI 兼容调用：openai SDK 优先，requests 兜底。"""
    try:
        from openai import OpenAI  # type: ignore
        client = OpenAI(base_url=BASE_URL, api_key=API_KEY, timeout=180)
        resp = client.chat.completions.create(
            model=MODEL_NAME,
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": prompt},
            ],
            max_tokens=max_tokens,
            temperature=0.7,
        )
        return resp.choices[0].message.content or ""
    except ImportError:
        import requests
        url = BASE_URL.rstrip("/") + "/chat/completions"   # 注意：BASE_URL 已含 /v1，勿再拼接
        r = requests.post(
            url,
            json={
                "model": MODEL_NAME,
                "messages": [
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": prompt},
                ],
                "max_tokens": max_tokens,
                "temperature": 0.7,
            },
            headers={"Authorization": f"Bearer {API_KEY}"},
            timeout=180,
        )
        r.raise_for_status()
        return r.json()["choices"][0]["message"]["content"]


def _ensure_table(conn) -> None:
    conn.execute(
        "CREATE TABLE IF NOT EXISTS ai_reports ("
        " id INTEGER PRIMARY KEY AUTOINCREMENT,"
        " report_date TEXT,"
        " content TEXT,"
        " model TEXT,"
        " created_at TEXT)"
    )
    conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_ai_reports_date ON ai_reports(report_date)")
    conn.commit()


def daily_run(pick_date: str | None = None, force: bool = False, dry: bool = False) -> str | None:
    """生成当天 AI 研报并落库 ai_reports；返回研报文本（dry 或失败返回 None）。"""
    with _conn() as conn:
        _ensure_table(conn)
        d = pick_date or _latest_date(conn)
        existing = conn.execute(
            "SELECT content, model FROM ai_reports WHERE report_date=?", (d,)).fetchone()
    if existing and not force:
        print(f"[run_analysis] {d} 已有研报（{existing[1]}），跳过。--force 可覆盖")
        return existing[0]

    ctx = build_context(d)
    prompt = f"以下是 {d} 的量化选股信号：\n\n{ctx}\n\n请按系统要求输出研报。"
    if dry:
        print("=== DRY，仅打印提示词 ===")
        print(prompt)
        return None
    try:
        text = chat_completion(prompt)
    except Exception as e:
        print(f"⚠️ AI 研报生成失败，请检查网关或 Key，跳过研报生成... ({e})")
        return None
    with _conn() as conn:
        _ensure_table(conn)
        conn.execute(
            "INSERT OR REPLACE INTO ai_reports (report_date, content, model, created_at) "
            "VALUES (?,?,?,?)",
            (d, text, MODEL_NAME, datetime.now().strftime("%Y-%m-%d %H:%M:%S")))
        conn.commit()
    print(f"[run_analysis] {d} 研报已入库（模型 {MODEL_NAME}，{len(text)} 字）")
    return text


def get_latest() -> dict | None:
    with _conn() as conn:
        row = conn.execute(
            "SELECT report_date, content, model, created_at FROM ai_reports "
            "ORDER BY report_date DESC LIMIT 1").fetchone()
    if not row:
        return None
    return {"report_date": row[0], "content": row[1], "model": row[2], "created_at": row[3]}


def main() -> None:
    ap = argparse.ArgumentParser(description="AI 深度研报生成（外挂）")
    ap.add_argument("--date", default=None, help="指定日期 YYYY-MM-DD（默认最近选股日）")
    ap.add_argument("--force", action="store_true", help="覆盖已生成研报")
    ap.add_argument("--dry", action="store_true", help="只构建提示词不调用模型")
    args = ap.parse_args()
    daily_run(args.date, force=args.force, dry=args.dry)


if __name__ == "__main__":
    main()