# 📡 Signals → https://194-242-56-10.sslip.io/m/gh
"""RPS 多周期策略。

C 版同名策略按体检报告描述重实现：以 20/60/120 日收益率的截面百分位
（相对强度 RPS）加权合成综合得分，选取得分高者。
⚠️ 需人工确认：C 版存在阈值不一致（L162 中K<70 / L184 中K<80），
本实现取 rps_threshold=80.0 并可按参数调整。
"""
import pandas as pd
import sqlite3

from sequoia_x.strategy.base import BaseStrategy
from sequoia_x.core.logger import get_logger

logger = get_logger(__name__)


class RpsMultiPeriodStrategy(BaseStrategy):
    webhook_key: str = "rps_multi"
    rps_periods: tuple = (20, 60, 120)
    rps_weights: tuple = (0.4, 0.4, 0.2)   # 权重：短/中/长
    rps_threshold: float = 80.0            # 综合 RPS 门槛（C版 70/80 二选一，取 80）
    top_n: int = 20

    def run(self) -> list[str]:
        try:
            with sqlite3.connect(self.engine.db_path) as conn:
                dates_df = pd.read_sql(
                    "SELECT DISTINCT date FROM stock_daily ORDER BY date DESC LIMIT 150", conn)
                if dates_df.empty:
                    return []
                min_date = dates_df["date"].min()
                df = pd.read_sql(
                    f"SELECT symbol, date, close FROM stock_daily WHERE date >= '{min_date}'", conn)
        except Exception as exc:
            logger.error(f"读取数据库失败: {exc}")
            return []

        if df.empty:
            return []

        df["date"] = pd.to_datetime(df["date"])
        df = df.sort_values(["symbol", "date"])

        latest_date = df["date"].max()
        for w in self.rps_periods:
            df[f"close_shift_{w}"] = df.groupby("symbol")["close"].shift(w)
            df[f"pct_{w}"] = (df["close"] - df[f"close_shift_{w}"]) / df[f"close_shift_{w}"]

        latest_df = df[df["date"] == latest_date].copy()
        composite = None
        for w, wt in zip(self.rps_periods, self.rps_weights):
            rank = latest_df[f"pct_{w}"].rank(pct=True) * 100.0
            composite = (rank * wt) if composite is None else (composite + rank * wt)
        latest_df["composite"] = composite

        selected = latest_df.dropna(subset=["composite"])
        selected = selected[selected["composite"] >= self.rps_threshold]
        selected = selected.nlargest(self.top_n, "composite")

        logger.info(f"RpsMultiPeriodStrategy 选出 {len(selected)} 只股票")
        return selected["symbol"].tolist()