"""券商接口。回测和纸面交易使用 SimBroker；实盘只需实现同一接口（如 QMT / easytrader 适配器）。"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, asdict
from typing import Optional

import pandas as pd


@dataclass
class Position:
    symbol: str
    amount: int = 0
    closeable: int = 0          # 可卖数量（T+1：当日买入的不可卖）
    avg_cost: float = 0.0       # 含买入手续费的成本价
    last_price: float = 0.0

    @property
    def value(self) -> float:
        return self.amount * self.last_price


@dataclass
class Trade:
    date: str
    phase: str
    symbol: str
    side: str                   # buy | sell
    shares: int
    price: float
    commission: float
    tax: float
    pnl: Optional[float]        # 仅卖出：相对成本的已实现盈亏（已扣费）
    reason: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


class BrokerBase(ABC):
    cash: float
    positions: dict[str, Position]

    @abstractmethod
    def new_day(self) -> None: ...

    @abstractmethod
    def buy(self, symbol: str, shares: int, price: float, date: pd.Timestamp, phase: str = "", reason: str = "") -> int:
        """返回实际成交股数（0 表示未成交）。"""

    @abstractmethod
    def sell(self, symbol: str, shares: int, price: float, date: pd.Timestamp, phase: str = "", reason: str = "") -> int: ...

    @abstractmethod
    def mark(self, prices: dict[str, float]) -> None: ...

    @property
    def total_value(self) -> float:
        return self.cash + sum(p.value for p in self.positions.values())
