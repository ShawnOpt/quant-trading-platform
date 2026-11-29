"""日线事件驱动引擎：一个交易日 = open -> close -> after_close 三个阶段。"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

import pandas as pd

from ..broker import SimBroker
from ..config import BacktestConfig
from ..data import MarketData
from ..strategy import Strategy
from .context import Context
from .metrics import compute_metrics


@dataclass
class BacktestResult:
    equity: pd.DataFrame          # index=date; cols: equity, cash, n_positions
    trades: pd.DataFrame
    metrics: dict
    benchmark: Optional[pd.Series] = None


class Engine:
    def __init__(self, data: MarketData, strategy: Strategy, broker: SimBroker, cfg: BacktestConfig):
        self.data = data
        self.strategy = strategy
        self.broker = broker
        self.cfg = cfg
        self.ctx = Context(data, broker, cfg.slippage)
        self.equity_log: list[dict] = []

    def step(self, date: pd.Timestamp) -> None:
        ctx, broker = self.ctx, self.broker
        ctx.date = date
        broker.new_day()                                   # T+1：昨日及更早的持仓今日可卖

        ctx.phase = "open"
        self.strategy.on_open(ctx)
        ctx.phase = "close"
        self.strategy.on_close(ctx)

        broker.mark({s: self.data.last_close(s, date) for s in list(broker.positions)})
        ctx.phase = "after_close"
        self.strategy.after_close(ctx)

        self.equity_log.append(
            {"date": date, "equity": broker.total_value, "cash": broker.cash, "n_positions": len(broker.positions)}
        )

    def trading_days(self, start=None, end=None) -> pd.DatetimeIndex:
        cal = self.data.calendar
        if start:
            cal = cal[cal >= pd.Timestamp(start)]
        if end:
            cal = cal[cal <= pd.Timestamp(end)]
        return cal

    def run(self, start=None, end=None) -> BacktestResult:
        for d in self.trading_days(start or self.cfg.start, end or self.cfg.end):
            self.step(d)
        return self.result()

    def result(self) -> BacktestResult:
        eq = pd.DataFrame(self.equity_log).set_index("date") if self.equity_log else pd.DataFrame(columns=["equity", "cash", "n_positions"])
        trades = pd.DataFrame([t.to_dict() for t in self.broker.trades])
        if trades.empty:
            trades = pd.DataFrame(columns=["date", "phase", "symbol", "side", "shares", "price", "commission", "tax", "pnl", "reason"])
        bench = None
        b = self.data.index_bars.get(self.cfg.benchmark)
        if b is not None and len(eq):
            bench = b["close"].reindex(eq.index).ffill()
        m = compute_metrics(eq["equity"], trades, bench) if len(eq) else {}
        return BacktestResult(eq, trades, m, bench)
