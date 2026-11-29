from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass


@dataclass
class TimingDecision:
    trade_ok: bool = True        # False：暂停选股/买入
    liquidate: bool = False      # True：立即清仓
    reason: str = ""


class Timing(ABC):
    """择时模块。每个交易日在 close 阶段被调用一次（使用含当日的完整数据）。"""

    name = "timing"

    @abstractmethod
    def evaluate(self, ctx) -> TimingDecision: ...

    def get_state(self) -> dict:
        return {}

    def set_state(self, state: dict) -> None:
        pass


class CompositeTiming(Timing):
    """多个择时模块取"并"：任何一个说不能交易就不交易，任何一个要清仓就清仓。"""

    name = "composite"

    def __init__(self, parts: list[Timing]):
        self.parts = parts

    def evaluate(self, ctx) -> TimingDecision:
        out = TimingDecision()
        reasons = []
        for p in self.parts:
            d = p.evaluate(ctx)
            out.trade_ok &= d.trade_ok
            out.liquidate |= d.liquidate
            if d.reason:
                reasons.append(d.reason)
        out.reason = "; ".join(reasons)
        return out

    def get_state(self) -> dict:
        return {p.name: p.get_state() for p in self.parts}

    def set_state(self, state: dict) -> None:
        for p in self.parts:
            p.set_state(state.get(p.name, {}))
