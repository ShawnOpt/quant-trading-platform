"""配置：YAML -> dataclass。未知字段直接报错，避免拼写错误被静默忽略。"""
from __future__ import annotations

import dataclasses
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

import yaml


@dataclass
class SyntheticConfig:
    n_stocks: int = 150
    n_days: int = 700
    seed: int = 42
    start: str = "2023-01-03"


@dataclass
class DataConfig:
    provider: str = "synthetic"
    csv_dir: str = "data/csv"
    synthetic: SyntheticConfig = field(default_factory=SyntheticConfig)


@dataclass
class BacktestConfig:
    start: Optional[str] = None
    end: Optional[str] = None
    initial_cash: float = 100_000
    commission: float = 0.0003
    min_commission: float = 5.0
    stamp_tax: float = 0.001
    slippage: float = 0.001
    benchmark: str = "000300.XSHG"


@dataclass
class BrickParams:
    max_positions: int = 2         # 每个交易日最多新开几只
    max_holdings: int = 0          # 总持仓上限；0 = 不限（与原版一致，原版只限制每日新开数量）
    max_cash_per_stock: float = 50_000
    min_cash_per_stock: float = 20_000
    cash_buffer: float = 0.99
    max_open_gap: float = 0.03
    turnover_cap_10d: float = 0.70
    brick_ratio_min: float = 0.66
    min_history: int = 60
    select_lookback: int = 120
    exit_lookback: int = 100
    t1_strong: float = 0.07        # 买入日涨幅 > 7%：次日减 1/2
    t1_strong_frac: float = 0.5
    t1_weak: float = 0.05          # 买入日涨幅 > 5%：次日减 1/3
    t1_weak_frac: float = 0.3333
    weak_start_pct: float = 0.05   # 买入日涨幅 < 5% 视为弱启动
    stop_open_pct: float = 0.005   # 止损检查：开盘涨幅 < 0.5%
    stop_range: float = 0.015      # 昨日振幅 < 1.5% 视为缩量横盘


@dataclass
class StrategyConfig:
    name: str = "brick"
    params: BrickParams = field(default_factory=BrickParams)


@dataclass
class MarketPctConfig:
    enabled: bool = True
    index: str = "000985.XSHG"
    panic: float = -0.023
    restart: float = 0.04


@dataclass
class SectorBreadthConfig:
    enabled: bool = False
    defensive: list = field(default_factory=lambda: ["银行", "煤炭", "采掘", "钢铁"])
    action: str = "block"          # block | liquidate


@dataclass
class SectorHeatConfig:
    enabled: bool = False
    lookback: int = 20
    top_n: int = 3
    bottom_n: int = 3


@dataclass
class TimingConfig:
    market_pct: MarketPctConfig = field(default_factory=MarketPctConfig)
    sector_breadth: SectorBreadthConfig = field(default_factory=SectorBreadthConfig)
    sector_heat: SectorHeatConfig = field(default_factory=SectorHeatConfig)


@dataclass
class OutputConfig:
    dir: str = "output"


@dataclass
class Config:
    data: DataConfig = field(default_factory=DataConfig)
    backtest: BacktestConfig = field(default_factory=BacktestConfig)
    strategy: StrategyConfig = field(default_factory=StrategyConfig)
    timing: TimingConfig = field(default_factory=TimingConfig)
    output: OutputConfig = field(default_factory=OutputConfig)


def _build(cls, raw: Any, path: str = ""):
    if raw is None:
        return cls()
    if not isinstance(raw, dict):
        raise ValueError(f"配置项 {path or cls.__name__} 应为字典，实际为 {type(raw).__name__}")
    known = {f.name: f for f in dataclasses.fields(cls)}
    unknown = set(raw) - set(known)
    if unknown:
        raise ValueError(f"配置项 {path or cls.__name__} 含未知字段: {sorted(unknown)}")
    kwargs = {}
    for name, value in raw.items():
        ftype = known[name].type
        # dataclass 注解在 `from __future__ import annotations` 下是字符串，按名字解析
        nested = globals().get(ftype) if isinstance(ftype, str) else None
        if dataclasses.is_dataclass(nested):
            kwargs[name] = _build(nested, value, f"{path}.{name}" if path else name)
        else:
            kwargs[name] = value
    return cls(**kwargs)


def load_config(path: Optional[str | Path] = None) -> Config:
    """读取 YAML 配置；path 为 None 时返回全默认配置。"""
    if path is None:
        return Config()
    with open(path, "r", encoding="utf-8") as fh:
        raw = yaml.safe_load(fh) or {}
    return _build(Config, raw)
