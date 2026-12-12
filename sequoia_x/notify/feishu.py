"""飞书通知模块：将选股结果通过 Webhook 推送至飞书群（支持签名校验），并自动写入数据库供网站展示。"""

import json
import hmac
import hashlib
import base64
import time
from datetime import date
from typing import List, Dict
import sqlite3

import requests

from sequoia_x.core.config import Settings
from sequoia_x.core.logger import get_logger

logger = get_logger(__name__)


class FeishuNotifier:
    """飞书 Webhook 推送器（支持签名校验）。"""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.db_path = getattr(settings, 'db_path', 'data/sequoia_v2.db')
        self.secret = getattr(settings, 'feishu_secret', '') or getattr(settings, 'FEISHU_SECRET', '')

    @staticmethod
    def _to_xueqiu_code(code: str) -> str:
        if code.startswith("6"):
            return f"SH{code}"
        elif code.startswith(("4", "8")):
            return f"BJ{code}"
        return f"SZ{code}"

    def _get_stock_names(self, symbols: List[str]) -> Dict[str, str]:
        """优化：从本地 SQLite 的 stock_names 表读取名称，大幅提升速度并避免网络超时"""
        mapping = {}
        if not symbols:
            return mapping
        
        try:
            conn = sqlite3.connect(f'file:{self.db_path}?mode=ro', uri=True, timeout=10)
            for code in symbols:
                prefix = "sh." if code.startswith(("6", "9")) else ("bj." if code.startswith(("4", "8")) else "sz.")
                r = conn.execute("SELECT name FROM stock_names WHERE symbol=?", (prefix + code,)).fetchone()
                if r:
                    mapping[code] = r[0]
            conn.close()
        except Exception as e:
            logger.warning(f"从本地库读取股票名称失败，回退到代码: {e}")
            
        # 没查到的，回退显示代码本身
        for code in symbols:
            if code not in mapping:
                mapping[code] = code
        return mapping

    def _build_card(self, symbols: List[str], strategy_name: str) -> dict:
        """构建飞书交互式卡片（美化版：竖排序号 + 分组展示）"""
        today = date.today().strftime("%Y-%m-%d")
        names = self._get_stock_names(symbols)

        stock_lines = []
        for idx, code in enumerate(symbols, 1):
            name = names.get(code, code)
            xq_code = self._to_xueqiu_code(code)
            stock_lines.append(f"{idx}. [{name}](https://xueqiu.com/S/{xq_code}) `{code}`")
        
        symbol_text = "\n".join(stock_lines) if stock_lines else "（今日暂无选股结果）"

        return {
            "msg_type": "interactive",
            "card": {
                "config": {
                    "wide_screen_mode": True
                },
                "header": {
                    "title": {"tag": "plain_text", "content": f"🏆 Sequoia-X 量化日报 {today}"},
                    "template": "blue",
                },
                "elements": [
                    {"tag": "div", "text": {"tag": "lark_md", "content": f"📈 今日 **{strategy_name}** 共选出 **{len(symbols)}** 只标的"}},
                    {"tag": "hr"},
                    {"tag": "div", "text": {"tag": "lark_md", "content": f"**选股列表：**\n{symbol_text}"}},
                    {"tag": "hr"},
                    # ✅ 修复了飞书死链
                    {"tag": "div", "text": {"tag": "lark_md", "content": "💡 **[查看完整量化榜单](https://github.com/itboy365/ashare-quant-workbench)** ｜ 数据仅供复盘参考"}},
                ],
            },
        }

    def _gen_sign(self, timestamp: str) -> str:
        """生成飞书签名"""
        if not self.secret:
            return ""
        string_to_sign = f"{timestamp}\n{self.secret}"
        h = hmac.new(self.secret.encode('utf-8'), string_to_sign.encode('utf-8'), hashlib.sha256)
        return base64.b64encode(h.digest()).decode('utf-8')

    def send(
        self,
        symbols: List[str],
        strategy_name: str,
        webhook_key: str = "default",
    ) -> None:
        """发送选股结果卡片消息（自动添加签名），并写入数据库"""
        url = self.settings.get_webhook_url(webhook_key)
        payload = self._build_card(symbols, strategy_name)

        # 如果配置了 secret，则添加签名参数
        if self.secret:
            timestamp = str(int(time.time()))
            sign = self._gen_sign(timestamp)
            payload["timestamp"] = timestamp
            payload["sign"] = sign

        try:
            resp = requests.post(
                url,
                data=json.dumps(payload),
                headers={"Content-Type": "application/json"},
                timeout=10,
            )
            resp_json = resp.json()
            if resp.status_code != 200 or resp_json.get("code") != 0:
                logger.error(f"飞书推送失败 [{webhook_key}] HTTP={resp.status_code} 响应={resp.text}")
            else:
                logger.info(f"飞书推送成功 [{webhook_key}]，共 {len(symbols)} 只股票")
                self._save_to_database(symbols, strategy_name)

        except requests.RequestException as exc:
            logger.error(f"飞书推送请求异常 [{webhook_key}]：{exc}")

    def _save_to_database(self, symbols: List[str], strategy_name: str) -> None:
        """将选股结果写入 SQLite 数据库，供网站展示（修复了价格为 0 的问题）"""
        try:
            # ✅ 增加 timeout=15 防止和网站查询并发时 database is locked
            conn = sqlite3.connect(self.db_path, timeout=15)
            cursor = conn.cursor()
            
            # 确保表存在
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS daily_picks (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    pick_date TEXT,
                    strategy TEXT,
                    stock_code TEXT,
                    stock_name TEXT,
                    price REAL,
                    rank INTEGER
                )
            ''')
            
            names = self._get_stock_names(symbols) if symbols else {}
            today = date.today().strftime("%Y-%m-%d")
            
            # 先删除今天该策略的旧数据（避免重复）
            cursor.execute("DELETE FROM daily_picks WHERE pick_date = ? AND strategy = ?", (today, strategy_name))
            
            for idx, code in enumerate(symbols, 1):
                name = names.get(code, code)
                
                # ✅ 修复了价格为 0 的问题：从 stock_daily 表里抓取当天的真实收盘价
                prefix = "sh." if code.startswith(("6", "9")) else ("bj." if code.startswith(("4", "8")) else "sz.")
                price_row = cursor.execute(
                    "SELECT close FROM stock_daily WHERE symbol=? AND date=?", 
                    (code, today)
                ).fetchone()
                real_price = price_row[0] if price_row else 0.0  # 如果查不到，回退到 0.0
                
                cursor.execute('''
                    INSERT INTO daily_picks (pick_date, strategy, stock_code, stock_name, price, rank)
                    VALUES (?, ?, ?, ?, ?, ?)
                ''', (today, strategy_name, code, name, real_price, idx))
            
            conn.commit()
            conn.close()
            logger.info(f"选股结果已写入数据库，共 {len(symbols)} 条（含真实价格）")
            
        except Exception as db_err:
            # 数据库写入失败不影响飞书推送，只记录日志
            logger.warning(f"数据库写入失败（不影响飞书推送）：{db_err}")