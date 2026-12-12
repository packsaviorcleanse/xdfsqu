# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""均线+成交量选股策略：5日均线上穿20日均线且成交量放大。"""
import pandas as pd
import sqlite3
from sequoia_x.core.logger import get_logger
from sequoia_x.strategy.base import BaseStrategy

logger = get_logger(__name__)

class MaVolumeStrategy(BaseStrategy):
    webhook_key: str = "ma_volume"

    def run(self) -> list[str]:
        try:
            with sqlite3.connect(self.engine.db_path) as conn:
                dates_df = pd.read_sql("SELECT DISTINCT date FROM stock_daily ORDER BY date DESC LIMIT 30", conn)
                if dates_df.empty: return []
                min_date = dates_df['date'].min()
                df_all = pd.read_sql(f"SELECT symbol, date, close, volume FROM stock_daily WHERE date >= '{min_date}' ORDER BY symbol, date", conn)
        except Exception as exc:
            logger.error(f"读取数据库失败: {exc}")
            return []

        if df_all.empty: return []

        # 向量化计算指标
        df_all["ma5"] = df_all.groupby("symbol")["close"].transform(lambda x: x.rolling(5).mean())
        df_all["ma20"] = df_all.groupby("symbol")["close"].transform(lambda x: x.rolling(20).mean())
        df_all["vol_ma20"] = df_all.groupby("symbol")["volume"].transform(lambda x: x.rolling(20).mean())
        
        # 计算前一日的数据，用于判断金叉
        df_all["prev_ma5"] = df_all.groupby("symbol")["ma5"].shift(1)
        df_all["prev_ma20"] = df_all.groupby("symbol")["ma20"].shift(1)

        # 提取最新一天数据
        latest = df_all.drop_duplicates(subset=['symbol'], keep='last').copy()
        latest = latest.dropna(subset=['ma5', 'ma20', 'vol_ma20', 'prev_ma5', 'prev_ma20'])

        golden_cross = (latest["prev_ma5"] < latest["prev_ma20"]) & (latest["ma5"] > latest["ma20"])
        volume_surge = latest["volume"] > latest["vol_ma20"] * 1.5

        selected = latest[golden_cross & volume_surge]['symbol'].tolist()
        logger.info(f"MaVolumeStrategy 选出 {len(selected)} 只股票")
        return selected