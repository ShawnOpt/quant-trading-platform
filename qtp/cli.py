"""命令行入口：python -m qtp.cli <backtest|signal|demo|download|export-demo> ..."""
from __future__ import annotations

import argparse
import json
import logging
import sys

from . import __version__
from .backtest import format_metrics, run_backtest, write_report
from .config import load_config
from .utils import set_level


def _cmd_backtest(a) -> int:
    cfg = load_config(a.config)
    if a.start:
        cfg.backtest.start = a.start
    if a.end:
        cfg.backtest.end = a.end
    result, _ = run_backtest(cfg)
    print("\n" + format_metrics(result.metrics))
    out = write_report(result, a.out or cfg.output.dir, title=f"qtp backtest ({cfg.strategy.name})")
    print(f"\n报告已写入 {out}/")
    return 0


def _cmd_signal(a) -> int:
    from .live import PaperTrader

    cfg = load_config(a.config)
    sig = PaperTrader(cfg, a.state_dir, a.signal_dir).run(start=a.start)
    print(json.dumps(sig, ensure_ascii=False, indent=2))
    return 0


def _cmd_download(a) -> int:
    from .data.akshare_fetch import download

    download(a.out, a.start, a.end, a.limit)
    return 0


def _cmd_export_demo(a) -> int:
    from .data import generate_synthetic, save_csv

    save_csv(generate_synthetic(a.stocks, a.days, a.seed), a.out)
    print(f"合成数据已导出到 {a.out}（用于演示 csv 数据源的目录布局）")
    return 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="qtp", description="A股量化自动交易平台")
    p.add_argument("--version", action="version", version=__version__)
    p.add_argument("-v", "--verbose", action="store_true", help="输出调试日志（含涨跌停/停牌拒单）")
    sub = p.add_subparsers(dest="cmd", required=True)

    b = sub.add_parser("backtest", help="运行回测并生成报告")
    b.add_argument("--config", default="config/default.yaml")
    b.add_argument("--start")
    b.add_argument("--end")
    b.add_argument("--out", help="报告目录（默认取配置 output.dir）")
    b.set_defaults(fn=_cmd_backtest)

    s = sub.add_parser("signal", help="纸面交易：推进到最新交易日并输出明日信号")
    s.add_argument("--config", default="config/default.yaml")
    s.add_argument("--start", help="首次运行的起始日；默认从数据最后一天空仓起步")
    s.add_argument("--state-dir", default="state")
    s.add_argument("--signal-dir", default="signals")
    s.set_defaults(fn=_cmd_signal)

    d = sub.add_parser("download", help="用 akshare 下载真实数据到 CSV（实验性）")
    d.add_argument("--out", default="data/csv")
    d.add_argument("--start", default="20220101")
    d.add_argument("--end", default="20261231")
    d.add_argument("--limit", type=int, help="只下载前 N 只，用于试跑")
    d.set_defaults(fn=_cmd_download)

    e = sub.add_parser("export-demo", help="把合成数据导出为 CSV 布局，便于了解数据格式")
    e.add_argument("--out", default="data/demo_csv")
    e.add_argument("--stocks", type=int, default=60)
    e.add_argument("--days", type=int, default=400)
    e.add_argument("--seed", type=int, default=7)
    e.set_defaults(fn=_cmd_export_demo)

    args = p.parse_args(argv)
    set_level(logging.DEBUG if args.verbose else logging.INFO)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
