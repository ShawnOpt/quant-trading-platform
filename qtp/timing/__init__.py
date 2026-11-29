from __future__ import annotations

from ..config import TimingConfig
from .base import CompositeTiming, Timing, TimingDecision
from .market_pct import MarketPctTiming
from .sector import SectorBreadthTiming, SectorHeatFilter


def build_timing(cfg: TimingConfig) -> tuple[Timing, "SectorHeatFilter | None"]:
    """按配置组装择时（并集）与选股热度过滤器。"""
    parts: list[Timing] = []
    if cfg.market_pct.enabled:
        parts.append(MarketPctTiming(cfg.market_pct))
    if cfg.sector_breadth.enabled:
        parts.append(SectorBreadthTiming(cfg.sector_breadth))
    heat = SectorHeatFilter(cfg.sector_heat) if cfg.sector_heat.enabled else None
    return CompositeTiming(parts), heat


__all__ = [
    "Timing", "TimingDecision", "CompositeTiming", "MarketPctTiming",
    "SectorBreadthTiming", "SectorHeatFilter", "build_timing",
]
