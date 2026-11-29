"""砖型图买点策略（TEST1.py 的日线移植版）。

一天的流程（括号内是原版聚宽定时任务）：
  on_open     T+1 减仓(09:31) -> 止损检查(09:33) -> 按昨夜名单买入(09:30)
  on_close    大盘熔断择时(14:55) -> 弱启动离场(handle_data) -> 砖型图红绿离场(14:57)
  after_close 红线过滤 + 砖型图绿翻红 + 70分打分，取前 N 只作为明日名单(16:00)

日线近似带来的差异见 docs/strategy.md。
"""
from __future__ import annotations

from datetime import date

import pandas as pd

from ..config import BrickParams
from ..indicators import brick_state
from ..risk import check_red_lines
from ..timing import Timing, TimingDecision
from ..timing.sector import SectorHeatFilter
from ..utils import get_logger
from .base import Strategy
from .scoring import absolute_scores, divergence_factor, rank_scores

log = get_logger("qtp.brick")


def _new_state(buy_date: pd.Timestamp) -> dict:
    return {
        "buy_date": buy_date.date(),
        "t1_sold": False,
        "red_count": 1,
        "half_sold": False,
        "wait_open_check": False,   # 原版 wait_0933_check：半仓卖出后，次日开盘复核
        "restarted": False,
    }


class BrickStrategy(Strategy):
    def __init__(self, params: BrickParams, timing: Timing, heat_filter: SectorHeatFilter | None = None):
        self.p = params
        self.timing = timing
        self.heat_filter = heat_filter
        self.buy_list: list[str] = []
        self.trade_state: dict[str, dict] = {}
        self.trade_ok = True
        self.last_scores: pd.DataFrame | None = None     # 最近一次打分明细，方便排查/展示

    # ------------------------------------------------------------------ open
    def on_open(self, ctx) -> None:
        # 持仓已不存在（被动平仓等）的状态直接清理
        for sym in [s for s in self.trade_state if s not in ctx.positions]:
            del self.trade_state[sym]
        self._t1_sell(ctx)
        self._stop_loss(ctx)
        self._buy(ctx)

    def _exit_all(self, ctx, sym: str, reason: str) -> bool:
        ctx.sell(sym, None, reason)
        if sym not in ctx.positions:
            self.trade_state.pop(sym, None)
            return True
        return False

    def _t1_sell(self, ctx) -> None:
        """买入后的第一个交易日：按买入日涨幅减仓 1/2 或 1/3，并记录是否"弱启动"。"""
        p = self.p
        for sym in list(self.trade_state):
            st = self.trade_state[sym]
            if ctx.date.date() <= st["buy_date"] or st["t1_sold"]:
                continue
            h = ctx.history(sym, 1)                     # open 阶段：最近一根完整日线 = 买入日
            if h.empty:
                continue
            buy_day_pct = h["close"].iloc[-1] / h["pre_close"].iloc[-1] - 1
            st["is_weak_start"] = bool(buy_day_pct < p.weak_start_pct)
            frac = p.t1_strong_frac if buy_day_pct > p.t1_strong else p.t1_weak_frac if buy_day_pct > p.t1_weak else 0.0
            if frac > 0 and sym in ctx.positions:
                shares = int(ctx.positions[sym].closeable * frac / 100) * 100
                if shares > 0:
                    ctx.sell(sym, shares, f"T+1减仓(买入日涨{buy_day_pct:.1%})")
            st["t1_sold"] = True

    def _stop_loss(self, ctx) -> None:
        p = self.p
        for sym in list(self.trade_state):
            if sym not in ctx.positions:
                continue
            st = self.trade_state[sym]
            h = ctx.history(sym, 1)
            open_px = ctx.open_price(sym)
            if h.empty or open_px is None:
                continue
            y_h, y_l, y_c, y_pre = (float(h[c].iloc[-1]) for c in ("high", "low", "close", "pre_close"))
            cur_pct = open_px / y_c - 1

            if st["wait_open_check"]:
                if cur_pct < p.stop_open_pct:
                    self._exit_all(ctx, sym, "半仓后次日开盘走弱")
                else:
                    st.update(wait_open_check=False, restarted=True, red_count=1)
                continue

            if ctx.date.date() > st["buy_date"]:
                cost = ctx.positions[sym].avg_cost
                if (y_c < cost or (y_h - y_l) / y_pre < p.stop_range) and cur_pct < p.stop_open_pct:
                    self._exit_all(ctx, sym, "开盘止损")

    def _buy(self, ctx) -> None:
        p = self.p
        if not self.buy_list:
            return
        bought = 0
        for sym in self.buy_list:
            if bought >= p.max_positions or (p.max_holdings and len(ctx.positions) >= p.max_holdings):
                break
            if sym in ctx.positions or not ctx.is_tradable(sym):
                continue
            y_c, open_px = ctx.prev_close(sym), ctx.open_price(sym)
            if y_c is None or open_px is None or abs(open_px / y_c - 1) >= p.max_open_gap:
                continue
            safe_cash = ctx.cash * p.cash_buffer
            if safe_cash < p.min_cash_per_stock:
                bought += 1
                continue
            theo = safe_cash / (p.max_positions - bought)
            cash_for = min(safe_cash, p.max_cash_per_stock) if theo < p.min_cash_per_stock else min(theo, p.max_cash_per_stock)
            if ctx.buy_value(sym, cash_for, "砖型图绿翻红") > 0:
                self.trade_state[sym] = _new_state(ctx.date)
            bought += 1
        self.buy_list = []

    # ----------------------------------------------------------------- close
    def on_close(self, ctx) -> None:
        d: TimingDecision = self.timing.evaluate(ctx)
        self.trade_ok = d.trade_ok
        if d.liquidate:
            ctx.liquidate(d.reason)
            self.trade_state = {s: v for s, v in self.trade_state.items() if s in ctx.positions}
            self.buy_list = []
        self._weak_start_exit(ctx)
        self._brick_exit(ctx)

    def _weak_start_exit(self, ctx) -> None:
        """买入日涨幅<5%的弱启动股：只要砖型图不是红的就整仓走人。"""
        for sym in list(self.trade_state):
            st = self.trade_state[sym]
            if ctx.date.date() == st["buy_date"] or not st.get("is_weak_start"):
                continue
            pos = ctx.positions.get(sym)
            if pos is None or pos.closeable <= 0:
                continue
            if not brick_state(ctx.history(sym, self.p.exit_lookback)).is_red:
                self._exit_all(ctx, sym, "弱启动且红转绿")

    def _brick_exit(self, ctx) -> None:
        for sym in list(self.trade_state):
            st = self.trade_state[sym]
            if ctx.date.date() == st["buy_date"]:
                continue
            pos = ctx.positions.get(sym)
            if pos is None or pos.closeable <= 0:
                continue
            is_red = brick_state(ctx.history(sym, self.p.exit_lookback)).is_red
            half = int(pos.closeable * 0.5 / 100) * 100
            if is_red:
                st["red_count"] += 1
                if st["red_count"] == 4 and not st["half_sold"]:
                    ctx.sell(sym, half, "红砖第4根，减半")
                    st["half_sold"] = True
            elif st["restarted"] or st["half_sold"] or st["red_count"] >= 4:
                self._exit_all(ctx, sym, "红转绿，清仓")
            else:
                ctx.sell(sym, half, "红转绿，先减半")
                st["half_sold"] = True
                st["wait_open_check"] = True

    # ----------------------------------------------------------- after_close
    def after_close(self, ctx) -> None:
        self.buy_list = []
        self.last_scores = None
        if not self.trade_ok:
            log.debug("%s 择时风控：暂停选股，空仓避险", ctx.date.date())
            return

        p = self.p
        rows = []
        for sym in ctx.data.symbols:
            if not ctx.is_tradable(sym) or ctx.data.info["is_st"].get(sym, False):
                continue
            df = ctx.history(sym, p.select_lookback)
            if len(df) < p.min_history:
                continue
            if check_red_lines(df) is not None:
                continue
            bs = brick_state(df)
            if not (bs.is_red and bs.yest_green_len > 0 and bs.today_red_len >= bs.yest_green_len * p.brick_ratio_min):
                continue
            shares = ctx.data.info["circulating_shares"].get(sym)
            if not shares or shares <= 0:
                continue
            turnover = df["volume"].iloc[-10:].sum() / shares
            if turnover > p.turnover_cap_10d:
                continue
            today_pct = df["close"].iloc[-1] / df["close"].iloc[-2] - 1
            row = {"symbol": sym, "turnover_rate_10d": turnover, **absolute_scores(df)}
            row["divergence_factor"] = divergence_factor(today_pct, bs.today_red_len, bs.yest_green_len)
            rows.append(row)

        if not rows:
            log.info("%s 无标的通过红线与买点过滤", ctx.date.date())
            return

        cand = pd.DataFrame(rows).set_index("symbol")
        cand["pe"] = ctx.data.info["pe"].reindex(cand.index)
        cand["pb"] = ctx.data.info["pb"].reindex(cand.index)
        ranked = rank_scores(cand)
        self.last_scores = ranked
        names = list(ranked.index)
        if self.heat_filter is not None:
            names = self.heat_filter.apply(ctx, names)
        self.buy_list = names[: p.max_positions]
        log.info("%s 候选 %d 只，明日名单 %s", ctx.date.date(), len(ranked), self.buy_list)

    # ------------------------------------------------------------- persistence
    def get_state(self) -> dict:
        ts = {s: {**v, "buy_date": v["buy_date"].isoformat()} for s, v in self.trade_state.items()}
        return {"buy_list": self.buy_list, "trade_state": ts, "trade_ok": self.trade_ok, "timing": self.timing.get_state()}

    def set_state(self, state: dict) -> None:
        self.buy_list = list(state.get("buy_list", []))
        self.trade_ok = bool(state.get("trade_ok", True))
        self.trade_state = {s: {**v, "buy_date": date.fromisoformat(v["buy_date"])} for s, v in state.get("trade_state", {}).items()}
        self.timing.set_state(state.get("timing", {}))
