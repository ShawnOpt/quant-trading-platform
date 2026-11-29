"""用 akshare 下载 A 股真实数据并写成 CSV 布局（实验性）。

注意：本模块写于无外网环境，**未经联网实测**。akshare 的接口/列名偶有变动，
遇到报错请对照 akshare 文档调整 `_fetch_*` 函数——它们已被刻意写得很薄。
"""
from __future__ import annotations

from pathlib import Path
from typing import Optional

import pandas as pd

INDEX_MAP = {"000985.XSHG": "sh000985", "000300.XSHG": "sh000300"}
_RENAME = {"日期": "date", "开盘": "open", "收盘": "close", "最高": "high", "最低": "low", "成交量": "volume"}


def to_symbol(code: str) -> str:
    """'600000' -> '600000.XSHG'；沪市 6/9 开头，其余视为深市。"""
    return f"{code}.XSHG" if code.startswith(("6", "9")) else f"{code}.XSHE"


def _fetch_stock(ak, code: str, start: str, end: str) -> pd.DataFrame:
    df = ak.stock_zh_a_hist(symbol=code, period="daily", start_date=start, end_date=end, adjust="qfq")
    df = df.rename(columns=_RENAME)[["date", "open", "high", "low", "close", "volume"]]
    df["volume"] = df["volume"] * 100          # 手 -> 股
    df["date"] = pd.to_datetime(df["date"])
    return df


def _fetch_index(ak, code: str) -> pd.DataFrame:
    df = ak.stock_zh_index_daily(symbol=INDEX_MAP[code])
    df["date"] = pd.to_datetime(df["date"])
    return df[["date", "open", "high", "low", "close", "volume"]]


def download(out_dir: str | Path, start: str = "20220101", end: str = "20261231", limit: Optional[int] = None) -> None:
    try:
        import akshare as ak
    except ImportError as e:  # pragma: no cover
        raise SystemExit("需要先安装 akshare：pip install akshare") from e

    out = Path(out_dir)
    (out / "stocks").mkdir(parents=True, exist_ok=True)
    (out / "index").mkdir(parents=True, exist_ok=True)

    for code in INDEX_MAP:
        _fetch_index(ak, code).to_csv(out / "index" / f"{code}.csv", index=False)
        print(f"指数 {code} ok")

    spot = ak.stock_zh_a_spot_em()
    spot = spot[~spot["代码"].str.startswith(("4", "8", "9"))]          # 剔除北交所
    if limit:
        spot = spot.head(limit)
    price = pd.to_numeric(spot["最新价"], errors="coerce")
    info = pd.DataFrame(
        {
            "symbol": spot["代码"].map(to_symbol),
            "name": spot["名称"],
            "industry": "",
            "is_st": spot["名称"].str.contains("ST|退", regex=True),
            "circulating_shares": pd.to_numeric(spot["流通市值"], errors="coerce") / price,
            "pe": pd.to_numeric(spot["市盈率-动态"], errors="coerce"),
            "pb": pd.to_numeric(spot["市净率"], errors="coerce"),
        }
    )

    # 行业（东方财富行业板块，非申万口径）；失败则保留空串，行业类择时自动失效
    try:
        names = ak.stock_board_industry_name_em()["板块名称"].tolist()
        mapping = {}
        for n in names:
            cons = ak.stock_board_industry_cons_em(symbol=n)
            for c in cons["代码"]:
                mapping[to_symbol(c)] = n
        info["industry"] = info["symbol"].map(mapping).fillna("")
    except Exception as e:  # noqa: BLE001
        print(f"行业数据获取失败（已跳过）：{e}")

    ok = []
    for i, row in info.iterrows():
        code = row["symbol"].split(".")[0]
        try:
            _fetch_stock(ak, code, start, end).to_csv(out / "stocks" / f"{row['symbol']}.csv", index=False)
            ok.append(row["symbol"])
        except Exception as e:  # noqa: BLE001
            print(f"{row['symbol']} 失败：{e}")
    info[info["symbol"].isin(ok)].to_csv(out / "info.csv", index=False)
    print(f"完成：{len(ok)} 只股票 -> {out}")
