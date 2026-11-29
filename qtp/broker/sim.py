"""模拟券商：A股规则（100股一手、T+1、佣金最低5元、卖出印花税）。"""
from __future__ import annotations

import math
from typing import Optional

import pandas as pd

from .base import BrokerBase, Position, Trade


class SimBroker(BrokerBase):
    def __init__(
        self,
        cash: float,
        commission: float = 0.0003,
        min_commission: float = 5.0,
        stamp_tax: float = 0.001,
    ):
        self.cash = float(cash)
        self.commission = commission
        self.min_commission = min_commission
        self.stamp_tax = stamp_tax
        self.positions: dict[str, Position] = {}
        self.trades: list[Trade] = []

    # ---- 日切 / 估值 -----------------------------------------------------
    def new_day(self) -> None:
        for p in self.positions.values():
            p.closeable = p.amount

    def mark(self, prices: dict[str, float]) -> None:
        for sym, p in self.positions.items():
            if sym in prices and prices[sym] is not None:
                p.last_price = float(prices[sym])

    # ---- 费用 ------------------------------------------------------------
    def _fee(self, value: float) -> float:
        return max(value * self.commission, self.min_commission)

    # ---- 交易 ------------------------------------------------------------
    def buy(self, symbol, shares, price, date, phase="", reason="") -> int:
        shares = int(shares) // 100 * 100
        if shares < 100 or price <= 0:
            return 0
        # 现金不足时按可负担的整手缩量
        while shares >= 100 and shares * price + self._fee(shares * price) > self.cash:
            shares -= 100
        if shares < 100:
            return 0
        value = shares * price
        fee = self._fee(value)
        self.cash -= value + fee
        pos = self.positions.setdefault(symbol, Position(symbol))
        total_cost = pos.avg_cost * pos.amount + value + fee
        pos.amount += shares
        pos.avg_cost = total_cost / pos.amount
        pos.last_price = price
        self.trades.append(Trade(str(pd.Timestamp(date).date()), phase, symbol, "buy", shares, price, fee, 0.0, None, reason))
        return shares

    def sell(self, symbol, shares, price, date, phase="", reason="") -> int:
        pos = self.positions.get(symbol)
        if pos is None or price <= 0:
            return 0
        shares = min(int(shares), pos.closeable)
        if shares <= 0:
            return 0
        # 非清仓时按整手卖出；清仓可以带零股
        if shares < pos.amount:
            shares = shares // 100 * 100
            if shares < 100:
                return 0
        value = shares * price
        fee = self._fee(value)
        tax = value * self.stamp_tax
        self.cash += value - fee - tax
        pnl = value - fee - tax - pos.avg_cost * shares
        pos.amount -= shares
        pos.closeable -= shares
        pos.last_price = price
        if pos.amount == 0:
            del self.positions[symbol]
        self.trades.append(Trade(str(pd.Timestamp(date).date()), phase, symbol, "sell", shares, price, fee, tax, pnl, reason))
        return shares

    # ---- 持久化（纸面交易用） ---------------------------------------------
    def to_state(self) -> dict:
        return {
            "cash": self.cash,
            "positions": {s: vars(p).copy() for s, p in self.positions.items()},
            "trades": [t.to_dict() for t in self.trades],
        }

    def load_state(self, state: dict) -> None:
        self.cash = float(state["cash"])
        self.positions = {s: Position(**d) for s, d in state["positions"].items()}
        self.trades = [Trade(**t) for t in state.get("trades", [])]
