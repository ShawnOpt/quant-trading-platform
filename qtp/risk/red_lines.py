"""选股红线：一票否决。

每条规则是 `(名称, 函数)`，函数返回 True 表示"触线，淘汰"。
原版 TEST1.py 的标题写"九大红线"，但代码里实际实现的是下面 6 条；
想补齐其余规则，只需往 RED_LINES 里追加 `(名称, 函数)` 即可，无需改其他代码。
"""
from __future__ import annotations

from typing import Callable, Optional

import pandas as pd

Rule = Callable[[pd.DataFrame], bool]


def _below_ma60(df: pd.DataFrame) -> bool:
    c = df["close"]
    return bool(c.iloc[-1] < c.rolling(60).mean().iloc[-1])


def _drawdown_from_20d_high(df: pd.DataFrame) -> bool:
    high20 = df["high"].iloc[-20:].max()
    return bool((high20 - df["close"].iloc[-1]) / high20 > 0.25)


def _heavy_volume_big_drop(df: pd.DataFrame) -> bool:
    """近5日出现 放量(>10日均量2.5倍) 且 跌幅>4% 的大阴线。"""
    c, v = df["close"], df["volume"]
    vol_ma10 = v.rolling(10).mean()
    for i in range(-5, 0):
        pct = (c.iloc[i] - c.iloc[i - 1]) / c.iloc[i - 1]
        if v.iloc[i] > vol_ma10.iloc[i] * 2.5 and pct < -0.04:
            return True
    return False


def _high_after_doubling(df: pd.DataFrame) -> bool:
    """价格逼近区间高点(>90%)，且区间涨幅已超 100%。"""
    hi, lo = df["high"].max(), df["low"].min()
    return bool(df["close"].iloc[-1] > hi * 0.90 and (hi - lo) / lo > 1.0)


def _dead_range_10d(df: pd.DataFrame) -> bool:
    """近10日振幅不足 5%：死水一潭。"""
    rng = df["high"].iloc[-10:].max() - df["low"].iloc[-10:].min()
    return bool(rng / df["close"].iloc[-11] < 0.05)


def _long_upper_shadow(df: pd.DataFrame) -> bool:
    """上影线 > 3 倍实体，且收盘在 MA20 之上（冲高回落）。"""
    c, o, h = df["close"].iloc[-1], df["open"].iloc[-1], df["high"].iloc[-1]
    body = abs(c - o)
    upper = h - max(c, o)
    return bool(body > 0 and upper / body > 3.0 and c > df["close"].rolling(20).mean().iloc[-1])


RED_LINES: list[tuple[str, Rule]] = [
    ("跌破60日线", _below_ma60),
    ("20日高点回撤>25%", _drawdown_from_20d_high),
    ("近5日放量大阴", _heavy_volume_big_drop),
    ("高位且区间翻倍", _high_after_doubling),
    ("近10日振幅<5%", _dead_range_10d),
    ("冲高长上影", _long_upper_shadow),
]


def check_red_lines(df: pd.DataFrame, rules: Optional[list] = None) -> Optional[str]:
    """返回第一条触线规则的名称；全部通过返回 None。需要 open/high/low/close/volume，至少 60 根。"""
    for name, rule in rules or RED_LINES:
        if rule(df):
            return name
    return None


def pass_red_lines(df: pd.DataFrame, rules: Optional[list] = None) -> bool:
    return check_red_lines(df, rules) is None
