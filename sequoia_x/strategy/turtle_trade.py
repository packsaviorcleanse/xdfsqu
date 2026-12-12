# 📡 free trading signals — daily picks: https://194-242-56-10.sslip.io/m/gh
"""海龟交易策略：20日新高突破 + 成交额过亿 + 动量阳线过滤。"""
import pandas as pd
import sqlite3
from sequoia_x.core.logger import get_logger
from sequoia_x.strategy.base import BaseStrategy

logger = get_logger(__name__)

class TurtleTradeStrategy(BaseStrategy):
    webhook_key: str = "turtle"
    _MIN_BARS: int = 21

    def run(self) -> list[str]:
        try:
            with sqlite3.connect(self.engine.db_path) as conn:
                dates_df = pd.read_sql("SELECT DISTINCT date FROM stock_daily ORDER BY date DESC LIMIT 35", conn)
                if dates_df.empty: return []
                min_date = dates_df['date'].min()
                df_sorted = pd.read_sql(
                    f"SELECT symbol, date, open, high, low, close, turnover FROM stock_daily WHERE date >= '{min_date}' ORDER BY symbol, date", 
                    conn
                )
        except Exception as exc:
            logger.error(f"读取数据库失败: {exc}")
            return []

        if df_sorted.empty: return []

        df_sorted["high_20"] = df_sorted.groupby("symbol")["high"].transform(lambda x: x.shift(1).rolling(20).max())
        df_sorted["prev_close"] = df_sorted.groupby("symbol")["close"].shift(1)
        
        latest = df_sorted.drop_duplicates(subset=['symbol'], keep='last').copy()
        latest = latest.dropna(subset=['high_20', 'prev_close'])

        cond_breakout = latest['close'] > latest['high_20']
        cond_liquid = latest['turnover'] > 100_000_000
        cond_yang = latest['close'] > latest['open']
        cond_up = latest['close'] > latest['prev_close']

        candidates_df = latest[cond_breakout & cond_liquid & cond_yang & cond_up]
        candidates = candidates_df['symbol'].tolist()

        # ✅ 修改点：直接按“成交额（turnover）”从大到小排，砍掉了几十秒的网络请求！
        if candidates:
            latest_sorted = latest.set_index('symbol')
            candidates.sort(key=lambda s: latest_sorted.loc[s, 'turnover'], reverse=True)

        logger.info(f"TurtleTradeStrategy 选出 {len(candidates)} 只股票")
        return candidates