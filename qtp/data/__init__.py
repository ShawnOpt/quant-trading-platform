from __future__ import annotations

from ..config import DataConfig
from .csv_provider import load_csv, save_csv
from .market import MarketData, limit_ratio
from .synthetic import generate_synthetic


def load_data(cfg: DataConfig) -> MarketData:
    if cfg.provider == "synthetic":
        s = cfg.synthetic
        return generate_synthetic(s.n_stocks, s.n_days, s.seed, s.start)
    if cfg.provider == "csv":
        return load_csv(cfg.csv_dir)
    raise ValueError(f"未知数据源: {cfg.provider}（可选 synthetic | csv）")


__all__ = ["MarketData", "limit_ratio", "load_data", "load_csv", "save_csv", "generate_synthetic"]
