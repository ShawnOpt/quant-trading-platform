"""引擎与 A 股规则：用手工构造的行情验证 T+1、涨跌停、停牌、无未来函数。"""
import numpy as np
import pandas as pd
import pytest

from qtp.backtest import Context, Engine
from qtp.broker import SimBroker
from qtp.config import BacktestConfig
from qtp.data import MarketData
from qtp.strategy import Strategy

DATES = pd.bdate_range("2024-01-01", periods=10)


def _bars(closes, opens=None, highs=None, lows=None):
    closes = list(closes)
    opens = list(opens) if opens is not None else closes
    df = pd.DataFrame(
        {
            "open": opens,
            "high": highs or [max(o, c) for o, c in zip(opens, closes)],
            "low": lows or [min(o, c) for o, c in zip(opens, closes)],
            "close": closes,
            "volume": 1e6,
        },
        index=DATES[: len(closes)],
    )
    return df


def _market(stock_df, symbol="600000.XSHG"):
    idx = pd.DataFrame({"open": 1000.0, "high": 1000.0, "low": 1000.0, "close": 1000.0, "volume": 1.0}, index=DATES)
    info = pd.DataFrame({"name": ["x"], "industry": ["银行"], "is_st": [False], "circulating_shares": [1e9], "pe": [10.0], "pb": [1.0]}, index=[symbol])
    return MarketData({symbol: stock_df}, {"000985.XSHG": idx, "000300.XSHG": idx}, info)


class Scripted(Strategy):
    """按 {日期序号: [(phase, action, args)]} 的剧本下单，并记录结果。"""

    def __init__(self, script):
        self.script, self.log, self.i = script, [], -1

    def _run(self, ctx, phase):
        for action, sym, arg in self.script.get(self.i, {}).get(phase, []):
            self.log.append((self.i, phase, action, getattr(ctx, action)(sym, arg)))

    def on_open(self, ctx):
        self.i += 1
        self._run(ctx, "open")

    def on_close(self, ctx):
        self._run(ctx, "close")


def _run(market, script, cash=100_000):
    s = Scripted(script)
    eng = Engine(market, s, SimBroker(cash, min_commission=0), BacktestConfig(slippage=0.0))
    eng.run()
    return s, eng


def test_t_plus_1_blocks_same_day_sell_but_allows_next_day():
    m = _market(_bars([10.0] * 10))
    s, eng = _run(m, {0: {"open": [("buy_value", "600000.XSHG", 10_000)], "close": [("sell", "600000.XSHG", None)]}, 1: {"open": [("sell", "600000.XSHG", None)]}})
    assert s.log[0][3] == 1000 and s.log[1][3] == 0 and s.log[2][3] == 1000


def test_limit_up_blocks_buy_and_limit_down_blocks_sell():
    closes = [10.0, 11.0, 11.0, 9.9, 9.9, 9.9, 9.9, 9.9, 9.9, 9.9]   # 第1天涨停 11.0，第3天跌停 9.9
    m = _market(_bars(closes))
    s, _ = _run(m, {1: {"close": [("buy_value", "600000.XSHG", 10_000)]}})
    assert s.log[0][3] == 0                                           # 涨停买不进
    s2, _ = _run(m, {0: {"open": [("buy_value", "600000.XSHG", 10_000)]}, 3: {"close": [("sell", "600000.XSHG", None)]}})
    assert s2.log[0][3] > 0 and s2.log[1][3] == 0                     # 跌停卖不出


def test_suspended_day_cannot_trade():
    df = _bars([10.0] * 10).drop(DATES[2])
    m = _market(df)
    s, _ = _run(m, {2: {"open": [("buy_value", "600000.XSHG", 10_000)]}})
    assert s.log[0][3] == 0


def test_no_lookahead_in_open_phase():
    df = _bars([10.0, 10.0, 10.0, 50.0, 10.0, 10.0, 10.0, 10.0, 10.0, 10.0])
    m = _market(df)
    seen = {}

    class Probe(Strategy):
        def on_open(self, ctx):
            if ctx.date == DATES[3]:
                seen["open_hist_last"] = ctx.history("600000.XSHG", 1)["close"].iloc[-1]

        def on_close(self, ctx):
            if ctx.date == DATES[3]:
                seen["close_hist_last"] = ctx.history("600000.XSHG", 1)["close"].iloc[-1]

    Engine(m, Probe(), SimBroker(1e5), BacktestConfig()).run()
    assert seen["open_hist_last"] == 10.0        # 开盘时看不到当天
    assert seen["close_hist_last"] == 50.0       # 尾盘能看到当天


def test_after_close_cannot_order():
    m = _market(_bars([10.0] * 10))

    class Bad(Strategy):
        def after_close(self, ctx):
            ctx.buy_value("600000.XSHG", 1000)

    with pytest.raises(RuntimeError):
        Engine(m, Bad(), SimBroker(1e5), BacktestConfig()).run()


def test_equity_conserves_without_trading():
    m = _market(_bars([10.0] * 10))
    _, eng = _run(m, {})
    assert (eng.result().equity["equity"] == 100_000).all()
