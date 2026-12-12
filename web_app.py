# 📡 free trading signals — daily picks: https://194-242-56-10.sslip.io/m/gh
# itboy365 · 量化选股 - Flask 后端 (Pro Terminal 最终完美版)
import os
import sqlite3
import json
from datetime import datetime
from flask import Flask, render_template_string, jsonify, request
import pandas as pd

DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'data', 'sequoia_v2.db')
app = Flask(__name__)

# Web 服务端口（可用环境变量 WEB_PORT 覆盖）
WEB_PORT = int(os.environ.get("WEB_PORT", "5188"))

STRATEGY_MAP = {
    'TurtleTradeStrategy':       ('海龟突破', 'bg-blue-500/20 text-blue-400 border-blue-500/30'),
    'RpsBreakoutStrategy':       ('RPS突破',  'bg-orange-500/20 text-orange-400 border-orange-500/30'),
    'MaVolumeStrategy':          ('均线放量', 'bg-emerald-500/20 text-emerald-400 border-emerald-500/30'),
    'UptrendLimitDownStrategy':  ('上升跌停', 'bg-teal-500/20 text-teal-400 border-teal-500/30'),
    'HighTightFlagStrategy':     ('高窄旗形', 'bg-purple-500/20 text-purple-400 border-purple-500/30'),
    'LimitUpShakeoutStrategy':   ('涨停洗盘', 'bg-rose-500/20 text-rose-400 border-rose-500/30'),
    'PrivatePlacementStrategy':  ('定增',     'bg-gray-500/20 text-gray-400 border-gray-500/30'),
    'RpsMultiPeriodStrategy':  ('RPS多周期', 'bg-cyan-500/20 text-cyan-400 border-cyan-500/30'),
    '海龟突破': ('海龟突破', 'bg-blue-500/20 text-blue-400 border-blue-500/30'),
    'RPS突破':  ('RPS突破',  'bg-orange-500/20 text-orange-400 border-orange-500/30'),
}

def get_market_prefix(code):
    c = str(code)[-6:]
    if c[0] in ('6','9'): return 'sh.'
    if c[0] in ('4','8'): return 'bj.'
    return 'sz.'

def get_conn():
    return sqlite3.connect(f'file:{DB_PATH}?mode=ro', uri=True, timeout=10)

def enrich_picks(conn, date):
    rows = conn.execute(
        "SELECT pick_date, strategy, stock_code, stock_name, price, rank "
        "FROM daily_picks WHERE pick_date=? ORDER BY rank", (date,)).fetchall()
    out = []
    for d in rows:
        m = STRATEGY_MAP.get(d[1], (d[1], 'bg-gray-500/20 text-gray-400'))
        name = None
        sym = get_market_prefix(d[2]) + str(d[2])[-6:]
        r = conn.execute("SELECT name FROM stock_names WHERE symbol=?", (sym,)).fetchone()
        if r: name = r[0]
        out.append({
            'pick_date': d[0], 'strategy_cn': m[0], 'strategy_css': m[1],
            'stock_code': str(d[2]), 'stock_name': name or str(d[2]),
            'price': d[4], 'rank': d[5]
        })
    return out

# 由回测净值序列计算金融级指标：最大回撤 / 夏普比率(年化) / 胜率（纯计算，无数据不硬凑）
def _risk_metrics(series):
    navs = [x["nav"] for x in series] if series else []
    if len(navs) < 2:
        return {"max_drawdown": None, "sharpe": None, "win_rate": None}
    rets = [navs[i] / navs[i - 1] - 1.0 for i in range(1, len(navs))]
    peak = navs[0]
    mdd = 0.0
    for v in navs:
        peak = max(peak, v)
        if v / peak - 1.0 < mdd:
            mdd = v / peak - 1.0
    n = len(rets)
    mean_r = sum(rets) / n
    var = sum((r - mean_r) ** 2 for r in rets) / n
    sd = var ** 0.5
    sharpe = (mean_r / sd * (252 ** 0.5)) if sd > 1e-12 else None
    tod = [r for r in rets if abs(r) > 1e-9]
    win_rate = (sum(1 for r in tod if r > 0) / len(tod) * 100.0) if tod else None
    return {"max_drawdown": round(mdd * 100.0, 2),
            "sharpe": round(sharpe, 2) if sharpe is not None else None,
            "win_rate": round(win_rate, 1) if win_rate is not None else None}


def calculate_backtest(conn):
    dates = [r[0] for r in conn.execute(
        "SELECT DISTINCT pick_date FROM daily_picks ORDER BY pick_date DESC LIMIT 30").fetchall()]
    if not dates: return []
    
    dates.reverse()
    result = []
    nav = 1.0
    
    for d in dates:
        picks = conn.execute("SELECT stock_code FROM daily_picks WHERE pick_date=?", (d,)).fetchall()
        if not picks:
            result.append({"date": d, "nav": round(nav, 4)})
            continue
        
        total_ret = 0
        valid_count = 0
        for (code,) in picks:
            sym = str(code)[-6:]
            p0_row = conn.execute("SELECT close FROM stock_daily WHERE symbol=? AND date=?", (sym, d)).fetchone()
            if not p0_row or p0_row[0] <= 0: continue
            p0 = p0_row[0]
            
            p1_row = conn.execute("SELECT close FROM stock_daily WHERE symbol=? AND date>? ORDER BY date LIMIT 1", (sym, d)).fetchone()
            if p1_row:
                p1 = p1_row[0]
                total_ret += (p1 - p0) / p0
                valid_count += 1
            else:
                valid_count += 1
                    
        if valid_count > 0:
            nav = nav * (1 + total_ret / valid_count)
        result.append({"date": d, "nav": round(nav, 4)})
    return result

HTML = '''
<!DOCTYPE html>
<html lang="zh-CN">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>A-Share Quant Workbench | itboy365</title>
    <link rel="icon" type="image/svg+xml" href="/static/favicon.svg">
    <script src="/static/tailwind.min.js"></script>
    <script src="/static/echarts.min.js"></script>
    <script defer src="/static/alpine.min.js"></script>
    <link rel="stylesheet" href="/static/phosphor/style.css">
    <style>
        body { font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; }
        .font-mono { font-family: "SF Mono", Consolas, monospace; }
        ::-webkit-scrollbar { width: 6px; height: 6px; }
        ::-webkit-scrollbar-track { background: #0d1117; }
        ::-webkit-scrollbar-thumb { background: #30363d; border-radius: 4px; }
        [x-cloak] { display: none !important; }
        .no-scrollbar::-webkit-scrollbar { display: none; }
        .no-scrollbar { -ms-overflow-style: none; scrollbar-width: none; }
        @media (max-width: 767px) {
            #matrix .overflow-x-auto { overflow-x: auto; -webkit-overflow-scrolling: touch; }
            #matrix table { min-width: 760px; }
        }
    </style>
    <script>
        const initialPicks = {{ picks_json | safe }};
    </script>
</head>
<body class="bg-[#0d1117] text-[#c9d1d9] h-screen flex flex-col md:flex-row overflow-hidden">

    <header class="bg-[#161b22] border-b border-[#30363d] flex flex-col md:hidden z-50 shrink-0">
        <div class="flex items-center px-4 py-3">
            <i class="ph ph-chart-line-up text-2xl text-blue-500 mr-3"></i>
            <div class="flex flex-col">
                <span class="text-lg font-bold text-white tracking-wider leading-tight">股票量化工作台</span>
                <span class="text-xs text-[#8b949e]">数据日：{{ latest }}</span>
            </div>
        </div>
        <div class="flex overflow-x-auto no-scrollbar bg-[#0d1117] border-t border-[#30363d] px-2 py-2">
            <a href="javascript:void(0)" onclick="document.getElementById('top').scrollIntoView({behavior: 'smooth'})" class="whitespace-nowrap px-4 py-1.5 text-xs text-[#c9d1d9] bg-[#161b22] rounded-full border border-[#30363d] mr-2">仪表盘</a>
            <a href="javascript:void(0)" onclick="document.getElementById('matrix').scrollIntoView({behavior: 'smooth'})" class="whitespace-nowrap px-4 py-1.5 text-xs text-[#c9d1d9] bg-[#161b22] rounded-full border border-[#30363d] mr-2">选股矩阵</a>
            <a href="javascript:void(0)" onclick="document.getElementById('chart').scrollIntoView({behavior: 'smooth'})" class="whitespace-nowrap px-4 py-1.5 text-xs text-[#c9d1d9] bg-[#161b22] rounded-full border border-[#30363d] mr-2">深度分析</a>
            <a href="javascript:void(0)" onclick="document.getElementById('backtest').scrollIntoView({behavior: 'smooth'}); setTimeout(loadBacktest, 300);" class="whitespace-nowrap px-4 py-1.5 text-xs text-[#c9d1d9] bg-[#161b22] rounded-full border border-[#30363d] mr-2">策略回测</a>
            <a href="javascript:void(0)" onclick="document.getElementById('tracking').scrollIntoView({behavior: 'smooth'}); setTimeout(loadTracking, 300);" class="whitespace-nowrap px-4 py-1.5 text-xs text-[#c9d1d9] bg-[#161b22] rounded-full border border-[#30363d] mr-2">策略跟踪</a>
            <a href="javascript:void(0)" onclick="document.getElementById('favpage').scrollIntoView({behavior: 'smooth'});" class="whitespace-nowrap px-4 py-1.5 text-xs text-[#c9d1d9] bg-[#161b22] rounded-full border border-[#30363d]">我的自选</a>
        </div>
    </header>

    <div class="flex flex-1 overflow-hidden max-w-[1400px] mx-auto w-full">
        <aside class="w-56 bg-[#161b22] border-r border-[#30363d] flex-col h-full hidden md:flex shrink-0 z-40">
            <div class="h-16 flex items-center px-5 border-b border-[#30363d]">
                <i class="ph ph-chart-line-up text-2xl text-blue-500 mr-2"></i>
                <div class="flex flex-col">
                    <span class="text-[15px] font-bold text-white tracking-wider leading-tight">股票量化工作台</span>
                    <span class="text-[10px] text-[#8b949e] mt-0.5">数据日：{{ latest }}</span>
                </div>
            </div>
            <nav class="flex-1 py-4 space-y-1">
                <a href="javascript:void(0)" onclick="document.getElementById('top').scrollIntoView({behavior: 'smooth'})" class="flex items-center px-6 py-3 text-[#8b949e] hover:bg-[#1f242c] hover:text-white transition-colors border-l-4 border-transparent cursor-pointer">
                    <i class="ph ph-squares-four mr-3 text-lg"></i> 仪表盘
                </a>
                <a href="javascript:void(0)" onclick="document.getElementById('matrix').scrollIntoView({behavior: 'smooth'})" class="flex items-center px-6 py-3 text-[#8b949e] hover:bg-[#1f242c] hover:text-white transition-colors border-l-4 border-transparent cursor-pointer">
                    <i class="ph ph-crosshair mr-3 text-lg"></i> 选股矩阵
                </a>
                <a href="javascript:void(0)" onclick="document.getElementById('chart').scrollIntoView({behavior: 'smooth'})" class="flex items-center px-6 py-3 text-[#8b949e] hover:bg-[#1f242c] hover:text-white transition-colors border-l-4 border-transparent cursor-pointer">
                    <i class="ph ph-chart-candlestick mr-3 text-lg"></i> 深度分析
                </a>
                <a href="javascript:void(0)" onclick="document.getElementById('backtest').scrollIntoView({behavior: 'smooth'}); setTimeout(loadBacktest, 300);" class="flex items-center px-6 py-3 text-[#8b949e] hover:bg-[#1f242c] hover:text-white transition-colors border-l-4 border-transparent cursor-pointer">
                    <i class="ph ph-strategy mr-3 text-lg"></i> 策略回测
                </a>
                <a href="javascript:void(0)" onclick="document.getElementById('tracking').scrollIntoView({behavior: 'smooth'}); setTimeout(loadTracking, 300);" class="flex items-center px-6 py-3 text-[#8b949e] hover:bg-[#1f242c] hover:text-white transition-colors border-l-4 border-transparent cursor-pointer">
                    <i class="ph ph-trend-up mr-3 text-lg"></i> 策略跟踪
                </a>
                <a href="javascript:void(0)" onclick="document.getElementById('favpage').scrollIntoView({behavior: 'smooth'});" class="flex items-center px-6 py-3 text-[#8b949e] hover:bg-[#1f242c] hover:text-white transition-colors border-l-4 border-transparent cursor-pointer">
                    <i class="ph ph-star mr-3 text-lg"></i> 我的自选
                </a>
            </nav>
        </aside>

        <main id="top" class="flex-1 flex flex-col h-full overflow-y-auto scroll-smooth bg-[#0d1117]" x-data="terminalApp" x-init="init()">
            
            <div class="p-4 md:p-6 space-y-6 md:space-y-8">
                <div class="grid grid-cols-1 md:grid-cols-2 gap-4">
                    <div class="bg-[#161b22] border border-[#30363d] rounded-lg p-5 relative overflow-hidden">
                        <div class="text-[#8b949e] text-sm mb-1">今日触发信号</div>
                        <div class="text-4xl font-bold text-white font-mono">{{ signal_total }} <span class="text-base text-[#8b949e] font-normal">条</span></div>
                        <div class="mt-2 text-xs text-blue-400">独立标的 {{ uniq_stocks }} 只 · 多策略共振 {% if resonance_stocks == 0 %}今日暂无共振{% else %}{{ resonance_stocks }} 只{% endif %}</div>
                        <i class="ph ph-target absolute -right-4 -bottom-4 text-6xl text-blue-500/10"></i>
                    </div>
                    <div class="bg-[#161b22] border border-[#30363d] rounded-lg p-5 relative overflow-hidden">
                        <div class="text-[#8b949e] text-sm mb-1">数据库总量</div>
                        <div class="text-4xl font-bold text-white font-mono">{{ '%.1f'|format(total_rows / 10000) }} <span class="text-base text-[#8b949e] font-normal">万行</span></div>
                        <div class="mt-2 text-xs text-blue-400">覆盖 {{ total_syms }} 只股票</div>
                        <i class="ph ph-database absolute -right-4 -bottom-4 text-6xl text-emerald-500/10"></i>
                    </div>
                </div>

                <div id="matrix" class="bg-[#161b22] border border-[#30363d] rounded-lg flex flex-col scroll-mt-36 md:scroll-mt-20">
                    <div class="px-4 md:px-6 py-4 border-b border-[#30363d] flex flex-col md:flex-row justify-between md:items-center gap-3">
                        <h2 class="text-lg font-bold text-white flex items-center whitespace-nowrap"><i class="ph ph-list-numbers mr-2 text-blue-500"></i> 选股矩阵</h2>
                        <button @click="toggleResonanceSort()"
                                class="whitespace-nowrap text-xs px-3 py-2 rounded-lg border transition-colors flex items-center gap-1"
                                :class="resonanceDesc ? 'bg-yellow-500/20 text-yellow-400 border-yellow-500/40' : 'bg-[#0d1117] text-[#8b949e] border-[#30363d] hover:text-white hover:border-blue-500'">
                            <span class="text-[11px]" x-text="resonanceDesc ? '★' : '☆'"></span>
                            <span x-text="resonanceDesc ? '共振次数 ↓' : '按共振排序'"></span>
                        </button>
                        <div class="relative w-full md:w-72">
                            <i class="ph ph-magnifying-glass absolute left-3 top-1/2 -translate-y-1/2 text-[#8b949e]"></i>
                            <input type="text" x-model="searchInput" @keydown.enter="doSearch()" placeholder="输入代码/名称查询(回车)..." 
                                   class="w-full bg-[#0d1117] border border-[#30363d] rounded-lg pl-9 pr-4 py-2 text-sm text-white focus:outline-none focus:border-blue-500 transition-colors">
                        </div>
                    </div>
                    <p class="px-4 md:px-6 py-2 text-xs text-[#8b949e] leading-snug border-b border-[#21262d] bg-[#0d1117]">* 注：当前展示价格为后复权计算（已包含历史分红送股），非当前实盘即时交易价格。共振次数 = 同一股票当日被不同策略同时选中的个数，★ 高亮为多因子共振（≥2 个策略）。</p>
<div class="overflow-x-auto max-h-[400px]">
                        <table class="w-full text-left border-collapse relative whitespace-nowrap">
                            <thead class="sticky top-0 bg-[#0d1117] z-10 shadow-sm">
                                <tr class="text-[#8b949e] text-sm border-b border-[#30363d]">
                                    <th class="py-3 px-2 font-normal text-center">收藏</th>
                                    <th class="py-3 px-4 md:px-6 font-normal">排名</th>
                                    <th class="py-3 px-4 md:px-6 font-normal">策略标签</th>
                                    <th class="py-3 px-4 md:px-6 font-normal">代码</th>
                                    <th class="py-3 px-4 md:px-6 font-normal">名称</th>
                                    <th class="py-3 px-4 md:px-6 font-normal">现价</th>
                                    <th class="py-3 px-4 md:px-6 font-normal">共振次数</th>
                                </tr>
                            </thead>
                            <tbody class="text-sm">
                                <template x-for="(pick, index) in filteredPicks" :key="'k' + index + '-' + pick.stock_code + '-' + pick.strategy_cn">
                                    <tr @click="loadKline(pick.stock_code, pick.stock_name, pick.strategy_cn, pick.strategy_css)" 
                                        class="border-b border-[#30363d] hover:bg-[#1f242c] cursor-pointer transition-colors group"
                                        :class="activeCode === pick.stock_code ? 'bg-[#1f242c]' : ''">
                                        <td class="py-3 px-2 text-center align-middle">
                                            <button @click.stop="toggleFav(pick)" type="button"
                                                    :class="isFav(pick.stock_code) ? 'text-yellow-400' : 'text-[#3a4048] hover:text-white'"
                                                    class="text-base leading-none cursor-pointer bg-transparent border-0 p-0"
                                                    :title="isFav(pick.stock_code) ? '移出自选' : '加入自选'">
                                                <span x-text="isFav(pick.stock_code) ? '★' : '☆'"></span>
                                            </button>
                                        </td>
                                        <td class="py-3 px-4 md:px-6">
                                            <span class="inline-flex items-center justify-center w-6 h-6 rounded font-bold"
                                                  :class="pick.rank === 1 ? 'bg-yellow-500/20 text-yellow-500' : (pick.rank === 2 ? 'bg-gray-500/20 text-gray-400' : (pick.rank === 3 ? 'bg-orange-500/20 text-orange-400' : 'bg-[#0d1117] text-[#8b949e]'))"
                                                  x-text="pick.rank"></span>
                                        </td>
                                        <td class="py-3 px-4 md:px-6"><span class="px-2 py-1 rounded text-xs border" :class="pick.strategy_css" x-text="pick.strategy_cn"></span></td>
                                        <td class="py-3 px-4 md:px-6 font-mono text-blue-400 group-hover:underline" x-text="pick.stock_code"></td>
                                        <td class="py-3 px-4 md:px-6 text-white" x-text="pick.stock_name"></td>
                                        <td class="py-3 px-4 md:px-6 font-mono text-emerald-400" x-text="pick.price && pick.price > 0 ? Number(pick.price).toFixed(2) : '-'"></td>
                                        <td class="py-3 px-4 md:px-6 text-center">
                                            <span class="inline-flex items-center gap-1 px-2 py-0.5 rounded-md font-mono font-bold"
                                                  :class="pick.resonance >= 2 ? 'bg-yellow-500/20 text-yellow-400 border border-yellow-500/40' : 'bg-[#0d1117] text-[#8b949e] border border-[#21262d]'">
                                                <span x-show="pick.resonance >= 2" class="text-[11px]">★</span><span x-text="pick.resonance"></span>
                                            </span>
                                        </td>
                                    </tr>
                                </template>
                                <template x-if="filteredPicks.length === 0">
                                    <tr><td colspan="7" class="text-center py-8 text-[#8b949e]">未找到符合条件的股票</td></tr>
                                </template>
                            </tbody>
                        </table>
                    </div>
                </div>

                <div id="chart" class="bg-[#161b22] border border-[#30363d] rounded-lg p-4 md:p-6 scroll-mt-36 md:scroll-mt-20">
                    <div class="flex flex-col md:flex-row justify-between md:items-center gap-2 mb-4">
                        <div class="flex items-center flex-wrap gap-3">
                            <h2 class="text-lg font-bold text-white">个股深度分析</h2>
                            <span class="text-sm text-[#c9d1d9] bg-[#0d1117] px-3 py-1 rounded border border-[#30363d] font-mono">
                                <span x-text="activeCode || '-'"></span> <span x-text="activeName || '-'"></span>
                            </span>
                            <span x-show="activeStrategy" class="text-xs px-2 py-1 rounded border" :class="activeStrategyCss" x-text="'今日入选：' + activeStrategy"></span>
                            <span x-show="!activeStrategy && activeCode" class="text-xs px-2 py-1 rounded border border-gray-500/30 bg-gray-500/10 text-gray-400">今日未触发策略</span>
                        </div>
                    </div>
                    <div x-show="chartMsg" class="-mt-2 mb-3 text-sm text-yellow-400/90 bg-yellow-500/10 border border-yellow-500/30 rounded px-3 py-2" x-text="chartMsg"></div>
                    <div id="proChart" class="w-full h-[400px] md:h-[500px]"></div>
                </div>

                <div id="backtest" class="bg-[#161b22] border border-[#30363d] rounded-lg p-4 md:p-6 scroll-mt-36 md:scroll-mt-20">
                    <div class="flex flex-col md:flex-row justify-between md:items-center gap-2 mb-4">
                        <div class="flex items-center space-x-3">
                            <h2 class="text-lg font-bold text-white flex items-center">
                                <i class="ph ph-chart-line-up mr-2 text-emerald-500"></i> 综合策略回测 (T+1 等权)
                            </h2>
                            <span class="text-xs text-[#8b949e] bg-[#0d1117] px-2 py-1 rounded border border-[#30363d]">初始净值 1.000 · 近30日</span>
                        </div>
                    </div>
                    <p class="text-xs text-[#8b949e] leading-snug -mt-2 mb-4">注：模拟A股实盘规则（当日买入次日方可卖出），每只入选股票分配同等资金量买入，不计算手续费与滑点。</p>
                    <div id="backtestChart" class="w-full h-[350px] md:h-[400px] min-h-[300px]"></div>
                    <div id="backtestMetrics" class="grid grid-cols-1 sm:grid-cols-3 gap-3 mt-5"></div>
                </div>
                
                <div id="tracking" class="bg-[#161b22] border border-[#30363d] rounded-lg p-4 md:p-6 scroll-mt-36 md:scroll-mt-20">
                    <div class="flex flex-col md:flex-row justify-between md:items-center gap-2 mb-4">
                        <div class="flex items-center space-x-3">
                            <h2 class="text-lg font-bold text-white flex items-center">
                                <i class="ph ph-trend-up mr-2 text-purple-400"></i> 策略跟踪（闭环复盘）
                            </h2>
                            <span class="text-xs text-[#8b949e] bg-[#0d1117] px-2 py-1 rounded border border-[#30363d]" x-text="'样本 ' + trackSummary.dates_n + ' 个选股日 · 后复权口径'"></span>
                        </div>
                    </div>
                    <p class="text-xs text-[#8b949e] leading-snug -mt-2 mb-4">注：对系统历史每次选出的股票，按后复权收盘价模拟持有 T+1 / T+3 / T+5 个交易日的胜率与平均收益（纯复盘，非实盘，不构成投资建议）。盘后自动更新。</p>
                    <div id="trackKpis" class="grid grid-cols-1 sm:grid-cols-3 gap-3 mb-4"></div>
                    <div id="trackChart" class="w-full h-[320px]"></div>
                </div>

                <div id="favpage" class="bg-[#161b22] border border-[#30363d] rounded-lg p-4 md:p-6 scroll-mt-36 md:scroll-mt-20 mb-4">
                    <div class="flex items-center justify-between mb-3">
                        <h2 class="text-lg font-bold text-white flex items-center"><i class="ph ph-star mr-2 text-yellow-400"></i> 我的自选</h2>
                        <span class="text-xs text-[#8b949e]">存于本地浏览器缓存，仅本机可见</span>
                    </div>
                    <template x-for="(f, fi) in favorites" :key="f.code">
                        <div class="flex items-center justify-between gap-2 border-b border-[#21262d] py-2.5 text-sm">
                            <div class="flex items-center gap-3 min-w-0">
                                <span class="text-yellow-400 shrink-0">★</span>
                                <span class="font-mono text-blue-400 shrink-0" x-text="f.code"></span>
                                <span class="text-white truncate" x-text="f.name"></span>
                                <span x-show="f.resonance >= 2" class="text-[10px] px-1.5 py-0.5 rounded bg-yellow-500/20 text-yellow-400 border border-yellow-500/40 shrink-0" x-text="'共振 ' + f.resonance"></span>
                            </div>
                            <div class="flex items-center gap-3 shrink-0">
                                <span class="font-mono text-emerald-400" x-text="f.price > 0 ? Number(f.price).toFixed(2) : '-'"></span>
                                <button @click="removeFav(f.code)" class="text-xs px-2 py-1 rounded border border-[#30363d] text-[#8b949e] hover:text-rose-400 hover:border-rose-400/40 cursor-pointer">移出</button>
                            </div>
                        </div>
                    </template>
                    <p x-show="favorites.length === 0" class="text-sm text-[#8b949e] py-4">还未添加自选——在选股矩阵每行左侧点击 ☆ 即可收藏该标的（保存在本浏览器，刷新不丢）。</p>
                </div>

<section id="aireport" class="bg-[#161b22] border border-[#30363d] rounded-lg p-4 md:p-6 mb-4"><div><h2 class="text-lg font-bold text-white flex items-center mb-1"><i class="ph ph-robot mr-2 text-cyan-400"></i> AI 深度研报</h2><p class="text-xs text-[#8b949e] leading-snug mt-1">* 注：本研报由内置 AI 网关自动生成（如需配置，请参阅 .env.example），仅技术研究参考，不构成投资建议。</p><div id="aiReportBox" class="text-[13px] text-[#c9d1d9] leading-relaxed whitespace-pre-wrap"><span style="color:#8b949e;font-size:12px">研报加载中…</span></div></div></section>
                
                <footer class="mt-10 pt-8 pb-10 px-4 w-full border-t border-[#30363d]/60">
                    <div class="max-w-3xl mx-auto">
                        <!-- 红色标题 -->
                        <div class="text-center mb-4">
                            <h3 class="text-[14px] font-bold text-rose-500 inline-flex items-center gap-1.5">
                                <i class="ph ph-shield-warning text-base"></i> 免责声明与风险提示
                            </h3>
                        </div>

                        <!-- 无边框纯文字版金字塔 -->
                        <div class="space-y-2 mb-6">
                            <p class="text-[13px] text-[#e6edf3] tracking-wide" style="text-align: justify; text-indent: 2em; line-height: 1.5;">
                                本工具仅供技术研究与量化复盘，<b>绝对不构成任何投资建议</b>。
                            </p>
                            <p class="text-[13px] text-[#8b949e]" style="text-align: justify; text-indent: 2em; line-height: 1.5;">
                                本系统所展示的所有数据、图表及选股结果，均基于历史行情与公开信息经算法模型自动生成。<b>历史表现绝不代表未来收益</b>，量化模型存在固有失效风险。
                            </p>
                            <p class="text-[13px] text-[#8b949e]" style="text-align: justify; text-indent: 2em; line-height: 1.5;">
                                本工具不提供任何证券投资咨询服务或收益承诺。使用者需自行承担因使用本代码、衍生部署、私自建站或据此操作所产生的一切风险与后果，<b>本项目及原开发者不承担任何连带法律责任</b>。
                            </p>
                        </div>

                        <!-- 版权与联系我（横向单行，竖线加粗醒目） -->
                        <div class="flex flex-wrap items-center justify-center text-[12px] text-[#8b949e]">
                            <span>© 2026 itboy365. All rights reserved.</span>
                            <span class="mx-3 text-[#666] font-black text-[14px]">|</span>
                            <a href="https://github.com/itboy365" target="_blank" class="flex items-center gap-1.5 text-[#8b949e] hover:text-[#e6edf3] transition-colors" style="text-decoration: none;">
                                <i class="ph ph-github-logo text-base"></i> GitHub
                            </a>
                        </div>
                    </div>
                </footer>
            </div>
        </main>
    </div>

    <script>
        let myChart = null;
        let backtestChart = null;
        let trackChartInst = null;
        // ✅ 核心修复：监听容器宽高变化，彻底解决隐藏时初始化导致的黑屏
        const observeChart = (element, callback) => {
            const observer = new ResizeObserver(() => {
                callback();
            });
            observer.observe(element);
        };

        window.renderProChart = function(klineData) {
            if (!myChart) { myChart = echarts.init(document.getElementById('proChart'), 'dark'); }
            if (!klineData || klineData.length === 0) { myChart.clear(); return; }

            let dates = klineData.map(d => d.date);
            let rawData = klineData.map(d => [d.open, d.close, d.low, d.high]);
            let volumeData = klineData.map((d, i) => [i, d.volume, d.close > d.open ? 1 : -1]);
            
            let ma5Data = [];
            for (let i = 0; i < rawData.length; i++) {
                if (i < 4) { ma5Data.push('-'); continue; }
                let sum = 0;
                for (let j = 0; j < 5; j++) sum += rawData[i - j][1];
                ma5Data.push((sum / 5).toFixed(2));
            }

            const option = {
                backgroundColor: 'transparent',
                tooltip: { confine: true, trigger: 'axis', axisPointer: { type: 'cross' }, backgroundColor: 'rgba(22, 27, 34, 0.95)', borderColor: '#30363d', textStyle: { color: '#c9d1d9' } },
                axisPointer: { link: [{ xAxisIndex: 'all' }], label: { backgroundColor: '#30363d' } },
                grid: [ { left: '5%', right: '5%', height: '60%', top: '10%' }, { left: '5%', right: '5%', height: '20%', top: '75%' } ],
                xAxis: [
                    { type: 'category', data: dates, scale: true, boundaryGap: false, axisLine: { lineStyle: { color: '#30363d' } }, splitLine: { show: false }, axisLabel: { color: '#8b949e', margin: 10 } },
                    { type: 'category', gridIndex: 1, data: dates, scale: true, boundaryGap: false, axisLine: { lineStyle: { color: '#30363d' } }, axisTick: { show: false }, splitLine: { show: false }, axisLabel: { show: false } }
                ],
                yAxis: [
                    { scale: true, splitLine: { lineStyle: { color: '#21262d', type: 'dashed' } }, axisLabel: { color: '#8b949e' } },
                    { scale: true, gridIndex: 1, splitNumber: 2, axisLabel: { show: false }, axisLine: { show: false }, axisTick: { show: false }, splitLine: { show: false } }
                ],
                dataZoom: [
                    { type: 'inside', xAxisIndex: [0, 1], start: 60, end: 100 },
                    { show: true, xAxisIndex: [0, 1], type: 'slider', bottom: '2%', height: 20, borderColor: '#30363d', fillerColor: 'rgba(47, 129, 247, 0.2)', handleStyle: { color: '#2f81f7' } }
                ],
                series: [
                    { name: '日K', type: 'candlestick', data: rawData, itemStyle: { color: '#ff3b30', color0: '#00c853', borderColor: '#ff3b30', borderColor0: '#00c853' } },
                    { name: 'MA5', type: 'line', data: ma5Data, smooth: true, lineStyle: { opacity: 0.9, width: 1.5, color: '#f59e0b' }, symbol: 'none' },
                    { name: '成交量', type: 'bar', xAxisIndex: 1, yAxisIndex: 1, data: volumeData, itemStyle: { color: (params) => params.data[2] > 0 ? 'rgba(255, 59, 48, 0.6)' : 'rgba(0, 200, 83, 0.6)' } }
                ]
            };
            myChart.setOption(option);
            myChart.resize();
        };

        window.loadAiReport = function() {
            fetch('/api/ai_report')
                .then(r => r.json())
                .then(d => {
                    const box = document.getElementById('aiReportBox');
                    if (!box) return;
                    if (d.has_data && d.content) {
                        const head = document.createElement('div');
                        head.innerHTML = '<b>【' + d.report_date + '】</b>';
                        head.style.marginTop = '12px';
                        head.style.marginBottom = '8px';
                        let reportText = (d.content || '');
                        reportText = reportText.replace('本研报由大模型自动生成，仅供研究参考。', '').trim();
                        const reportBody = document.createElement('div');
                        reportBody.textContent = reportText;
                        box.innerHTML = '';
                        box.appendChild(head);
                        box.appendChild(reportBody);
                    } else {
                        box.innerHTML = '<span style="color:#8b949e;font-size:12px">暂无研报（策略流水线运行后自动生成）</span>';
                    }
                })
                .catch(() => {
                    const box = document.getElementById('aiReportBox');
                    if (box) box.innerHTML = '<span style="color:#8b949e;font-size:12px">研报加载失败</span>';
                });
        };

window.loadBacktest = function() {
            let container = document.getElementById('backtestChart');
            // 每次点击都重新实例化，防止容器尺寸变化导致的问题
            if (!backtestChart) { 
                backtestChart = echarts.init(container, 'dark'); 
                // 关键修复：监听容器的尺寸变化，一旦宽高不为 0，立即重绘
                observeChart(container, () => { backtestChart.resize(); });
            } else {
                backtestChart.resize();
            }
            
            fetch('/api/backtest')
                .then(res => res.json())
                .then(data => {
                    const series = (data && data.series) ? data.series : (Array.isArray(data) ? data : []);
                    const metrics = (data && data.metrics) ? data.metrics : null;
                    if (!series || series.length === 0) {
                        backtestChart.clear();
                        backtestChart.setOption({ title: { text: '暂无足够数据生成回测曲线', left: 'center', top: 'center', textStyle: { color: '#8b949e', fontSize: 14 } } });
                        window.renderBacktestMetrics && window.renderBacktestMetrics(null);
                        return;
                    }
                    let dates = series.map(d => d.date);
                    let navs = series.map(d => d.nav);
                    
                    const option = {
                        backgroundColor: 'transparent',
                        tooltip: { confine: true, trigger: 'axis', backgroundColor: 'rgba(22, 27, 34, 0.95)', borderColor: '#30363d', textStyle: { color: '#c9d1d9' }, formatter: '{b}<br/>净值: <b>{c}</b>' },
                        grid: { left: '5%', right: '5%', height: '75%', top: '10%' },
                        xAxis: { type: 'category', data: dates, boundaryGap: false, axisLine: { lineStyle: { color: '#30363d' } }, axisLabel: { color: '#8b949e' } },
                        yAxis: { type: 'value', scale: true, splitLine: { lineStyle: { color: '#21262d', type: 'dashed' } }, axisLabel: { color: '#8b949e' } },
                        series: [{
                            name: '策略净值', type: 'line', data: navs, smooth: true,
                            lineStyle: { width: 3, color: '#10b981' },
                            areaStyle: { color: new echarts.graphic.LinearGradient(0, 0, 0, 1, [{ offset: 0, color: 'rgba(16, 185, 129, 0.3)' }, { offset: 1, color: 'rgba(16, 185, 129, 0)' }]) },
                            itemStyle: { color: '#10b981' }
                        }]
                    };
                    backtestChart.setOption(option, true);
                    backtestChart.resize();
                    window.renderBacktestMetrics && window.renderBacktestMetrics(metrics);
                })
                .catch(err => console.error("加载回测失败", err));
        };

        window.renderBacktestMetrics = function(m) {
            const box = document.getElementById('backtestMetrics');
            if (!box) return;
            if (!m) { box.innerHTML = ''; return; }
            const fmtVal = (v, d, suffix) => {
                if (v === null || v === undefined) return '-';
                const num = Number(v);
                if (isNaN(num)) return '-';
                return num.toFixed(d) + (suffix || '');
            };
            const cards = [
                { label: '最大回撤', value: fmtVal(m.max_drawdown, 2, '%'), color: '#f85149', sub: '净值峰谷最大跌幅（后复权口径）' },
                { label: '夏普比率', value: fmtVal(m.sharpe, 2, ''), color: '#58a6ff', sub: '年化口径 · 无风险利率取 0 · 波动率用回测日收益' },
                { label: '胜率', value: fmtVal(m.win_rate, 1, '%'), color: '#3fb950', sub: '回测区间内正收益周期占比（T+1 等权）' }
            ];
            box.innerHTML = cards.map(c =>
                '<div class="bg-[#0d1117] border border-[#30363d] rounded-lg p-4">' +
                '<div class="text-xs text-[#8b949e] mb-1">' + c.label + '</div>' +
                '<div class="text-2xl font-bold font-mono" style="color:' + c.color + '">' + c.value + '</div>' +
                '<div class="text-xs text-[#8b949e] mt-1 leading-snug">' + c.sub + '</div></div>'
            ).join('');
        };

        window.loadTracking = function() {
            const el = document.getElementById('trackChart');
            if (!el) return;
            fetch('/api/picks_performance')
                .then(r => r.json())
                .then(d => {
                    const kpiBox = document.getElementById('trackKpis');
                    try {
                        const rootEl = document.querySelector('[x-data]') || document.body;
                        const st = (window.Alpine && window.Alpine.$data) ? window.Alpine.$data(rootEl) : null;
                        if (st && st.trackSummary) st.trackSummary.dates_n = (d.summary && d.summary.dates_n) ? d.summary.dates_n : 0;
                    } catch (tsErr) { console.warn('trackSummary同步失败', tsErr); }
                    if (kpiBox) {
                        if (d.has_data && d.summary && d.summary.dates_n > 0) {
                            const fmtPct = (v, dig) => (v === null || v === undefined) ? '-' : Number(v).toFixed(dig);
                            const cards = [
                                { label: 'T+1 胜率', value: fmtPct(d.summary.wr_t1, 1), sub: '平均收益 ' + fmtPct(d.summary.avg_t1, 3) + '（后复权）' },
                                { label: 'T+3 胜率', value: fmtPct(d.summary.wr_t3, 1), sub: '平均收益 ' + fmtPct(d.summary.avg_t3, 3) + '（后复权）' },
                                { label: 'T+5 胜率', value: fmtPct(d.summary.wr_t5, 1), sub: '平均收益 ' + fmtPct(d.summary.avg_t5, 3) + '（后复权）' }
                            ];
                            kpiBox.innerHTML = cards.map(c =>
                                '<div class="bg-[#0d1117] border border-[#30363d] rounded-lg p-4">' +
                                '<div class="text-xs text-[#8b949e] mb-1">' + c.label + '</div>' +
                                '<div class="text-2xl font-bold font-mono text-cyan-400">' + c.value + '%</div>' +
                                '<div class="text-xs text-[#8b949e] mt-1 leading-snug">' + c.sub + '</div></div>'
                            ).join('');
                        } else {
                            kpiBox.innerHTML = '<div class="col-span-full text-sm text-[#8b949e] bg-[#0d1117] border border-[#30363d] rounded-lg p-4">跟踪数据暂未生成，盘后自动更新。</div>';
                        }
                    }
                    if (!trackChartInst) {
                        trackChartInst = echarts.init(el, 'dark');
                        observeChart(el, function() { trackChartInst.resize(); });
                    }
                    if (!d.has_data || !d.dates || d.dates.length === 0) {
                        trackChartInst.clear();
                        trackChartInst.setOption({ title: { text: '暂无跟踪数据（盘后自动更新）', left: 'center', top: 'center', textStyle: { color: '#8b949e', fontSize: 14 } } });
                        return;
                    }
                    const ds = d.dates.map(function(x) { return String(x.date).slice(5); });
                    const option = {
                        backgroundColor: 'transparent',
                        tooltip: { trigger: 'axis', confine: true, backgroundColor: 'rgba(22,27,34,0.95)', borderColor: '#30363d', textStyle: { color: '#c9d1d9' }, valueFormatter: function(v) { return (v === null || v === undefined) ? '-' : v + '%'; } },
                        legend: { data: ['T+1 胜率', 'T+3 胜率', 'T+5 胜率'], textStyle: { color: '#8b949e' }, top: 0 },
                        grid: { left: '8%', right: '4%', top: 46, bottom: 8, containLabel: true },
                        xAxis: { type: 'category', data: ds, axisLine: { lineStyle: { color: '#30363d' } }, axisLabel: { color: '#8b949e' } },
                        yAxis: { type: 'value', min: 0, max: 100, axisLabel: { formatter: '{value}%', color: '#8b949e' }, splitLine: { lineStyle: { color: '#21262d', type: 'dashed' } } },
                        series: [
                            { name: 'T+1 胜率', type: 'line', data: d.dates.map(function(x) { return x.wr_t1; }), connectNulls: true, smooth: true, lineStyle: { width: 2, color: '#f59e0b' }, itemStyle: { color: '#f59e0b' } },
                            { name: 'T+3 胜率', type: 'line', data: d.dates.map(function(x) { return x.wr_t3; }), connectNulls: true, smooth: true, lineStyle: { width: 2, color: '#3b82f6' }, itemStyle: { color: '#3b82f6' } },
                            { name: 'T+5 胜率', type: 'line', data: d.dates.map(function(x) { return x.wr_t5; }), connectNulls: true, smooth: true, lineStyle: { width: 2, color: '#10b981' }, itemStyle: { color: '#10b981' } }
                        ]
                    };
                    trackChartInst.setOption(option, true);
                    trackChartInst.resize();
                })
                .catch(err => console.error('跟踪数据加载失败', err));
        };

        document.addEventListener('alpine:init', () => {
            Alpine.data('terminalApp', () => ({
                picks: initialPicks,
                searchInput: '',
                activeCode: '',
                activeName: '',
                activeStrategy: '',
                activeStrategyCss: '',
                resonanceDesc: false,
                trackSummary: { dates_n: 0 },
                chartMsg: '',
                favorites: (function() { try { return JSON.parse(localStorage.getItem('qx_favs') || '[]'); } catch (e) { return []; } })(),
                
                get filteredPicks() {
                    let list = this.picks;
                    if (this.searchInput) {
                        const q = this.searchInput.trim();
                        const codeMatch = q.match(/\d{6}/);
                        const qCode = codeMatch ? codeMatch[0] : '';
                        const qName = q.replace(/\d{6}/, '').trim();
                        list = this.picks.filter(p => {
                            let matchCode = qCode ? p.stock_code.includes(qCode) : false;
                            let matchName = qName ? p.stock_name.includes(qName) : false;
                            return matchCode || matchName || p.stock_name.includes(q) || p.stock_code.includes(q);
                        });
                    }
                    if (this.resonanceDesc) {
                        list = [...list].sort((a, b) => (b.resonance || 0) - (a.resonance || 0) || (a.rank || 0) - (b.rank || 0));
                    }
                    return list;
                },

                toggleResonanceSort() {
                    this.resonanceDesc = !this.resonanceDesc;
                },

                isFav(code) {
                    return this.favorites.some(function(f) { return f.code === code; });
                },

                toggleFav(pick) {
                    if (this.isFav(pick.stock_code)) {
                        this.favorites = this.favorites.filter(function(f) { return f.code !== pick.stock_code; });
                    } else {
                        this.favorites.push({ code: pick.stock_code, name: pick.stock_name, price: pick.price, resonance: pick.resonance });
                    }
                    this.saveFavs();
                },

                removeFav(code) {
                    this.favorites = this.favorites.filter(function(f) { return f.code !== code; });
                    this.saveFavs();
                },

                saveFavs() {
                    try { localStorage.setItem('qx_favs', JSON.stringify(this.favorites)); } catch (e) {}
                },
                
                init() {
                    if (this.picks.length > 0) {
                        this.loadKline(this.picks[0].stock_code, this.picks[0].stock_name, this.picks[0].strategy_cn, this.picks[0].strategy_css);
                    } else {
                        this.loadKline('600519', '贵州茅台');
                    }
                    // 延迟加载回测，确保 DOM 渲染完成
                    setTimeout(() => { try { if (window.loadBacktest) window.loadBacktest(); } catch (loadBtErr) { console.error('loadBacktest', loadBtErr); } try { if (window.loadTracking) window.loadTracking(); } catch (trkErr) { console.error('loadTracking', trkErr); } if (window.loadAiReport) window.loadAiReport(); }, 500);
                },
                
                doSearch() {
                    let q = this.searchInput.trim();
                    if (!q) { 
                        if(this.picks.length > 0) this.loadKline(this.picks[0].stock_code, this.picks[0].stock_name, this.picks[0].strategy_cn, this.picks[0].strategy_css);
                        return; 
                    }
                    
                    let match = this.picks.find(p => p.stock_code === q || p.stock_name.includes(q));
                    if (match) {
                        this.loadKline(match.stock_code, match.stock_name, match.strategy_cn, match.strategy_css);
                    } else {
                        this.loadKline(q, '', '', '');
                    }
                },
                
                loadKline(code, name, strategy = null, strategyCss = null) {
                    if (!strategy) {
                        const match = this.picks.find(p => p.stock_code === code);
                        if (match) {
                            strategy = match.strategy_cn;
                            strategyCss = match.strategy_css;
                        }
                    }
                    
                    this.activeCode = code;
                    this.activeName = name;
                    this.activeStrategy = strategy || '';
                    this.activeStrategyCss = strategyCss || '';

                    // 加载中提示
                    this.chartMsg = '加载中...';
                    try { this.showLoading = true; } catch (e) {}

                    fetch('/api/search_stock?q=' + encodeURIComponent(code))
                        .then(res => res.json())
                        .then(data => {
                            if(!this.activeName && data.name) this.activeName = data.name;
                            if(data && data.kline && data.kline.length > 0) {
                                this.chartMsg = '';
                                try { this.showLoading = false; } catch (e) {}
                                if(window.renderProChart) window.renderProChart(data.kline);
                            } else {
                                this.chartMsg = '未找到该股票的行情（可能未上市或代码不存在）';
                                if(window.renderProChart) window.renderProChart([]);
                            }
                        })
                        .catch(err => console.error("加载K线失败", err));
                }
            }));
        });

        window.addEventListener('resize', () => { 
            if(myChart) myChart.resize(); 
            if(backtestChart) backtestChart.resize();
            if(trackChartInst) trackChartInst.resize();
        });
    </script>
</body>
</html>
'''

@app.route('/')
def index():
    conn = get_conn()
    latest = conn.execute("SELECT MAX(pick_date) FROM daily_picks").fetchone()[0]
    picks = enrich_picks(conn, latest) if latest else []
    # 共振次数：同一股票当日被几个不同策略同时选中
    if picks and latest:
        resonance_map = {}
        for r in conn.execute(
                "SELECT stock_code, COUNT(DISTINCT strategy) FROM daily_picks "
                "WHERE pick_date=? GROUP BY stock_code", (latest,)).fetchall():
            resonance_map[str(r[0])] = int(r[1])
        for p_row in picks:
            p_row['resonance'] = resonance_map.get(p_row['stock_code'], 1)
    # 今日信号统计（服务端实算）：触发信号条数 / 独立标的只数 / 多策略共振只数
    signal_total = len(picks)
    uniq_stocks = len({p['stock_code'] for p in picks})
    resonance_stocks = sum(1 for v in resonance_map.values() if v >= 2) if picks and latest else 0
    # 数据库总量（动态实算，替代硬编码）
    total_rows = conn.execute("SELECT COUNT(*) FROM stock_daily").fetchone()[0]
    total_syms = conn.execute("SELECT COUNT(DISTINCT symbol) FROM stock_daily").fetchone()[0]
    conn.close()
    
    return render_template_string(HTML,
        picks=picks, 
        picks_json=json.dumps(picks),
        latest=latest,
        signal_total=signal_total,
        uniq_stocks=uniq_stocks,
        resonance_stocks=resonance_stocks,
        total_rows=total_rows,
        total_syms=total_syms
    )

@app.route('/api/search_stock')
def api_search_stock():
    q = request.args.get('q', '').strip()
    if not q: return jsonify({'error': 'empty query'}), 400
        
    conn = get_conn()
    sym = str(q)[-6:] if q[:6].isdigit() else None
    name = None
    
    if not sym:
        r = conn.execute("SELECT symbol, name FROM stock_names WHERE name LIKE ?", (f'%{q}%',)).fetchone()
        if r:
            sym = r[0].split('.')[-1]
            name = r[1]
    else:
        r = conn.execute("SELECT name FROM stock_names WHERE symbol LIKE ?", (f'%.{sym}',)).fetchone()
        if r: name = r[0]

    if not sym:
        conn.close()
        return jsonify({'name': q, 'kline': []})

    rows = conn.execute(
        "SELECT date, open, high, low, close, volume FROM stock_daily "
        "WHERE symbol=? ORDER BY date DESC LIMIT 120", (sym,)).fetchall()
    rows.reverse()
    data = [{'date': r[0], 'open': round(r[1],2), 'high': round(r[2],2),
             'low': round(r[3],2), 'close': round(r[4],2),
             'volume': round(r[5]/10000, 1)} for r in rows]
             
    conn.close()
    return jsonify({'code': sym, 'name': name or sym, 'kline': data})

@app.route('/api/backtest')
def api_backtest():
    conn = get_conn()
    data = calculate_backtest(conn)
    metrics = _risk_metrics(data)
    conn.close()
    return jsonify({'series': data, 'metrics': metrics})

@app.route('/api/picks_performance')
def api_picks_performance():
    # 策略跟踪看板数据：按选股日汇总 T+1/T+3/T+5 胜率与平均收益（后复权模拟复盘）
    conn = get_conn()
    try:
        rows = conn.execute(
            "SELECT pick_date, COUNT(*) AS n, "
            "SUM(CASE WHEN ret_t1 IS NOT NULL THEN 1 ELSE 0 END) t1n, "
            "SUM(CASE WHEN ret_t1 > 0 THEN 1 ELSE 0 END) t1w, AVG(ret_t1) t1a, "
            "SUM(CASE WHEN ret_t3 IS NOT NULL THEN 1 ELSE 0 END) t3n, "
            "SUM(CASE WHEN ret_t3 > 0 THEN 1 ELSE 0 END) t3w, AVG(ret_t3) t3a, "
            "SUM(CASE WHEN ret_t5 IS NOT NULL THEN 1 ELSE 0 END) t5n, "
            "SUM(CASE WHEN ret_t5 > 0 THEN 1 ELSE 0 END) t5w, AVG(ret_t5) t5a "
            "FROM picks_performance GROUP BY pick_date ORDER BY pick_date").fetchall()
        agg = conn.execute(
            "SELECT SUM(CASE WHEN ret_t1 > 0 THEN 1 ELSE 0 END), COUNT(ret_t1), AVG(ret_t1), "
            "SUM(CASE WHEN ret_t3 > 0 THEN 1 ELSE 0 END), COUNT(ret_t3), AVG(ret_t3), "
            "SUM(CASE WHEN ret_t5 > 0 THEN 1 ELSE 0 END), COUNT(ret_t5), AVG(ret_t5) "
            "FROM picks_performance").fetchone()
    except Exception:
        rows = []
        agg = None
    conn.close()
    data = []
    for r in rows:
        d_, n, t1n, t1w, t1a, t3n, t3w, t3a, t5n, t5w, t5a = r
        data.append({"date": d_, "n": n,
                     "wr_t1": round(t1w / t1n * 100.0, 1) if t1n else None,
                     "wr_t3": round(t3w / t3n * 100.0, 1) if t3n else None,
                     "wr_t5": round(t5w / t5n * 100.0, 1) if t5n else None,
                     "avg_t1": round(t1a, 3) if t1a is not None else None,
                     "avg_t3": round(t3a, 3) if t3a is not None else None,
                     "avg_t5": round(t5a, 3) if t5a is not None else None})
    if not data:
        return jsonify({"has_data": False, "dates": [], "summary": {}})
    def wr(w, n):
        return round(w / n * 100.0, 1) if n else None
    summary = {"dates_n": len(data),
               "wr_t1": wr(agg[0], agg[1]), "avg_t1": round(agg[2], 3) if agg and agg[2] is not None else None,
               "wr_t3": wr(agg[3], agg[4]), "avg_t3": round(agg[5], 3) if agg and agg[5] is not None else None,
               "wr_t5": wr(agg[6], agg[7]), "avg_t5": round(agg[8], 3) if agg and agg[8] is not None else None}
    return jsonify({"has_data": True, "dates": data, "summary": summary})


@app.route('/api/ai_report')
def api_ai_report():
    conn = get_conn()
    try:
        row = conn.execute(
            "SELECT report_date, content, model, created_at FROM ai_reports ORDER BY report_date DESC LIMIT 1"
        ).fetchone()
    except Exception:
        row = None
    conn.close()
    if not row:
        return jsonify({'has_data': False})
    return jsonify({'has_data': True, 'report_date': row[0], 'content': row[1],
                    'model': row[2], 'created_at': row[3]})


if __name__ == '__main__':
    from waitress import serve
    print(f" 股票量化工作台 已启动🚀: 0.0.0.0:{WEB_PORT}（可用环境变量 WEB_PORT 覆盖）")
    serve(app, host='0.0.0.0', port=WEB_PORT, threads=8)