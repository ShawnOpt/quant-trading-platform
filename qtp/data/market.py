"""行情容器：按日期做"无未来函数"的切片访问。

数据约定
--------
bars[symbol]       DataFrame，索引为交易日(DatetimeIndex)，列 open/high/low/close/volume
index_bars[code]   同上（指数）
info               DataFrame，索引为 symbol，列：
                   name, industry, is_st, circulating_shares(股), pe, pb
                   这是一份**静态快照**：回测中基本面不随时间变化（见 docs/data.md 的局限说明）。

停牌 = 当日没有这一行。加载时会补充 pre_close / high_limit / low_limit 三列。
"""
from __future__ import annotations

from typing import Optional

import numpy as np
import pandas as pd

OHLCV = ["open", "high", "low", "close", "volume"]


def limit_ratio(symbol: str, is_st: bool = False) -> float:
    """涨跌停幅度：ST 5%，创业板/科创板 20%，其余 10%。"""
    code = symbol.split(".")[0]
    if is_st:
        return 0.05
    if code.startswith(("300", "301", "688")):
        return 0.20
    return 0.10


def _prepare(df: pd.DataFrame, ratio: float) -> pd.DataFrame:
    df = df.sort_index()
    df = df[~df.index.duplicated(keep="last")].copy()
    if "pre_close" not in df.columns:
        df["pre_close"] = df["close"].shift(1)
        df.iloc[0, df.columns.get_loc("pre_close")] = df["open"].iloc[0]
    df["high_limit"] = (df["pre_close"] * (1 + ratio)).round(2)
    df["low_limit"] = (df["pre_close"] * (1 - ratio)).round(2)
    return df


class MarketData:
    def __init__(
        self,
        bars: dict[str, pd.DataFrame],
        index_bars: dict[str, pd.DataFrame],
        info: pd.DataFrame,
    ):
        self.info = info.copy()
        for col, default in (("name", ""), ("industry", ""), ("is_st", False)):
            if col not in self.info.columns:
                self.info[col] = default
        self.bars: dict[str, pd.DataFrame] = {}
        for sym, df in bars.items():
            if df is None or df.empty:
                continue
            is_st = bool(self.info["is_st"].get(sym, False))
            self.bars[sym] = _prepare(df, limit_ratio(sym, is_st))
        self.index_bars = {code: _prepare(df, 0.10) for code, df in index_bars.items()}
        self.symbols = sorted(self.bars)
        self._industry = self.info["industry"].to_dict()

        if not self.index_bars:
            raise ValueError("至少需要一个指数（用于生成交易日历和基准）")
        cal = None
        for df in self.index_bars.values():
            cal = df.index if cal is None else cal.union(df.index)
        self.calendar: pd.DatetimeIndex = cal.sort_values()

    # ---- 单只证券 -------------------------------------------------------
    def _end(self, df: pd.DataFrame, date: pd.Timestamp, include_today: bool) -> int:
        return int(df.index.searchsorted(date, side="right" if include_today else "left"))

    def has_bar(self, symbol: str, date: pd.Timestamp) -> bool:
        df = self.bars.get(symbol)
        if df is None:
            return False
        i = int(df.index.searchsorted(date, side="left"))
        return i < len(df) and df.index[i] == date

    def bar(self, symbol: str, date: pd.Timestamp) -> Optional[pd.Series]:
        df = self.bars.get(symbol)
        if df is None:
            return None
        i = int(df.index.searchsorted(date, side="left"))
        if i < len(df) and df.index[i] == date:
            return df.iloc[i]
        return None

    def history(self, symbol: str, date: pd.Timestamp, n: int, include_today: bool) -> pd.DataFrame:
        """截止 date 的最近 n 根日线。include_today=False 时不含 date 当天（盘前/开盘阶段使用）。"""
        df = self.bars[symbol]
        end = self._end(df, date, include_today)
        return df.iloc[max(0, end - n):end]

    def last_close(self, symbol: str, date: pd.Timestamp) -> Optional[float]:
        df = self.bars.get(symbol)
        if df is None:
            return None
        end = self._end(df, date, True)
        return float(df["close"].iloc[end - 1]) if end > 0 else None

    # ---- 指数 -----------------------------------------------------------
    def index_return(self, code: str, date: pd.Timestamp, back: int = 0) -> float:
        """指数当日涨跌幅（back=1 为前一交易日）。取不到返回 0.0。"""
        df = self.index_bars.get(code)
        if df is None:
            return 0.0
        end = self._end(df, date, True) - back
        if end <= 0:
            return 0.0
        row = df.iloc[end - 1]
        return float(row["close"] / row["pre_close"] - 1)

    # ---- 基本面 ---------------------------------------------------------
    def industry(self, symbol: str) -> str:
        return self._industry.get(symbol, "") or ""

    def industries(self) -> dict[str, list[str]]:
        out: dict[str, list[str]] = {}
        for sym in self.symbols:
            ind = self.industry(sym)
            if ind:
                out.setdefault(ind, []).append(sym)
        return out

    def closes_window(self, symbol: str, date: pd.Timestamp, n: int, include_today: bool = True) -> Optional[np.ndarray]:
        h = self.history(symbol, date, n, include_today)
        return h["close"].to_numpy() if len(h) == n else None
