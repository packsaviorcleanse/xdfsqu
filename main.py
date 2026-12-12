"""Sequoia-X V2 主程序入口。

两种运行模式：
  python main.py               # 日常模式：8进程增量补数据 + 跑策略 + 飞书推送（2~3分钟）
  python main.py --backfill    # 回填模式：baostock 拉全市场历史K线（首次/补数据用，约12分钟）
"""

import argparse
import os
import sqlite3
import sys
from dotenv import load_dotenv
load_dotenv()

from datetime import date

import socket
socket.setdefaulttimeout(10.0)

from sequoia_x.core.config import get_settings
from sequoia_x.core.logger import get_logger
from sequoia_x.data.engine import DataEngine
from sequoia_x.notify.feishu import FeishuNotifier
from sequoia_x.strategy.base import BaseStrategy
from sequoia_x.strategy.high_tight_flag import HighTightFlagStrategy
from sequoia_x.strategy.limit_up_shakeout import LimitUpShakeoutStrategy
from sequoia_x.strategy.ma_volume import MaVolumeStrategy
from sequoia_x.strategy.turtle_trade import TurtleTradeStrategy
from sequoia_x.strategy.uptrend_limit_down import UptrendLimitDownStrategy
from sequoia_x.strategy.rps_breakout import RpsBreakoutStrategy
from sequoia_x.strategy.private_placement import PrivatePlacementStrategy
from sequoia_x.strategy.rps_multi_period import RpsMultiPeriodStrategy


def main() -> None:
    parser = argparse.ArgumentParser(description="Sequoia-X V2 选股系统")
    parser.add_argument(
        "--backfill",
        action="store_true",
        help="回填模式：通过 baostock 拉取全市场历史 K 线（约12分钟）",
    )
    args = parser.parse_args()

    try:
        # 1. 初始化配置
        settings = get_settings()

        # 2. 初始化日志
        logger = get_logger(__name__)
        logger.info("Sequoia-X V2 启动")

        # 3. 初始化数据引擎
        engine = DataEngine(settings)

        if args.backfill:
            # ── 回填模式：单线程保守拉历史 K 线，自动多轮重跑 ──
            logger.info("进入回填模式...")
            all_symbols = engine.get_all_symbols()
            engine.backfill(all_symbols)
            logger.info("Sequoia-X V2 回填模式运行完成")
            return

        # ── 日常模式：单次 API 补今天 + 策略 + 推送 ──
        # 数据库存在性检查：无数据时给出友好中文提示（首次部署请先 --backfill 或放入示例库）
        try:
            _probe = sqlite3.connect(engine.db_path, timeout=15)
            _has_data = _probe.execute("SELECT COUNT(*) FROM stock_daily").fetchone()[0] > 0
            _probe.close()
        except Exception:
            _has_data = False
        if not _has_data:
            print("未找到数据库文件，请确保已下载示例库并放入 data/ 目录，或运行 python main.py --backfill 建库")
            sys.exit(1)

        logger.info("开始拉取最新快照...")
        count = engine.sync_today_bulk()
        logger.info(f"快照同步完成，写入 {count} 只股票")
        
        # ✅ 修复：防止数据拉取失败导致全盘算错
        #    重跑场景：数据可能在上次崩溃前已入库——用"今日在库行数"校验，而不是本次拉取的增量
        if count < 4000:
            import sqlite3 as _sqlite3
            _today_str = date.today().strftime("%Y-%m-%d")
            _rc = _sqlite3.connect(engine.db_path, timeout=15)
            _today_rows = _rc.execute("SELECT COUNT(*) FROM stock_daily WHERE date=?", (_today_str,)).fetchone()[0]
            _rc.close()
            if _today_rows >= 4000:
                logger.info(f"今日({_today_str})数据已在库 {_today_rows} 行，判定为重跑场景，继续执行策略")
            else:
                logger.error(f"⚠️ 数据同步异常：本次拉取 {count} 只，且今日在库仅 {_today_rows} 行（正常应大于 4000）。为防止产生错误选股，今日暂停策略计算！")
                sys.exit(1)

        # 4. 策略列表（新增策略在此追加即可）
        strategies: list[BaseStrategy] = [
            MaVolumeStrategy(engine=engine, settings=settings),
            TurtleTradeStrategy(engine=engine, settings=settings),
            HighTightFlagStrategy(engine=engine, settings=settings),
            LimitUpShakeoutStrategy(engine=engine, settings=settings),
            UptrendLimitDownStrategy(engine=engine, settings=settings),
            RpsBreakoutStrategy(engine=engine, settings=settings),
            PrivatePlacementStrategy(engine=engine, settings=settings),
            RpsMultiPeriodStrategy(engine=engine, settings=settings),
        ]

        notifier = FeishuNotifier(settings)
        # ── 基础股票池开关（USE_BASE_POOL=True 时剔除 ST/次新/低价）──
        pool_filter = None
        if os.environ.get("USE_BASE_POOL", "").lower() in ("1", "true", "yes"):
            try:
                from sequoia_x.core.stock_pool import get_base_stock_pool
                pool_filter = set(get_base_stock_pool(engine.db_path))
                logger.info(f"基础股票池（剔除ST/次新/低价）已启用: {len(pool_filter)} 只")
            except Exception as pool_err:
                logger.warning(f"基础股票池加载失败（本期不启用）: {pool_err}")


        # 5. 遍历策略，有结果则推送至对应机器人
        for strategy in strategies:
            strategy_name = type(strategy).__name__
            logger.info(f"执行策略：{strategy_name}")

            # ✅ 修复：单个策略独立 try...except，防止一个策略崩溃导致后面全停
            try:
                selected: list[str] = strategy.run()
                logger.info(f"{strategy_name} 选出 {len(selected)} 只股票")
                if pool_filter is not None:
                    selected = [c for c in selected if c in pool_filter]
                    logger.info(f"{strategy_name} 池过滤后剩 {len(selected)} 只")

                if selected:
                    notifier.send(
                        symbols=selected,
                        strategy_name=strategy_name,
                        webhook_key=strategy.webhook_key,
                    )
                else:
                    logger.info(f"{strategy_name} 无选股结果，跳过推送")
                    
            except Exception as strategy_err:
                # 捕获单个策略的异常，记录详细错误堆栈，然后继续执行下一个策略
                logger.error(f"❌ 策略 {strategy_name} 运行异常终止：{strategy_err}", exc_info=True)
                continue

    except Exception:
        try:
            _logger = get_logger(__name__)
            _logger.exception("主流程发生未捕获异常，程序终止")
        except Exception:
            import traceback
            traceback.print_exc()
        sys.exit(1)

    # ---- PushPlus 日报/周报（异常不影响主流程）----
    try:
        import pushplus
        _d = date.today().isoformat()
        _r = pushplus.send_daily(pick_date=_d, pool_count=count)
        logger.info(f"PushPlus 日报推送返回: {_r.get('code')} {_r.get('msg', '')[:50]}")
        if date.today().weekday() == 4:
            _rw = pushplus.send_weekly(week_end=_d)
            logger.info(f"PushPlus 周报推送返回: {_rw.get('code')} {_rw.get('msg', '')[:50]}")
    except Exception as _pp:
        logger.warning(f"PushPlus 推送失败（已忽略）: {_pp}")

    # ---- AI 深度研报（异常不影响主流程）----
    try:
        import run_analysis
        run_analysis.daily_run(pick_date=_d)
        logger.info("AI 深度研报已生成入库")
    except Exception as _ai:
        logger.warning(f"AI 研报生成失败（已忽略）: {_ai}")

    # ---- 当日结果 JSON 落盘（异常不影响主流程）----
    try:
        import result_dumper
        result_dumper.dump_daily(settings.db_path, _d)
        logger.info("当日结果已落盘 data/results")
    except Exception as _dump:
        logger.warning(f"结果落盘失败（已忽略）: {_dump}")

    logger.info("Sequoia-X V2 运行完成")


if __name__ == "__main__":
    main()