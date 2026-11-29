from __future__ import annotations

from ..config import Config
from ..timing import build_timing
from .base import Strategy
from .brick import BrickStrategy


def build_strategy(cfg: Config) -> Strategy:
    if cfg.strategy.name == "brick":
        timing, heat = build_timing(cfg.timing)
        return BrickStrategy(cfg.strategy.params, timing, heat)
    raise ValueError(f"未知策略: {cfg.strategy.name}（目前可选: brick）")


__all__ = ["Strategy", "BrickStrategy", "build_strategy"]
