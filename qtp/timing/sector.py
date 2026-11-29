"""板块类择时（来自 板块择时.py 的两个思路，改写为无状态可复用模块）。

SectorBreadthTiming  行业广度：站上 20 日线的个股占比最高的行业，若是防御板块（银行/煤炭/采掘/钢铁）→ 避险。
SectorHeatFilter     行业热度：收益率分位 与 换手率分位 各占 50%，剔除热度最高/最低 N 个行业里的个股。

与原版的差异：
  * 原版在遍历字典时删除元素（RuntimeError 隐患），这里改为列表推导。
  * 原版对行业收益率 round(…, 2) 导致大量并列，这里保留完整精度。
  * 换手率用"成交量/流通股本"近似聚宽的 turnover_ratio。
"""
from __future__ import annotations

from typing import Optional

import numpy as np
import pandas as pd

from ..config import SectorBreadthConfig, SectorHeatConfig
from ..utils import get_logger
from .base import Timing, TimingDecision

log = get_logger("qtp.timing")


class SectorBreadthTiming(Timing):
    name = "sector_breadth"
    MA = 20

    def __init__(self, cfg: SectorBreadthConfig):
        self.cfg = cfg
        self._cache: dict[pd.Timestamp, Optional[str]] = {}

    def leader(self, ctx) -> Optional[str]:
        """站上 MA20 个股占比最高的行业；数据不足返回 None。"""
        if ctx.date in self._cache:
            return self._cache[ctx.date]
        ratios: dict[str, float] = {}
        for ind, syms in ctx.data.industries().items():
            flags = []
            for s in syms:
                w = ctx.data.closes_window(s, ctx.date, self.MA, include_today=True)
                if w is not None:
                    flags.append(w[-1] > w.mean())
            if flags:
                ratios[ind] = round(100.0 * sum(flags) / len(flags))
        top = max(ratios, key=ratios.get) if ratios else None
        self._cache[ctx.date] = top
        return top

    def evaluate(self, ctx) -> TimingDecision:
        top = self.leader(ctx)
        if top is not None and top in set(self.cfg.defensive):
            return TimingDecision(False, self.cfg.action == "liquidate", f"广度领先行业为防御板块：{top}")
        return TimingDecision(True, False)


class SectorHeatFilter:
    """选股过滤器：`apply(ctx, symbols)` 返回剔除过热/过冷行业后的列表。"""

    def __init__(self, cfg: SectorHeatConfig):
        self.cfg = cfg
        self._cache: dict[pd.Timestamp, pd.DataFrame] = {}

    def heat_table(self, ctx) -> pd.DataFrame:
        """行业热度表（按综合分降序）。列：return, turnover, score。"""
        if ctx.date in self._cache:
            return self._cache[ctx.date]
        n = self.cfg.lookback
        shares = ctx.data.info["circulating_shares"] if "circulating_shares" in ctx.data.info else None
        rows = {}
        for ind, syms in ctx.data.industries().items():
            rets, turns = [], []
            for s in syms:
                h = ctx.data.history(s, ctx.date, n + 1, include_today=True)
                if len(h) < n + 1:
                    continue
                rets.append(h["close"].iloc[-1] / h["close"].iloc[0] - 1)
                if shares is not None and shares.get(s, 0) > 0:
                    turns.append((h["volume"].iloc[1:] / shares[s]).mean())
            if rets:
                rows[ind] = {"return": float(np.mean(rets)), "turnover": float(np.mean(turns)) if turns else np.nan}
        df = pd.DataFrame.from_dict(rows, orient="index", columns=["return", "turnover"])
        if df.empty:
            self._cache[ctx.date] = df.assign(score=[])
            return self._cache[ctx.date]
        df["score"] = df["return"].rank(pct=True) * 0.5 + df["turnover"].rank(pct=True).fillna(0.5) * 0.5
        df = df.sort_values("score", ascending=False)
        self._cache[ctx.date] = df
        return df

    def apply(self, ctx, symbols: list[str]) -> list[str]:
        table = self.heat_table(ctx)
        k = self.cfg.top_n + self.cfg.bottom_n
        if len(table) <= k:          # 行业太少，不过滤
            return list(symbols)
        banned = set(table.index[: self.cfg.top_n]) | set(table.index[-self.cfg.bottom_n :]) if self.cfg.bottom_n else set(table.index[: self.cfg.top_n])
        kept = [s for s in symbols if ctx.data.industry(s) not in banned]
        if len(kept) != len(symbols):
            log.debug("%s 热度过滤剔除 %d 只（行业 %s）", ctx.date.date(), len(symbols) - len(kept), sorted(banned))
        return kept
