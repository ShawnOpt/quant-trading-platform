"""合成行情生成器：仅用于演示、单元测试和 CI 冒烟，**不代表真实市场**，回测收益没有任何参考意义。

特点：三状态(牛/熊/震荡)市场因子 + 行业因子 + 个股噪声；厚尾；涨跌停；随机停牌；指数为等权合成。
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .market import MarketData, limit_ratio

INDUSTRIES = ["银行", "煤炭", "钢铁", "电子", "医药", "食品饮料", "计算机", "汽车", "化工", "传媒"]


def _t(rng, df: float, size, scale: float) -> np.ndarray:
    """方差为 scale^2 的 t 分布噪声。"""
    return rng.standard_t(df, size) * scale / np.sqrt(df / (df - 2))


def generate_synthetic(n_stocks: int = 150, n_days: int = 700, seed: int = 42, start: str = "2023-01-03") -> MarketData:
    rng = np.random.default_rng(seed)
    dates = pd.bdate_range(start, periods=n_days)

    # 市场状态：0 牛 / 1 熊 / 2 震荡
    drift = np.array([0.0012, -0.0015, 0.0002])
    vol = np.array([0.009, 0.014, 0.010])
    trans = np.array([[0.985, 0.005, 0.010], [0.010, 0.975, 0.015], [0.012, 0.008, 0.980]])
    state, states = 2, []
    for _ in range(n_days):
        state = rng.choice(3, p=trans[state])
        states.append(state)
    states = np.array(states)
    mkt = drift[states] + _t(rng, 4, n_days, 1.0) * vol[states]
    ind_f = rng.normal(0, 0.006, (n_days, len(INDUSTRIES)))

    # 代码：沪主板 6xxxxx / 深主板 0xxxxx / 创业板 300xxx
    codes = []
    for i in range(n_stocks):
        r = i % 3
        codes.append(f"{600000 + i}.XSHG" if r == 0 else f"{1 + i:06d}.XSHE" if r == 1 else f"{300000 + i}.XSHE")

    is_st = rng.random(n_stocks) < 0.03
    industry = [INDUSTRIES[int(k)] for k in rng.integers(0, len(INDUSTRIES), n_stocks)]
    info = pd.DataFrame(
        {
            "name": [f"股票{i:03d}" for i in range(n_stocks)],
            "industry": industry,
            "is_st": is_st,
            "circulating_shares": np.exp(rng.normal(21.0, 0.8, n_stocks)),   # ~ 1e9 股量级
            "pe": np.where(rng.random(n_stocks) < 0.1, -rng.random(n_stocks) * 50, np.exp(rng.normal(3.2, 0.6, n_stocks))),
            "pb": np.exp(rng.normal(0.7, 0.6, n_stocks)),
        },
        index=codes,
    )

    bars: dict[str, pd.DataFrame] = {}
    closes = np.full((n_days, n_stocks), np.nan)
    for j, sym in enumerate(codes):
        lim = limit_ratio(sym, bool(is_st[j]))
        beta = rng.uniform(0.7, 1.3)
        idio = rng.uniform(0.012, 0.025)
        ind_idx = INDUSTRIES.index(industry[j])
        r = beta * mkt + ind_f[:, ind_idx] + _t(rng, 5, n_days, idio)
        r = np.clip(r, -lim, lim)
        gaps = np.clip(rng.normal(0, 0.004, n_days), -lim * 0.8, lim * 0.8)
        spread_hi = np.abs(rng.normal(0, 0.006, n_days))
        spread_lo = np.abs(rng.normal(0, 0.006, n_days))
        base_vol = np.exp(rng.normal(15.0, 0.6))
        vol_noise = np.exp(rng.normal(0, 0.3, n_days))

        pre = float(np.round(np.exp(rng.normal(2.6, 0.6)), 2))
        rows = []
        for t in range(n_days):
            hi_lim, lo_lim = round(pre * (1 + lim), 2), round(pre * (1 - lim), 2)
            c = round(pre * (1 + r[t]), 2)
            c = min(max(c, lo_lim), hi_lim)
            o = min(max(round(pre * (1 + gaps[t]), 2), lo_lim), hi_lim)
            h = min(max(max(o, c) * (1 + spread_hi[t]), max(o, c)), hi_lim)
            l = max(min(min(o, c) * (1 - spread_lo[t]), min(o, c)), lo_lim)
            v = base_vol * vol_noise[t] * (1 + 8 * abs(c / pre - 1))
            rows.append((o, round(h, 2), round(l, 2), c, v))
            pre = c
        df = pd.DataFrame(rows, index=dates, columns=["open", "high", "low", "close", "volume"])
        closes[:, j] = df["close"].to_numpy()
        # 随机停牌（约 0.3% 的交易日；前 30 天不停牌，保证有足够历史）
        drop = rng.random(n_days) < 0.003
        drop[:30] = False
        bars[sym] = df[~drop]

    def make_index(cols: slice) -> pd.DataFrame:
        ret = np.nanmean(np.diff(closes[:, cols], axis=0) / closes[:-1, cols], axis=1)
        ret = np.concatenate([[0.0], ret])
        close = 1000 * np.cumprod(1 + ret)
        pre = np.concatenate([[1000.0], close[:-1]])
        o = pre * (1 + rng.normal(0, 0.002, n_days))
        h = np.maximum(o, close) * (1 + np.abs(rng.normal(0, 0.003, n_days)))
        l = np.minimum(o, close) * (1 - np.abs(rng.normal(0, 0.003, n_days)))
        return pd.DataFrame(
            {"open": o, "high": h, "low": l, "close": close, "volume": 1e9 * np.exp(rng.normal(0, 0.2, n_days)), "pre_close": pre},
            index=dates,
        )

    index_bars = {"000985.XSHG": make_index(slice(None)), "000300.XSHG": make_index(slice(0, min(40, n_stocks)))}
    return MarketData(bars, index_bars, info)
