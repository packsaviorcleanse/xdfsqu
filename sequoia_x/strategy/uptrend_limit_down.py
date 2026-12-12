"""上升趋势跌停策略：趋势中放量跌停，捕捉错杀机会。"""
import pandas as pd
import sqlite3
from sequoia_x.core.logger import get_logger
from sequoia_x.strategy.base import BaseStrategy

logger = get_logger(__name__)

class UptrendLimitDownStrategy(BaseStrategy):
    webhook_key: str = "limit_down"

    def run(self) -> list[str]:
        try:
            with sqlite3.connect(self.engine.db_path) as conn:
                dates_df = pd.read_sql("SELECT DISTINCT date FROM stock_daily ORDER BY date DESC LIMIT 70", conn)
                if dates_df.empty: return []
                min_date = dates_df['date'].min()
                df_all = pd.read_sql(f"SELECT symbol, date, close, volume FROM stock_daily WHERE date >= '{min_date}' ORDER BY symbol, date", conn)
        except Exception as exc:
            logger.error(f"读取数据库失败: {exc}")
            return []

        if df_all.empty: return []

        df_all["ma20"] = df_all.groupby("symbol")["close"].transform(lambda x: x.rolling(20).mean())
        df_all["ma60"] = df_all.groupby("symbol")["close"].transform(lambda x: x.rolling(60).mean())
        df_all["vol_ma20"] = df_all.groupby("symbol")["volume"].transform(lambda x: x.rolling(20).mean())
        df_all["prev_close"] = df_all.groupby("symbol")["close"].shift(1)
        
        # 计算昨日的 MA20 和 MA60
        df_all["prev_ma20"] = df_all.groupby("symbol")["ma20"].shift(1)
        df_all["prev_ma60"] = df_all.groupby("symbol")["ma60"].shift(1)

        latest = df_all.drop_duplicates(subset=['symbol'], keep='last').copy()
        latest = latest.dropna(subset=['prev_ma20', 'prev_ma60', 'vol_ma20', 'prev_close'])

        uptrend = latest["prev_ma20"] > latest["prev_ma60"]
        limit_down = latest["close"] <= latest["prev_close"] * 0.905
        volume_surge = latest["volume"] > latest["vol_ma20"] * 2.0

        selected = latest[uptrend & limit_down & volume_surge]['symbol'].tolist()
        logger.info(f"UptrendLimitDownStrategy 选出 {len(selected)} 只股票")
        return selected