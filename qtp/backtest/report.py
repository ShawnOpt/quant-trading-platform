"""把回测结果写到目录：summary.json / equity.csv / trades.csv / report.md / equity.png(需 matplotlib)。"""
from __future__ import annotations

import json
from pathlib import Path

from .engine import BacktestResult
from .metrics import format_metrics


def _plot(result: BacktestResult, path: Path) -> bool:
    try:
        import matplotlib

        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        return False

    eq = result.equity["equity"]
    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(10, 6), sharex=True, gridspec_kw={"height_ratios": [3, 1]})
    ax1.plot(eq.index, eq / eq.iloc[0], label="Strategy", lw=1.5)
    if result.benchmark is not None and result.benchmark.notna().any():
        b = result.benchmark.dropna()
        ax1.plot(b.index, b / b.iloc[0], label="Benchmark", lw=1, alpha=0.8)
    ax1.set_ylabel("NAV")
    ax1.legend()
    ax1.grid(alpha=0.3)
    dd = eq / eq.cummax() - 1
    ax2.fill_between(dd.index, dd, 0, color="tab:red", alpha=0.4)
    ax2.set_ylabel("Drawdown")
    ax2.grid(alpha=0.3)
    fig.tight_layout()
    fig.savefig(path, dpi=120)
    plt.close(fig)
    return True


def write_report(result: BacktestResult, out_dir: str | Path, title: str = "Backtest") -> Path:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    (out / "summary.json").write_text(json.dumps(result.metrics, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    result.equity.to_csv(out / "equity.csv")
    result.trades.to_csv(out / "trades.csv", index=False)
    has_png = _plot(result, out / "equity.png") if len(result.equity) else False

    md = [f"# {title}", "", "```", format_metrics(result.metrics), "```", ""]
    if has_png:
        md += ["![equity](equity.png)", ""]
    md += ["> 若数据源为 synthetic（合成数据），以上数字仅证明流程可运行，没有任何业绩参考意义。", ""]
    (out / "report.md").write_text("\n".join(md), encoding="utf-8")
    return out
