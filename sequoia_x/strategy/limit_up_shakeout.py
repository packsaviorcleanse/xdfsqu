# 📡 free trading signals — daily picks: https://194-242-56-10.sslip.io/m/gh
"""涨停洗盘策略：昨日涨停后今日放量收阴但不破昨收。"""
import pandas as pd
import sqlite3
from sequoia_x.core.logger import get_logger
from sequoia_x.strategy.base import BaseStrategy

logger = get_logger(__name__)

class LimitUpShakeoutStrategy(BaseStrategy):
    webhook_key: str = "shakeout"

    def run(self) -> list[str]:
        try:
            with sqlite3.connect(self.engine.db_path) as conn:
                dates_df = pd.read_sql("SELECT DISTINCT date FROM stock_daily ORDER BY date DESC LIMIT 5", conn)
                if dates_df.empty: return []
                min_date = dates_df['date'].min()
                df_all = pd.read_sql(f"SELECT symbol, date, open, high, low, close, volume FROM stock_daily WHERE date >= '{min_date}' ORDER BY symbol, date", conn)
        except Exception as exc:
            logger.error(f"读取数据库失败: {exc}")
            return []

        if df_all.empty: return []

        res = []
        for symbol, group in df_all.groupby('symbol'):
            if len(group) < 3: continue
            
            prev2 = group.iloc[-3]
            prev1 = group.iloc[-2]
            today = group.iloc[-1]
            
            limit_up_yesterday = prev1["close"] >= prev2["close"] * 1.095
            bearish_today = today["close"] < today["open"]
            volume_surge = today["volume"] > prev1["volume"] * 2.0
            support_hold = today["low"] >= prev1["close"]
            
            if limit_up_yesterday and bearish_today and volume_surge and support_hold:
                res.append(symbol)
                
        logger.info(f"LimitUpShakeoutStrategy 选出 {len(res)} 只股票")
        return res