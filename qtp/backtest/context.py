"""交易上下文：把"数据访问 + 下单 + A股撮合规则"打包给策略使用。

三个阶段（日线近似原策略的分钟级定时任务）：
  open         ≈ 09:30~09:35  成交价=当日开盘价；history() 不含当日
  close        ≈ 14:55~14:57  成交价=当日收盘价；history() 含当日完整日线
  after_close  ≈ 16:00        不可下单，仅用于盘后选股
"""
from __future__ import annotations

from typing import Optional

import pandas as pd

from ..broker import BrokerBase, Position
from ..data import MarketData
from ..utils import get_logger

log = get_logger("qtp.ctx")
EPS = 1e-6


class Context:
    def __init__(self, data: MarketData, broker: BrokerBase, slippage: float = 0.001):
        self.data = data
        self.broker = broker
        self.slippage = slippage
        self.date: pd.Timestamp = pd.NaT
        self.phase: str = "open"

    # ---- 账户 ------------------------------------------------------------
    @property
    def cash(self) -> float:
        return self.broker.cash

    @property
    def positions(self) -> dict[str, Position]:
        return self.broker.positions

    # ---- 行情 ------------------------------------------------------------
    def history(self, symbol: str, n: int) -> pd.DataFrame:
        return self.data.history(symbol, self.date, n, include_today=self.phase != "open")

    def prev_close(self, symbol: str) -> Optional[float]:
        h = self.data.history(symbol, self.date, 1, include_today=False)
        return float(h["close"].iloc[-1]) if len(h) else None

    def open_price(self, symbol: str) -> Optional[float]:
        b = self.data.bar(symbol, self.date)
        return None if b is None else float(b["open"])

    def price(self, symbol: str) -> Optional[float]:
        """当前阶段的参考价：open 阶段=开盘价，其余=收盘价。停牌返回 None。"""
        b = self.data.bar(symbol, self.date)
        if b is None:
            return None
        return float(b["open"] if self.phase == "open" else b["close"])

    def is_tradable(self, symbol: str) -> bool:
        return self.data.has_bar(symbol, self.date)

    def index_return(self, code: str, back: int = 0) -> float:
        return self.data.index_return(code, self.date, back)

    # ---- 下单 ------------------------------------------------------------
    def _quote(self, symbol: str, side: str) -> Optional[float]:
        """含滑点的成交价；停牌/涨停买不进/跌停卖不出 返回 None。"""
        b = self.data.bar(symbol, self.date)
        if b is None:
            log.debug("%s %s 停牌", self.date.date(), symbol)
            return None
        px = float(b["open"] if self.phase == "open" else b["close"])
        if side == "buy" and px >= b["high_limit"] - EPS:
            log.debug("%s %s 涨停，买不进", self.date.date(), symbol)
            return None
        if side == "sell" and px <= b["low_limit"] + EPS:
            log.debug("%s %s 跌停，卖不出", self.date.date(), symbol)
            return None
        return round(px * (1 + self.slippage) if side == "buy" else px * (1 - self.slippage), 4)

    def buy_value(self, symbol: str, value: float, reason: str = "") -> int:
        """按金额买入（向下取整手）。返回成交股数。"""
        if self.phase == "after_close":
            raise RuntimeError("after_close 阶段不能下单")
        px = self._quote(symbol, "buy")
        if px is None:
            return 0
        shares = int(value / px) // 100 * 100
        if shares < 100:
            return 0
        return self.broker.buy(symbol, shares, px, self.date, self.phase, reason)

    def sell(self, symbol: str, shares: Optional[int] = None, reason: str = "") -> int:
        """卖出 shares 股；None=全部可卖。返回成交股数。"""
        if self.phase == "after_close":
            raise RuntimeError("after_close 阶段不能下单")
        pos = self.positions.get(symbol)
        if pos is None or pos.closeable <= 0:
            return 0
        px = self._quote(symbol, "sell")
        if px is None:
            return 0
        return self.broker.sell(symbol, pos.closeable if shares is None else shares, px, self.date, self.phase, reason)

    def liquidate(self, reason: str = "") -> None:
        for sym in list(self.positions):
            self.sell(sym, None, reason)
