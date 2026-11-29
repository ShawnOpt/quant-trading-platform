from __future__ import annotations

from ..broker import SimBroker
from ..config import Config
from ..data import MarketData, load_data
from ..strategy import build_strategy
from .engine import BacktestResult, Engine


def make_broker(cfg: Config) -> SimBroker:
    b = cfg.backtest
    return SimBroker(b.initial_cash, b.commission, b.min_commission, b.stamp_tax)


def run_backtest(cfg: Config, data: MarketData | None = None) -> tuple[BacktestResult, Engine]:
    data = data or load_data(cfg.data)
    engine = Engine(data, build_strategy(cfg), make_broker(cfg), cfg.backtest)
    return engine.run(), engine
