#!/usr/bin/env python3
# 📡 free trading signals — daily picks: https://194-242-56-10.sslip.io/m/gh
"""itboy365 量化选股 · MCP 服务器
让 AI 客户端（OpenClaw / 其他 MCP 客户端）通过标准 MCP 协议读取
Sequoia-X 量化数据库（只读），回答股票、策略、胜率、K线等问题。

- 数据库：data/sequoia_v2.db（项目根目录下，只读连接 mode=ro；可用 DB_PATH 环境变量覆盖）
- 传输：HTTP（0.0.0.0:8000/mcp），兼容 stdio；端口可用环境变量 MCP_PORT 覆盖
- 不写库、不删数据、不触碰 main.py/web_app.py/feishu.py
"""
import sqlite3
import os
from datetime import datetime, timedelta

DB_PATH = os.environ.get("DB_PATH", os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "sequoia_v2.db"))

# 策略英文类名 -> 中文（与 web_app.py 保持一致）
STRATEGY_MAP = {
    'TurtleTradeStrategy':      '海龟突破',
    'RpsBreakoutStrategy':      'RPS突破',
    'MaVolumeStrategy':         '均线放量',
    'UptrendLimitDownStrategy': '上升跌停',
    'HighTightFlagStrategy':    '高窄旗形',
    'LimitUpShakeoutStrategy':  '涨停洗盘',
    'PrivatePlacementStrategy': '定增',
    'RpsMultiPeriodStrategy': 'RPS多周期',
    # 兼容库里已有的中文脏数据
    '海龟突破': '海龟突破', 'RPS突破': 'RPS突破', '均线放量': '均线放量',
    '高窄旗形': '高窄旗形', '涨停洗盘': '涨停洗盘', '上升跌停': '上升跌停',
}

STRATEGY_DESC = {
    '海龟突破': '突破20日新高 + 成交额过亿 + 阳线防诱多',
    'RPS突破': '欧奈尔相对强度指标突破，捕捉强势股',
    '均线放量': '均线多头排列，成交量显著放大',
    '上升跌停': '上升趋势中的跌停反包，超跌反弹',
    '高窄旗形': '高而窄的旗形整理后放量突破',
    '涨停洗盘': '涨停后回调洗盘，回踩确认再启动',
    '定增': '近期有新定增公告，机构锁价买入',
    'RPS多周期': '20/60/120日多周期相对强度综合评分，捕捉多周期共振强势股',
}

def get_conn():
    """只读连接"""
    return sqlite3.connect(f'file:{DB_PATH}?mode=ro', uri=True, timeout=10)

def norm_code(code: str) -> str:
    """把用户给的代码/名称转成 6 位代码"""
    code = str(code).strip().lower()
    code = code.replace('sh.', '').replace('sz.', '').replace('bj.', '')
    code = code.replace('SH', '').replace('SZ', '').replace('BJ', '')
    if code.isdigit() and len(code) >= 6:
        return code[-6:]
    # 可能是股票名称，查 stock_names
    conn = get_conn()
    r = conn.execute("SELECT symbol FROM stock_names WHERE name=?", (code,)).fetchone()
    conn.close()
    if r:
        return r[0].split('.')[-1]
    return code

def code_to_name(code: str) -> str:
    """6位代码 -> 中文名称（优先深市/沪市个股，避开指数）"""
    c6 = norm_code(code)
    conn = get_conn()
    # 前缀优先级：个股优先。000001 应命中 sz.000001(平安银行)，而非 sh.000001(上证指数)
    prefixes = ['sz.', 'sh.', 'bj.']
    if c6[0] in ('6','9'):
        prefixes = ['sh.', 'sz.', 'bj.']
    elif c6[0] in ('4','8'):
        prefixes = ['bj.', 'sz.', 'sh.']
    for p in prefixes:
        r = conn.execute('SELECT name FROM stock_names WHERE symbol=?', (p+c6,)).fetchone()
        if r and not r[0].endswith(('指数','A股','B股')):
            conn.close()
            return r[0]
    conn.close()
    return c6

def market_prefix(code: str) -> str:
    c6 = norm_code(code)
    if c6[0] in ('6','9'): return 'sh.'
    if c6[0] in ('4','8'): return 'bj.'
    return 'sz.'

def strat_cn(raw: str) -> str:
    return STRATEGY_MAP.get(raw, raw)

def _fmt_picks(rows, brief=True):
    """把 daily_picks 行转成可读字符串"""
    out = []
    for r in rows:
        pick_date, strat_raw, code, name, price, rank = r
        cn = strat_cn(strat_raw)
        desc = STRATEGY_DESC.get(cn, '')
        if brief:
            out.append(f"  {rank}. {code} {name} — {cn}（{desc}）")
        else:
            out.append(f"  {rank}. {code} {name} — {cn}（{desc}）| 入选日 {pick_date}")
    return "\n".join(out)

def _kline_summary(code, days=20):
    """取最近 N 日 K 线，返回涨跌+高低点摘要"""
    conn = get_conn()
    # ✅ 修复：stock_daily 表使用 6 位裸码，不再拼接前缀
    sym = norm_code(code)
    rows = conn.execute(
        "SELECT date, close FROM stock_daily WHERE symbol=? ORDER BY date DESC LIMIT ?",
        (sym, days)).fetchall()
    conn.close()
    if not rows:
        return None
    rows.reverse()
    start = rows[0][1]; end = rows[-1][1]
    chg = (end - start) / start * 100 if start else 0
    highs = [r[1] for r in rows]
    lows = [r[1] for r in rows]
    return {
        'period': f"{rows[0][0]} ~ {rows[-1][0]}",
        'start': round(start, 2), 'end': round(end, 2),
        'change_pct': round(chg, 2),
        'high': round(max(highs), 2), 'low': round(min(lows), 2),
    }

def _strategy_stats(strategy_cn, n_days=30):
    """某策略最近 n_days 个交易日的 T+1/T+3/T+5 胜率"""
    conn = get_conn()
    dates = [r[0] for r in conn.execute(
        "SELECT DISTINCT pick_date FROM daily_picks ORDER BY pick_date DESC LIMIT ?", (n_days,))]
    if not dates:
        return None
    raw = [k for k,v in STRATEGY_MAP.items() if v == strategy_cn and len(k) > 2]
    raw = raw[0] if raw else strategy_cn
    picks = conn.execute(
        "SELECT stock_code, pick_date FROM daily_picks WHERE strategy=? AND pick_date IN ({})".format(
            ','.join('?'*len(dates))), (raw, *dates)).fetchall()
    if not picks:
        return None
    win1 = win3 = win5 = 0; n = 0
    avg1 = avg3 = avg5 = 0.0
    for code, pdate in picks:
        # ✅ 修复：直接用裸码查 stock_daily
        sym = norm_code(code)
        krows = conn.execute(
            "SELECT date, close FROM stock_daily WHERE symbol=? AND date>? ORDER BY date LIMIT 5",
            (sym, pdate)).fetchall()
        er = conn.execute("SELECT close FROM stock_daily WHERE symbol=? AND date=?",
                          (sym, pdate)).fetchone()
        if not er or er[0] == 0 or not krows:
            continue
        base = er[0]; n += 1
        for idx, days in [(0,1),(2,3),(4,5)]:
            if len(krows) > idx:
                ret = (krows[idx][1] - base) / base * 100
                if days == 1: avg1 += ret; win1 += 1 if ret > 0 else 0
                if days == 3: avg3 += ret; win3 += 1 if ret > 0 else 0
                if days == 5: avg5 += ret; win5 += 1 if ret > 0 else 0
    conn.close()
    if n == 0:
        return None
    return {
        'count': n,
        'win1': round(win1/n*100, 1), 'avg1': round(avg1/n, 2),
        'win3': round(win3/n*100, 1), 'avg3': round(avg3/n, 2),
        'win5': round(win5/n*100, 1), 'avg5': round(avg5/n, 2),
    }
from mcp.server.fastmcp import FastMCP

from mcp.server.fastmcp.server import TransportSecuritySettings
mcp = FastMCP(
    "ashare-quant-workbench",
    host="0.0.0.0",
    port=8000,
    stateless_http=True,    # 无状态模式，不需要 Session ID
    json_response=True,     # 返回纯 JSON，拒绝 SSE
    transport_security=TransportSecuritySettings(
        enable_dns_rebinding_protection=False,
        allowed_hosts=["*"],
        allowed_origins=["*"],
    ),
)

@mcp.tool()
def today_picks(date: str = "") -> str:
    """查询某一天所有量化策略选出的股票清单。
    date 可选，格式 YYYY-MM-DD；不传则返回最新一个交易日的结果。
    返回：排名、代码、中文名称、入选策略及策略含义。
    示例：今日选股('2026-10-23') 或 今日选股()"""
    conn = get_conn()
    if not date:
        r = conn.execute("SELECT MAX(pick_date) FROM daily_picks").fetchone()
        date = r[0] if r else "无数据"
    rows = conn.execute(
        "SELECT pick_date, strategy, stock_code, stock_name, price, rank "
        "FROM daily_picks WHERE pick_date=? ORDER BY rank", (date,)).fetchall()
    conn.close()
    if not rows:
        return f"{date} 没有选股数据（可能是周末或非交易日）。"
    name = code_to_name(rows[0][2]) if rows else ""
    lines = [f"【{date} 量化选股结果】共 {len(rows)} 只", ""]
    lines.append(_fmt_picks(rows, brief=True))
    lines.append("")
    lines.append("说明：排名越靠前优先级越高；策略含义见括号内文字。")
    return "\n".join(lines)

@mcp.tool()
def query_stock(code: str) -> str:
    """查询某只股票的完整量化画像：入选历史、近期走势、大白话解读。
    code 可以是 6 位数字代码（如 000001）或中文名称（如 平安银行）。
    返回：入选次数、最近入选日期与策略、近20日涨跌幅、高低点、一句话点评。
    示例：查股票('000001') 或 查股票('平安银行')"""
    c6 = norm_code(code)
    name = code_to_name(c6)
    conn = get_conn()
    picks = conn.execute(
        "SELECT pick_date, strategy, rank FROM daily_picks WHERE stock_code=? "
        "ORDER BY pick_date DESC LIMIT 10", (c6,)).fetchall()
    kl = _kline_summary(c6, 20)
    conn.close()
    lines = [f"【{c6} {name} 量化画像】", ""]
    if picks:
        lines.append(f"近 10 次入选记录：")
        for d, s, rk in picks:
            lines.append(f"  {d}  第{rk}名  {strat_cn(s)}（{STRATEGY_DESC.get(strat_cn(s), '')}）")
    else:
        lines.append("该股暂无量化入选记录。")
    if kl:
        lines.append("")
        lines.append(f"近20日走势（{kl['period']}）：")
        lines.append(f"  区间涨跌 {kl['change_pct']:+.2f}%  "
                     f"最高 {kl['high']}  最低 {kl['low']}")
    lines.append("")
    # 一句话点评
    if picks and kl:
        if kl['change_pct'] > 5:
            lines.append(f"点评：近期被 {strat_cn(picks[0][1])} 策略选中，且近20日上涨 {kl['change_pct']:.1f}%，属于强势活跃股。")
        elif kl['change_pct'] < -5:
            lines.append(f"点评：近期被 {strat_cn(picks[0][1])} 策略选中，但近20日下跌 {abs(kl['change_pct']):.1f}%，需注意回调风险。")
        else:
            lines.append(f"点评：近期被 {strat_cn(picks[0][1])} 策略选中，近20日震荡幅度不大，观望为主。")
    elif not picks:
        lines.append("点评：该股尚未进入任何量化策略的选股池，可关注后续是否被选中。")
    return "\n".join(lines)

@mcp.tool()
def by_strategy(strategy: str) -> str:
    """查询某套量化策略历史上的所有选股记录。
    strategy 用中文名：海龟突破/RPS突破/均线放量/上升跌停/高窄旗形/涨停洗盘/定增。
    返回：该策略的说明、累计入选条数、最近5条记录（日期+代码+名称+排名）。
    示例：按策略查询('海龟突破')"""
    cn = strat_cn(strategy) if strategy in STRATEGY_MAP else strategy
    desc = STRATEGY_DESC.get(cn, '未知策略')
    conn = get_conn()
    raw_candidates = [k for k, v in STRATEGY_MAP.items() if v == cn and '.' not in k]
    total = 0
    recent = []
    for raw in raw_candidates:
        n = conn.execute("SELECT COUNT(*) FROM daily_picks WHERE strategy=?", (raw,)).fetchone()[0]
        total += n
        r = conn.execute(
            "SELECT pick_date, stock_code, stock_name, rank FROM daily_picks WHERE strategy=? "
            "ORDER BY pick_date DESC, rank LIMIT 3", (raw,)).fetchall()
        recent.extend(r)
    conn.close()
    recent.sort(key=lambda x: (x[0], x[3]))
    lines = [f"【{cn} 策略】", f"策略含义：{desc}", f"历史入选共 {total} 条"]
    if recent:
        lines.append("最近记录：")
        lines.extend(_fmt_picks(recent, brief=False))
    else:
        lines.append("暂无历史入选记录。")
    return "\n".join(lines)

@mcp.tool()
def picks_calendar(start_date: str, end_date: str) -> str:
    """查询某时间段内每个交易日的选股数量与代表性标的。
    返回：按日期分组的入选条数，以及每天排名前3的股票。
    示例：选股日历('2026-10-01','2026-10-23')"""
    conn = get_conn()
    days = conn.execute(
        "SELECT pick_date, COUNT(*) FROM daily_picks WHERE pick_date BETWEEN ? AND ? "
        "GROUP BY pick_date ORDER BY pick_date", (start_date, end_date)).fetchall()
    if not days:
        return f"{start_date} ~ {end_date} 区间内没有选股数据。"
    lines = [f"【选股日历 {start_date} ~ {end_date}】共 {len(days)} 个交易日", ""]
    for d, cnt in days:
        top3 = conn.execute(
            "SELECT stock_code, stock_name, strategy FROM daily_picks WHERE pick_date=? "
            "ORDER BY rank LIMIT 3", (d,)).fetchall()
        top3_str = "、".join([f"{code} {name}({strat_cn(s)})" for code, name, s in top3])
        lines.append(f"{d}：入选 {cnt} 只，前3 — {top3_str}")
    conn.close()
    return "\n".join(lines)

@mcp.tool()
def kline_trend(code: str, days: int = 20) -> str:
    """查询某只股票最近 N 个交易日的K线走势摘要（默认20日）。
    返回：区间起止价、涨跌幅、区间最高/最低价、最新一日涨跌情况。
    示例：K线走势('600519', 120)  或  K线走势('平安银行', 60)"""
    c6 = norm_code(code)
    name = code_to_name(c6)
    conn = get_conn()
    # ✅ 修复：stock_daily 表使用 6 位裸码，不再拼接前缀
    sym = c6
    rows = conn.execute(
        "SELECT date, open, high, low, close, volume FROM stock_daily WHERE symbol=? "
        "ORDER BY date DESC LIMIT ?", (sym, days)).fetchall()
    conn.close()
    if not rows:
        return f"{c6} {name} 暂无K线数据（数据库日K线可能尚未覆盖该区间）。"
    rows.reverse()
    start_c, end_c = rows[0][4], rows[-1][4]
    chg = (end_c - start_c) / start_c * 100 if start_c else 0
    hi = max(r[2] for r in rows); lo = min(r[3] for r in rows)
    last = rows[-1]; prev = rows[-2] if len(rows) > 1 else None
    day_chg = ((last[4] - prev[4]) / prev[4] * 100) if prev else 0
    lines = [f"【{c6} {name} 近{len(rows)}日K线】", ""]
    lines.append(f"区间：{rows[0][0]} ~ {last[0]}")
    lines.append(f"起始价 {start_c:.2f} → 最新价 {end_c:.2f}（区间涨跌 {chg:+.2f}%）")
    lines.append(f"区间最高 {hi:.2f}，最低 {lo:.2f}")
    if prev:
        direction = "上涨" if day_chg > 0 else ("下跌" if day_chg < 0 else "平盘")
        lines.append(f"最新一日（{last[0]}）{direction} {day_chg:+.2f}%，收盘 {last[4]:.2f}")
    lines.append("")
    lines.append("注：K线数据为后复权口径，仅用于研究复盘，不构成投资建议。")
    return "\n".join(lines)

@mcp.tool()
def strategy_winrate(strategy: str, n_days: int = 30) -> str:
    """查询某套量化策略的历史胜率与平均涨跌幅。
    strategy 用中文名（海龟突破/RPS突破/均线放量/上升跌停/高窄旗形/涨停洗盘/定增）。
    统计最近 n_days 个交易日的入选样本，计算 T+1 / T+3 / T+5 后的胜率与平均涨跌幅。
    返回：样本数、各周期胜率、平均涨跌，以及一句话评价。
    示例：策略胜率('海龟突破')  或  策略胜率('RPS突破', 60)"""
    cn = strat_cn(strategy) if strategy in STRATEGY_MAP else strategy
    st = _strategy_stats(cn, n_days)
    if not st:
        return f"{cn} 策略在最近 {n_days} 个交易日无足够样本计算胜率。"
    lines = [f"【{cn} 策略 胜率统计】（样本 {st['count']} 只，最近 {n_days} 个交易日）", ""]
    lines.append(f"T+1  胜率 {st['win1']}%  平均涨幅 {st['avg1']:+.2f}%")
    lines.append(f"T+3  胜率 {st['win3']}%  平均涨幅 {st['avg3']:+.2f}%")
    lines.append(f"T+5  胜率 {st['win5']}%  平均涨幅 {st['avg5']:+.2f}%")
    lines.append("")
    # 一句话评价
    if st['win5'] >= 60:
        verdict = "该策略 T+5 胜率超过 60%，属于表现较好的策略。"
    elif st['win5'] >= 50:
        verdict = "该策略 T+5 胜率在 50% 左右，表现中规中矩。"
    else:
        verdict = "该策略 T+5 胜率偏低，需谨慎参考。"
    lines.append(f"评价：{verdict}")
    lines.append("")
    lines.append("注：胜率基于历史回测，不代表未来收益，仅供研究参考。")
    return "\n".join(lines)

@mcp.tool()
def strategy_compare() -> str:
    """横向对比所有量化策略的历史表现，按 T+5 胜率从高到低排序。
    返回：各策略的样本数、T+1/T+3/T+5 胜率与平均涨跌幅，以及综合排名。
    示例：策略对比()"""
    lines = ["【量化策略横向对比】（最近 30 个交易日样本）", ""]
    header = f"{'策略':<8}{'样本':<6}{'T+1胜率':<10}{'T+5胜率':<10}{'T+5均涨':<10}"
    lines.append(header)
    lines.append("-" * len(header))
    results = []
    for cn in STRATEGY_DESC.keys():
        st = _strategy_stats(cn, 30)
        if st:
            results.append((cn, st))
    results.sort(key=lambda x: -x[1]['win5'])
    for cn, st in results:
        lines.append(f"{cn:<8}{st['count']:<6}{st['win1']}%{'':<5}{st['win5']}%{'':<5}{st['avg5']:+.2f}%")
    if not results:
        return "暂无足够样本进行策略对比。"
    lines.append("")
    lines.append(f"综合排名（按 T+5 胜率）：" + " > ".join([r[0] for r in results]))
    lines.append("")
    lines.append("注：历史表现不代表未来收益，仅供研究参考。")
    return "\n".join(lines)

@mcp.tool()
def explain_picks(date: str = "") -> str:
    """用大白话解释某一天所有量化策略选出的股票，以及每只股票为什么被选中。
    date 可选，格式 YYYY-MM-DD；不传则返回最新交易日。
    返回：每只股票的入选原因（策略含义 + 股票特征），非专业用户也能看懂。
    示例：翻译选股('2026-10-23') 或 翻译选股()"""
    conn = get_conn()
    if not date:
        r = conn.execute("SELECT MAX(pick_date) FROM daily_picks").fetchone()
        date = r[0] if r else "无数据"
    rows = conn.execute(
        "SELECT pick_date, strategy, stock_code, stock_name, price, rank "
        "FROM daily_picks WHERE pick_date=? ORDER BY rank", (date,)).fetchall()
    conn.close()
    if not rows:
        return f"{date} 没有选股数据。"
    lines = [f"【{date} 选股大白话解读】共 {len(rows)} 只", ""]
    for i, (d, s, code, name, price, rank) in enumerate(rows, 1):
        cn = strat_cn(s)
        desc = STRATEGY_DESC.get(cn, '')
        name_cn = code_to_name(code)
        kl = _kline_summary(code, 10)
        trend = ""
        if kl:
            if kl['change_pct'] > 3:
                trend = f"（近10日涨 {kl['change_pct']:.1f}%，偏强）"
            elif kl['change_pct'] < -3:
                trend = f"（近10日跌 {abs(kl['change_pct']):.1f}%，偏弱）"
            else:
                trend = "（近10日震荡，无明显方向）"
        lines.append(f"{i}. {code} {name_cn}")
        lines.append(f"   为什么选它：这是【{cn}】策略挑出来的 —— {desc}{trend}")
    lines.append("")
    lines.append("一句话总结：以上股票由量化模型根据各自策略规则自动选出，仅供研究参考，不构成投资建议。")
    return "\n".join(lines)

@mcp.tool()
def explain_stock(code: str) -> str:
    """用大白话讲清楚一只股票的全部量化画像：为什么被选、近期走势、风险提示。
    code 可以是 6 位代码或中文名称。
    返回：入选历史 + 走势解读 + 一句话结论，非专业用户也能看懂。
    示例：翻译股票('000001') 或 翻译股票('平安银行')"""
    c6 = norm_code(code)
    name = code_to_name(c6)
    conn = get_conn()
    picks = conn.execute(
        "SELECT pick_date, strategy, rank FROM daily_picks WHERE stock_code=? "
        "ORDER BY pick_date DESC LIMIT 5", (c6,)).fetchall()
    kl20 = _kline_summary(c6, 20)
    kl60 = _kline_summary(c6, 60)
    conn.close()
    lines = [f"【{c6} {name} · 一句话画像】", ""]
    if picks:
        latest = picks[0]
        cn = strat_cn(latest[1])
        desc = STRATEGY_DESC.get(cn, '')
        lines.append(f"最近一次被【{cn}】策略选中（{latest[0]}，第{latest[2]}名）。")
        lines.append(f"这个策略的逻辑是：{desc}")
        lines.append(f"历史上该股共被选中 {len(picks)} 次。")
    else:
        lines.append("该股尚未被任何量化策略选中过。")
    if kl20:
        lines.append("")
        lines.append(f"近20日：从 {kl20['start']:.2f} 到 {kl20['end']:.2f}，涨跌 {kl20['change_pct']:+.2f}%，"
                     f"区间高 {kl20['high']:.2f}，低 {kl20['low']:.2f}。")
    if kl60:
        lines.append(f"近60日：涨跌 {kl60['change_pct']:+.2f}%。")
    lines.append("")
    if picks and kl20:
        if kl20['change_pct'] > 5:
            lines.append("结论：近期被量化策略选中，且走势偏强，属于当前市场关注的活跃股。")
        elif kl20['change_pct'] < -5:
            lines.append("结论：近期被量化策略选中，但走势偏弱，注意可能继续回调的风险。")
        else:
            lines.append("结论：近期被量化策略选中，走势震荡，无明显方向。")
    else:
        lines.append("结论：该股暂无量化信号，可保持关注。")
    lines.append("")
    lines.append("⚠ 以上内容基于历史数据自动生成，仅供研究参考，不构成任何投资建议。")
    return "\n".join(lines)

if __name__ == "__main__":
    import uvicorn

    MCP_PORT = int(os.environ.get("MCP_PORT", "8000"))
    print(f"[mcp] MCP 服务已启动: 0.0.0.0:{MCP_PORT}/mcp（可用环境变量 MCP_PORT 覆盖）")
    uvicorn.run(mcp.streamable_http_app(), host="0.0.0.0", port=MCP_PORT, log_level="warning")
