import pandas as pd
import pytest

from qtp.broker import SimBroker

D = pd.Timestamp("2024-01-02")


def test_buy_lot_fee_and_cost():
    b = SimBroker(100_000, commission=0.0003, min_commission=5)
    n = b.buy("600000.XSHG", 1050, 10.0, D)
    assert n == 1000                                   # 向下取整手
    assert b.cash == pytest.approx(100_000 - 10_000 - 5)  # 佣金 3 元 < 最低 5 元
    assert b.positions["600000.XSHG"].avg_cost == pytest.approx(10.005)


def test_buy_limited_by_cash():
    b = SimBroker(1_020, min_commission=5)
    assert b.buy("A", 500, 10.0, D) == 100


def test_t_plus_1():
    b = SimBroker(100_000)
    b.buy("A", 1000, 10.0, D)
    assert b.sell("A", 1000, 10.5, D) == 0             # 当日买入不可卖
    b.new_day()
    assert b.sell("A", 1000, 10.5, D + pd.Timedelta(days=1)) == 1000
    assert "A" not in b.positions


def test_sell_tax_and_pnl():
    b = SimBroker(100_000, commission=0.0003, min_commission=5, stamp_tax=0.001)
    b.buy("A", 1000, 10.0, D)
    b.new_day()
    b.sell("A", 1000, 11.0, D)
    t = b.trades[-1]
    assert t.tax == pytest.approx(11.0)
    assert t.pnl == pytest.approx(11_000 - 5 - 11 - 10_005)


def test_partial_sell_rounds_to_lot():
    b = SimBroker(100_000)
    b.buy("A", 1000, 10.0, D)
    b.new_day()
    assert b.sell("A", 450, 10.0, D) == 400


def test_state_roundtrip():
    b = SimBroker(100_000)
    b.buy("A", 1000, 10.0, D)
    b2 = SimBroker(0)
    b2.load_state(b.to_state())
    assert b2.cash == b.cash and b2.positions["A"].amount == 1000 and len(b2.trades) == 1
