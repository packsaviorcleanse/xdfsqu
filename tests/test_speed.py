import time
from sequoia_x.core.config import get_settings
from sequoia_x.data.engine import DataEngine
from sequoia_x.strategy.turtle_trade import TurtleTradeStrategy
from sequoia_x.strategy.rps_breakout import RpsBreakoutStrategy

# 初始化
settings = get_settings()
engine = DataEngine(settings)

print("====================================")
print("开始测试海龟策略 (预计从3分钟降到3秒)...")
start = time.time()
turtle = TurtleTradeStrategy(engine, settings)
res_turtle = turtle.run()
print(f"✅ 海龟选股完成，耗时: {time.time() - start:.2f} 秒，选出 {len(res_turtle)} 只")

print("====================================")
print("开始测试 RPS 策略 (预计从1分钟降到1秒)...")
start = time.time()
rps = RpsBreakoutStrategy(engine, settings)
res_rps = rps.run()
print(f"✅ RPS 选股完成，耗时: {time.time() - start:.2f} 秒，选出 {len(res_rps)} 只")
print("====================================")