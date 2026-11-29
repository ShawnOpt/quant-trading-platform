"""CSV 数据提供者。目录约定：

    <dir>/stocks/<symbol>.csv   date,open,high,low,close,volume      （symbol 形如 600000.XSHG）
    <dir>/index/<code>.csv      date,open,high,low,close,volume
    <dir>/info.csv              symbol,name,industry,is_st,circulating_shares,pe,pb

`qtp download`（需要 akshare）会按这个布局写文件；你也可以用任何来源自行生成。
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd

from .market import MarketData

COLS = ["open", "high", "low", "close", "volume"]


def _read_bars(path: Path) -> pd.DataFrame:
    df = pd.read_csv(path, parse_dates=["date"]).set_index("date")
    missing = set(COLS) - set(df.columns)
    if missing:
        raise ValueError(f"{path} 缺少列: {sorted(missing)}")
    cols = COLS + (["pre_close"] if "pre_close" in df.columns else [])
    return df[cols].dropna(subset=["close"])


def load_csv(root: str | Path) -> MarketData:
    root = Path(root)
    if not (root / "info.csv").exists():
        raise FileNotFoundError(f"{root}/info.csv 不存在。可先运行 `qtp demo` 查看合成数据，或 `qtp download` 下载真实数据。")
    info = pd.read_csv(root / "info.csv", dtype={"symbol": str}).set_index("symbol")
    bars = {p.stem: _read_bars(p) for p in sorted((root / "stocks").glob("*.csv"))}
    index_bars = {p.stem: _read_bars(p) for p in sorted((root / "index").glob("*.csv"))}
    info = info.loc[info.index.intersection(bars.keys())]
    return MarketData(bars, index_bars, info)


def save_csv(data: MarketData, root: str | Path) -> None:
    """把一个 MarketData 写成上述布局（用于导出合成数据或缓存）。"""
    root = Path(root)
    (root / "stocks").mkdir(parents=True, exist_ok=True)
    (root / "index").mkdir(parents=True, exist_ok=True)
    keep = COLS + ["pre_close"]
    for sym, df in data.bars.items():
        df[keep].rename_axis("date").to_csv(root / "stocks" / f"{sym}.csv")
    for code, df in data.index_bars.items():
        df[keep].rename_axis("date").to_csv(root / "index" / f"{code}.csv")
    data.info.rename_axis("symbol").to_csv(root / "info.csv")
