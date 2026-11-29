import numpy as np
import pandas as pd

from qtp.indicators import brick_series, brick_state, ema, sma


def _sma_loop(S, N, M):
    """原版 TEST1.py 的循环实现，作为参照。"""
    S = S.fillna(0)
    res, prev = [], S.iloc[0]
    for val in S:
        prev = (M * val + (N - M) * prev) / N
        res.append(prev)
    return pd.Series(res, index=S.index)


def test_sma_matches_original_loop():
    s = pd.Series(np.random.default_rng(0).normal(50, 5, 200))
    for n, m in [(4, 1), (6, 1), (3, 1)]:
        pd.testing.assert_series_equal(sma(s, n, m), _sma_loop(s, n, m), check_exact=False, rtol=1e-12)


def test_ema_first_value():
    s = pd.Series([1.0, 2.0, 3.0])
    assert ema(s, 3).iloc[0] == 1.0


def _ohlc(close):
    close = pd.Series(close, dtype=float)
    return pd.DataFrame({"high": close * 1.01, "low": close * 0.99, "close": close, "open": close})


def test_brick_nonnegative_and_state_short_input():
    df = _ohlc(np.linspace(10, 12, 60) + np.sin(np.arange(60)))
    assert (brick_series(df) >= 0).all()
    assert brick_state(df.iloc[:2]).is_red is False


def test_brick_state_consistency():
    df = _ohlc(10 + np.cumsum(np.random.default_rng(1).normal(0, 0.3, 120)))
    st = brick_state(df)
    b = brick_series(df)
    assert st.is_red == (b.iloc[-1] > b.iloc[-2])
    assert (st.today_red_len > 0) == st.is_red
