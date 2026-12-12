# 📡 Signals → https://194-242-56-10.sslip.io/m/gh
"""高旗形整理策略：强动量后极度收敛缩量。"""
import pandas as pd
import sqlite3
from sequoia_x.core.logger import get_logger
from sequoia_x.strategy.base import BaseStrategy

logger = get_logger(__name__)

class HighTightFlagStrategy(BaseStrategy):
    webhook_key: str = "flag"
    _MIN_BARS: int = 40

    def run(self) -> list[str]:
        try:
            with sqlite3.connect(self.engine.db_path) as conn:
                dates_df = pd.read_sql("SELECT DISTINCT date FROM stock_daily ORDER BY date DESC LIMIT 50", conn)
                if dates_df.empty: return []
                min_date = dates_df['date'].min()
                df_all = pd.read_sql(f"SELECT symbol, date, high, low, volume FROM stock_daily WHERE date >= '{min_date}' ORDER BY symbol, date", conn)
        except Exception as exc:
            logger.error(f"读取数据库失败: {exc}")
            return []

        if df_all.empty: return []

        # 按照股票分组，计算 40日、10日、20日均量
        res = []
        for symbol, group in df_all.groupby('symbol'):
            if len(group) < self._MIN_BARS: continue
            
            tail40 = group.tail(40)
            tail10 = group.tail(10)
            
            high40 = tail40["high"].max()
            low40 = tail40["low"].min()
            high10 = tail10["high"].max()
            low10 = tail10["low"].min()
            
            if low40 == 0 or low10 == 0: continue
            
            momentum = high40 / low40 > 1.6
            consolidation = high10 / low10 < 1.15
            high_level = low10 >= high40 * 0.8
            vol_ma20 = group["volume"].iloc[-21:-1].mean()
            shrink = group["volume"].iloc[-1] < vol_ma20 * 0.6
            
            if momentum and consolidation and high_level and shrink:
                res.append(symbol)
                
        logger.info(f"HighTightFlagStrategy 选出 {len(res)} 只股票")
        return res