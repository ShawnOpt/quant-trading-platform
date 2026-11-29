from __future__ import annotations

from abc import ABC


class Strategy(ABC):
    """策略接口。引擎每个交易日依次调用 on_open -> on_close -> after_close。"""

    def on_open(self, ctx) -> None:
        """开盘阶段（成交价=开盘价）：T+1 减仓、止损、按昨夜候选名单买入。"""

    def on_close(self, ctx) -> None:
        """尾盘阶段（成交价=收盘价）：择时、砖型图离场。"""

    def after_close(self, ctx) -> None:
        """盘后：选股，产生明日候选名单。不可下单。"""

    # 纸面交易需要把策略状态落盘
    def get_state(self) -> dict:
        return {}

    def set_state(self, state: dict) -> None:
        pass
