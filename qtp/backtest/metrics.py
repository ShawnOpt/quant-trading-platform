from __future__ import annotations

import numpy as np
import pandas as pd

TRADING_DAYS = 252


def compute_metrics(equity: pd.Series, trades: pd.DataFrame, benchmark: pd.Series | None = None, rf: float = 0.02) -> dict:
    """equity：按日净值（元）；trades：Trade.to_dict() 组成的表；benchmark：同索引的基准点位。"""
    equity = equity.dropna()
    if len(equity) < 2:
        return {}
    rets = equity.pct_change().dropna()
    total = equity.iloc[-1] / equity.iloc[0] - 1
    years = len(rets) / TRADING_DAYS
    cagr = (1 + total) ** (1 / years) - 1 if years > 0 and total > -1 else float("nan")
    vol = rets.std() * np.sqrt(TRADING_DAYS)
    sharpe = (rets.mean() * TRADING_DAYS - rf) / vol if vol > 0 else float("nan")
    dd = equity / equity.cummax() - 1
    mdd = dd.min()

    out = {
        "start": str(equity.index[0].date()),
        "end": str(equity.index[-1].date()),
        "days": len(equity),
        "total_return": float(total),
        "cagr": float(cagr),
        "annual_vol": float(vol),
        "sharpe": float(sharpe),
        "max_drawdown": float(mdd),
        "calmar": float(cagr / abs(mdd)) if mdd < 0 and not np.isnan(cagr) else float("nan"),
    }

    sells = trades[trades["side"] == "sell"] if len(trades) else trades
    if len(sells):
        wins, losses = sells[sells["pnl"] > 0]["pnl"], sells[sells["pnl"] <= 0]["pnl"]
        out.update(
            n_trades=int(len(trades)),
            n_round_trips=int(len(sells)),
            win_rate=float(len(wins) / len(sells)),
            profit_factor=float(wins.sum() / abs(losses.sum())) if losses.sum() < 0 else float("inf"),
            total_fees=float(trades["commission"].sum() + trades["tax"].sum()),
        )
    else:
        out.update(n_trades=int(len(trades)), n_round_trips=0)

    if benchmark is not None and len(benchmark.dropna()) > 1:
        b = benchmark.reindex(equity.index).ffill().dropna()
        out["benchmark_return"] = float(b.iloc[-1] / b.iloc[0] - 1)
        out["excess_return"] = float(total - out["benchmark_return"])
    return out


def format_metrics(m: dict) -> str:
    if not m:
        return "（数据不足，无法计算指标）"
    pct = lambda k: f"{m[k]:.2%}" if k in m and m[k] == m[k] else "n/a"
    num = lambda k: f"{m[k]:.2f}" if k in m and m[k] == m[k] else "n/a"
    lines = [
        f"区间            {m['start']} ~ {m['end']}（{m['days']} 个交易日）",
        f"总收益          {pct('total_return')}",
        f"年化收益        {pct('cagr')}",
        f"年化波动        {pct('annual_vol')}",
        f"夏普            {num('sharpe')}",
        f"最大回撤        {pct('max_drawdown')}",
        f"卡玛            {num('calmar')}",
        f"成交笔数        {m.get('n_trades', 0)}（卖出 {m.get('n_round_trips', 0)} 笔）",
    ]
    if "win_rate" in m:
        lines += [f"胜率            {pct('win_rate')}", f"盈亏比(总盈/总亏) {num('profit_factor')}", f"总费用          {m['total_fees']:.0f} 元"]
    if "benchmark_return" in m:
        lines += [f"基准收益        {pct('benchmark_return')}", f"超额收益        {pct('excess_return')}"]
    return "\n".join(lines)
