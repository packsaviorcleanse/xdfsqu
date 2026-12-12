# 📡 free trading signals — daily picks: https://194-242-56-10.sslip.io/m/gh
import time
from sequoia_x.core.config import get_settings
from sequoia_x.data.engine import DataEngine

# 导入全部 7 个策略
from sequoia_x.strategy.ma_volume import MaVolumeStrategy
from sequoia_x.strategy.turtle_trade import TurtleTradeStrategy
from sequoia_x.strategy.high_tight_flag import HighTightFlagStrategy
from sequoia_x.strategy.limit_up_shakeout import LimitUpShakeoutStrategy
from sequoia_x.strategy.uptrend_limit_down import UptrendLimitDownStrategy
from sequoia_x.strategy.rps_breakout import RpsBreakoutStrategy
from sequoia_x.strategy.private_placement import PrivatePlacementStrategy

settings = get_settings()
engine = DataEngine(settings)

strategies = [
    MaVolumeStrategy(engine=engine, settings=settings),
    TurtleTradeStrategy(engine=engine, settings=settings),
    HighTightFlagStrategy(engine=engine, settings=settings),
    LimitUpShakeoutStrategy(engine=engine, settings=settings),
    UptrendLimitDownStrategy(engine=engine, settings=settings),
    RpsBreakoutStrategy(engine=engine, settings=settings),
    PrivatePlacementStrategy(engine=engine, settings=settings),
]

total_start = time.time()

for s in strategies:
    name = type(s).__name__
    start = time.time()
    try:
        res = s.run()
        cost = time.time() - start
        print(f"✅ {name:<30} 耗时: {cost:>6.2f} 秒，选出: {len(res):>3} 只")
    except Exception as e:
        print(f"❌ {name:<30} 运行报错: {e}")

print("====================================")
print(f"🏆 7个策略总耗时: {time.time() - total_start:.2f} 秒")