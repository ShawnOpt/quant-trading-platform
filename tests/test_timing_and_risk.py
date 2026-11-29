import numpy as np
import pandas as pd

from qtp.backtest import Context
from qtp.broker import SimBroker
from qtp.config import MarketPctConfig, SectorBreadthConfig, SectorHeatConfig
from qtp.risk import RED_LINES, check_red_lines
from qtp.timing import MarketPctTiming, SectorBreadthTiming, SectorHeatFilter


def _flat_df(n=120, price=10.0):
    return pd.DataFrame(
        {"open": price, "high": price * 1.01, "low": price * 0.99, "close": price, "volume": 1e6},
        index=pd.bdate_range("2023-01-02", periods=n),
    )


def test_red_line_dead_range_triggers_on_flat_series():
    assert check_red_lines(_flat_df()) is not None          # 走平：被某条红线挡掉（60日线/死水）


def test_red_line_names_unique_and_count():
    names = [n for n, _ in RED_LINES]
    assert len(names) == len(set(names)) == 6


def test_red_line_pass_on_healthy_uptrend():
    n = 120
    close = 10 * (1 + 0.004) ** np.arange(n) * (1 + 0.03 * np.sin(np.arange(n) / 3))
    # 实体 1%、上影 0.5%：不会触发"长上影"
    df = pd.DataFrame({"open": close * 0.99, "high": close * 1.005, "low": close * 0.985, "close": close, "volume": 1e6})
    assert check_red_lines(df) is None


class _FakeCtx:
    """只实现 MarketPctTiming 需要的接口。"""

    def __init__(self, r0, r1):
        self.r = {0: r0, 1: r1}
        self.date = pd.Timestamp("2024-01-02")

    def index_return(self, code, back=0):
        return self.r[back]


def test_market_pct_panic_then_restart():
    t = MarketPctTiming(MarketPctConfig())
    d = t.evaluate(_FakeCtx(-0.03, 0.0))
    assert d.liquidate and not d.trade_ok and not t.active
    d = t.evaluate(_FakeCtx(0.01, 0.0))                 # 未达重启线
    assert not d.trade_ok and not d.liquidate
    d = t.evaluate(_FakeCtx(0.02, 0.025))               # 连续两日合计 4.5% >= 4%
    assert d.trade_ok and t.active


def test_market_pct_state_roundtrip():
    t = MarketPctTiming(MarketPctConfig())
    t.evaluate(_FakeCtx(-0.05, 0))
    t2 = MarketPctTiming(MarketPctConfig())
    t2.set_state(t.get_state())
    assert t2.active is False


def test_sector_modules_on_synthetic(small_data):
    ctx = Context(small_data, SimBroker(1e5))
    ctx.date, ctx.phase = small_data.calendar[-1], "close"
    # 防御板块名单覆盖全部行业 => 必然触发避险
    all_inds = list(small_data.industries())
    br = SectorBreadthTiming(SectorBreadthConfig(enabled=True, defensive=all_inds))
    assert not br.evaluate(ctx).trade_ok
    br2 = SectorBreadthTiming(SectorBreadthConfig(enabled=True, defensive=[]))
    assert br2.evaluate(ctx).trade_ok

    heat = SectorHeatFilter(SectorHeatConfig(enabled=True, top_n=2, bottom_n=2))
    table = heat.heat_table(ctx)
    assert list(table.columns) == ["return", "turnover", "score"] and table["score"].is_monotonic_decreasing
    syms = small_data.symbols
    kept = heat.apply(ctx, syms)
    banned = set(table.index[:2]) | set(table.index[-2:])
    assert all(small_data.industry(s) not in banned for s in kept)
    assert len(kept) < len(syms)
