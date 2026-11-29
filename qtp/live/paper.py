"""纸面交易：每天收盘后用最新数据"向前推进"一次，状态落盘，并输出明日信号。

典型日常（每个交易日收盘后，例如 cron 16:30）：
    qtp download ...            # 更新 CSV（或你自己的数据脚本）
    qtp signal --config config/default.yaml

首次运行从数据最后一天开始建仓（空仓起步）；之后每次运行会补齐上次之后的所有新交易日。
真实下单：实现 qtp.broker.BrokerBase 的适配器，把 signals/*.json 里的 buy_list 在次日开盘执行，见 docs/live-trading.md。
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

import pandas as pd

from ..backtest.engine import Engine
from ..backtest.runner import make_broker
from ..config import Config
from ..data import MarketData, load_data
from ..strategy import BrickStrategy, build_strategy
from ..utils import get_logger

log = get_logger("qtp.paper")


class PaperTrader:
    def __init__(self, cfg: Config, state_dir: str | Path = "state", signal_dir: str | Path = "signals"):
        self.cfg = cfg
        self.state_path = Path(state_dir) / "paper_state.json"
        self.signal_dir = Path(signal_dir)

    def _load(self) -> Optional[dict]:
        if self.state_path.exists():
            return json.loads(self.state_path.read_text(encoding="utf-8"))
        return None

    def run(self, data: MarketData | None = None, start: Optional[str] = None) -> dict:
        data = data or load_data(self.cfg.data)
        broker = make_broker(self.cfg)
        strategy = build_strategy(self.cfg)
        engine = Engine(data, strategy, broker, self.cfg.backtest)

        state = self._load()
        if state:
            broker.load_state(state["broker"])
            strategy.set_state(state["strategy"])
            engine.equity_log = [{**e, "date": pd.Timestamp(e["date"])} for e in state.get("equity", [])]
            last = pd.Timestamp(state["last_date"])
            days = data.calendar[data.calendar > last]
        else:
            days = data.calendar[data.calendar >= pd.Timestamp(start)] if start else data.calendar[-1:]
        if len(days) == 0:
            log.info("没有新的交易日数据，状态不变。")
        for d in days:
            engine.step(d)

        last_date = engine.equity_log[-1]["date"] if engine.equity_log else None
        if last_date is not None:
            self._save(broker, strategy, engine, last_date)
        return self._signal(strategy, broker, last_date)

    def _save(self, broker, strategy, engine, last_date) -> None:
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        eq = [{**e, "date": str(e["date"].date())} for e in engine.equity_log]
        payload = {"last_date": str(last_date.date()), "broker": broker.to_state(), "strategy": strategy.get_state(), "equity": eq}
        self.state_path.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")

    def _signal(self, strategy, broker, last_date) -> dict:
        scores = None
        if isinstance(strategy, BrickStrategy) and strategy.last_scores is not None:
            cols = ["total_score", "turnover_rate_10d", "pe", "pb"]
            scores = strategy.last_scores[cols].head(10).round(4).reset_index().to_dict("records")
        sig = {
            "as_of": str(last_date.date()) if last_date is not None else None,
            "trade_ok": getattr(strategy, "trade_ok", True),
            "buy_list_next_open": getattr(strategy, "buy_list", []),
            "top_scores": scores,
            "cash": round(broker.cash, 2),
            "equity": round(broker.total_value, 2),
            "positions": [
                {"symbol": s, "amount": p.amount, "closeable": p.closeable, "avg_cost": round(p.avg_cost, 3), "last": p.last_price}
                for s, p in broker.positions.items()
            ],
            "trade_state": strategy.get_state().get("trade_state", {}),
        }
        if sig["as_of"]:
            self.signal_dir.mkdir(parents=True, exist_ok=True)
            (self.signal_dir / f"{sig['as_of']}.json").write_text(json.dumps(sig, ensure_ascii=False, indent=2), encoding="utf-8")
        return sig
