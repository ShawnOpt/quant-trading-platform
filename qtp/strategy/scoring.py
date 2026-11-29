"""70 分打分体系（来自 TEST1.py）。

绝对分（逐只计算）：
  KDJ 超卖/放量反弹            5
  短/长线(三日/21日位置)       5
  周线趋势 MA30>MA60 / >MA120  4 + 6
  MACD 金叉 / DIF上行          10 / 5
横向排名分（在幸存者内部按名次，各 10 分）：
  换手率(低好) / PE(低好) / PB(低好) / 红砖剪刀差性价比(高好)
满分 70 = 排名分 4×10 + KDJ 5 + 短长线 5 + 周线趋势 10 + MACD 10
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from ..indicators import kdj, macd


def absolute_scores(df: pd.DataFrame) -> dict:
    C, H, L, V = df["close"], df["high"], df["low"], df["volume"]

    _, _, j = kdj(df)
    pct = (C.iloc[-1] - C.iloc[-2]) / C.iloc[-2]
    kdj_score = 5 if (j.iloc[-1] < 20 or (j.iloc[-2] < 20 and V.iloc[-1] > V.iloc[-2] and pct >= 0.03)) else 0

    c3max, l3min = C.rolling(3).max(), L.rolling(3).min()
    c21max, l21min = C.rolling(21).max(), L.rolling(21).min()
    short_line = np.where(c3max == l3min, 0, 100 * (C - l3min) / (c3max - l3min))[-1]
    long_line = np.where(c21max == l21min, 0, 100 * (C - l21min) / (c21max - l21min))[-1]
    line_score = 5 if (short_line < 30 and long_line > 80) else 0

    m30, m60, m120 = (C.rolling(n).mean().iloc[-1] for n in (30, 60, 120))
    trend_score = (4 if m30 > m60 else 0) + (6 if m30 > m120 else 0)

    dif, dea = macd(C)
    macd_score = 0
    if dif.iloc[-1] > 0:
        if dif.iloc[-1] > dea.iloc[-1] and dif.iloc[-2] <= dea.iloc[-2]:
            macd_score = 10
        elif dif.iloc[-1] > dif.iloc[-2]:
            macd_score = 5

    return {"kdj_score": kdj_score, "line_score": line_score, "trend_score": trend_score, "macd_score": macd_score}


def divergence_factor(today_pct: float, red_len: float, green_len: float) -> float:
    """红砖剪刀差性价比：红砖/绿砖比例的平方 ÷ (当日涨幅+1%)。涨得少、红砖长 → 分高。"""
    ratio = red_len / green_len if green_len > 0 else 0.0
    return ratio**2 / (max(today_pct, 0.0) + 0.01)


def rank_scores(cand: pd.DataFrame) -> pd.DataFrame:
    """输入列：turnover_rate_10d, pe, pb, divergence_factor 及各绝对分；返回含 total_score 并降序排列。"""
    cand = cand.copy()
    cand.loc[cand["pe"].isna() | (cand["pe"] <= 0), "pe"] = 99999
    cand.loc[cand["pb"].isna() | (cand["pb"] <= 0), "pb"] = 99999
    step = 10.0 / len(cand)

    def rank_score(col: str, ascending: bool) -> pd.Series:
        return 10.0 - (cand[col].rank(method="min", ascending=ascending) - 1) * step

    cand["turnover_score"] = rank_score("turnover_rate_10d", True)
    cand["pe_score"] = rank_score("pe", True)
    cand["pb_score"] = rank_score("pb", True)
    cand["brick_score"] = rank_score("divergence_factor", False)
    cand["total_score"] = (
        cand[["turnover_score", "pe_score", "pb_score", "brick_score", "kdj_score", "line_score", "trend_score", "macd_score"]].sum(axis=1)
    )
    return cand.sort_values("total_score", ascending=False)
