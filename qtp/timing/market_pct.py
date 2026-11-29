"""大盘涨跌幅熔断择时（来自 TEST1.py 的 market_timing_check）。

规则：
  1. 指数当日涨跌幅 <= panic（默认 -2.3%）：清仓，系统关闭（防系统性杀跌）。
  2. 系统关闭期间，若当日涨幅 >= restart（默认 4%）或连续两日合计 >= restart：重新开启。
"""
from __future__ import annotations

from ..config import MarketPctConfig
from ..utils import get_logger
from .base import Timing, TimingDecision

log = get_logger("qtp.timing")


class MarketPctTiming(Timing):
    name = "market_pct"

    def __init__(self, cfg: MarketPctConfig):
        self.cfg = cfg
        self.active = True

    def evaluate(self, ctx) -> TimingDecision:
        r0 = ctx.index_return(self.cfg.index, 0)
        r1 = ctx.index_return(self.cfg.index, 1)

        if r0 <= self.cfg.panic:
            if self.active:
                log.info("%s 大盘冰点 %.2f%% <= %.2f%%，清仓并停止选股", ctx.date.date(), r0 * 100, self.cfg.panic * 100)
            self.active = False
            return TimingDecision(False, True, f"大盘{r0:.2%}触发熔断")

        if not self.active:
            if r0 >= self.cfg.restart or (r0 + r1) >= self.cfg.restart:
                log.info("%s 大盘回暖（今 %.2f%% / 昨 %.2f%%），系统重启", ctx.date.date(), r0 * 100, r1 * 100)
                self.active = True
            else:
                return TimingDecision(False, False, "大盘冰点期，空仓观望")
        return TimingDecision(True, False)

    def get_state(self) -> dict:
        return {"active": self.active}

    def set_state(self, state: dict) -> None:
        self.active = bool(state.get("active", True))
