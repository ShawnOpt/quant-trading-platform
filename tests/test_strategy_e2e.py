import json

import pandas as pd
import pytest

from qtp.backtest import run_backtest, write_report
from qtp.config import Config, load_config
from qtp.data import generate_synthetic, load_csv, save_csv
from qtp.live import PaperTrader


def _cfg(**over):
    cfg = Config()
    cfg.backtest.initial_cash = 100_000
    for k, v in over.items():
        setattr(cfg.backtest, k, v)
    return cfg


def test_backtest_runs_and_invariants(small_data):
    res, eng = run_backtest(_cfg(), small_data)
    assert len(res.equity) == len(small_data.calendar)
    # 资金恒等式：现金 + 持仓市值 = 净值；现金不为负
    assert (res.equity["cash"] >= -1e-6).all()
    t = res.trades
    if len(t):
        assert (t["price"] > 0).all()
        assert (t[t["side"] == "buy"]["shares"] % 100 == 0).all()      # 买入必为整手
        # 卖出盈亏与现金流一致：期末净值 = 初始资金 + 全部已实现盈亏 + 持仓浮盈（无持仓时严格相等）
        if res.equity["n_positions"].iloc[-1] == 0:
            assert res.equity["equity"].iloc[-1] == pytest.approx(100_000 + t["pnl"].sum(), rel=1e-9)


def test_sector_timing_enabled_runs(small_data):
    cfg = _cfg()
    cfg.timing.sector_breadth.enabled = True
    cfg.timing.sector_heat.enabled = True
    res, _ = run_backtest(cfg, small_data)
    assert len(res.equity) == len(small_data.calendar)


def test_deterministic(small_data):
    a, _ = run_backtest(_cfg(), small_data)
    b, _ = run_backtest(_cfg(), small_data)
    pd.testing.assert_frame_equal(a.equity, b.equity)


def test_report_files(small_data, tmp_path):
    res, _ = run_backtest(_cfg(), small_data)
    out = write_report(res, tmp_path)
    for f in ("summary.json", "equity.csv", "trades.csv", "report.md"):
        assert (out / f).exists()


def test_csv_roundtrip(tmp_path):
    d = generate_synthetic(10, 80, seed=1)
    save_csv(d, tmp_path)
    d2 = load_csv(tmp_path)
    assert d2.symbols == d.symbols
    sym = d.symbols[0]
    pd.testing.assert_series_equal(d.bars[sym]["close"], d2.bars[sym]["close"], check_freq=False, check_names=False)


def test_paper_trader_incremental_equals_batch(tmp_path):
    """分两次推进（模拟每天跑一次）的结果应与一次性推进完全一致。"""
    data = generate_synthetic(40, 200, seed=5)
    cfg = _cfg()
    start = str(data.calendar[100].date())

    cut = data.calendar[150]
    d1 = type(data)({s: df[df.index <= cut] for s, df in data.bars.items()}, {c: df[df.index <= cut] for c, df in data.index_bars.items()}, data.info)

    t1 = PaperTrader(cfg, tmp_path / "a" / "state", tmp_path / "a" / "sig")
    t1.run(d1, start=start)
    sig_inc = t1.run(data)                       # 第二次：补齐剩余交易日
    t2 = PaperTrader(cfg, tmp_path / "b" / "state", tmp_path / "b" / "sig")
    sig_all = t2.run(data, start=start)

    assert sig_inc["equity"] == pytest.approx(sig_all["equity"])
    assert sig_inc["buy_list_next_open"] == sig_all["buy_list_next_open"]
    assert sig_inc["positions"] == sig_all["positions"]
    assert (tmp_path / "b" / "sig" / f"{sig_all['as_of']}.json").exists()


def test_default_yaml_loads():
    cfg = load_config("config/default.yaml")
    assert cfg.timing.market_pct.panic == -0.023 and cfg.strategy.params.max_positions == 2


def test_unknown_config_key_rejected(tmp_path):
    p = tmp_path / "bad.yaml"
    p.write_text("backtest:\n  initial_cahs: 1\n", encoding="utf-8")
    with pytest.raises(ValueError):
        load_config(p)
