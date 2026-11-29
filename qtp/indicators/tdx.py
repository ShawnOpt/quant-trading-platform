"""通达信风格指标：SMA / EMA / 砖型图 / KDJ / MACD。

SMA(S, N, M) 与通达信一致：Y = (M*X + (N-M)*Y_prev) / N，首值取 X[0]。
它等价于 ewm(alpha=M/N, adjust=False)，因此这里向量化实现（原版为 Python 循环，结果一致，见 tests）。
"""
from __future__ import annotations

from typing import NamedTuple

import numpy as np
import pandas as pd


def sma(s: pd.Series, n: int, m: int) -> pd.Series:
    return s.fillna(0).ewm(alpha=m / n, adjust=False).mean()


def ema(s: pd.Series, n: int) -> pd.Series:
    return s.ewm(span=n, adjust=False).mean()


class BrickState(NamedTuple):
    today_brick: float
    today_red_len: float      # 今日红砖长度（今日砖 > 昨日砖时）
    yest_green_len: float     # 昨日绿砖长度（前日砖 > 昨日砖时）
    is_red: bool


def brick_series(df: pd.DataFrame) -> pd.Series:
    """砖型图数值序列（需要 high/low/close 列）。"""
    H, L, C = df["high"], df["low"], df["close"]
    h4 = H.rolling(4).max().bfill()
    l4 = L.rolling(4).min().bfill()
    denom = (h4 - l4).replace(0, 0.001)

    var1a = (h4 - C) / denom * 100 - 90
    var2a = sma(var1a, 4, 1) + 100
    var3a = (C - l4) / denom * 100
    var4a = sma(var3a, 6, 1)
    var5a = sma(var4a, 6, 1) + 100
    var6a = var5a - var2a
    return pd.Series(np.where(var6a > 4, var6a - 4, 0.0), index=df.index)


def brick_state(df: pd.DataFrame) -> BrickState:
    """最近三根砖的红绿状态。数据不足 3 根时返回"非红"。"""
    if len(df) < 3:
        return BrickState(0.0, 0.0, 0.0, False)
    b = brick_series(df)
    today, yest, before = b.iloc[-1], b.iloc[-2], b.iloc[-3]
    is_red = bool(today > yest)
    red_len = float(today - yest) if is_red else 0.0
    green_len = float(before - yest) if before > yest else 0.0
    return BrickState(float(today), red_len, green_len, is_red)


def kdj(df: pd.DataFrame, n: int = 9) -> tuple[pd.Series, pd.Series, pd.Series]:
    C, H, L = df["close"], df["high"], df["low"]
    ll, hh = L.rolling(n).min(), H.rolling(n).max()
    rsv = pd.Series(np.where(hh == ll, 0, (C - ll) / (hh - ll) * 100), index=df.index)
    k = sma(rsv, 3, 1)
    d = sma(k, 3, 1)
    return k, d, 3 * k - 2 * d


def macd(close: pd.Series, fast: int = 12, slow: int = 26, signal: int = 9):
    dif = ema(close, fast) - ema(close, slow)
    dea = ema(dif, signal)
    return dif, dea
