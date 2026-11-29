from __future__ import annotations

import logging
import sys


def get_logger(name: str = "qtp", level: int = logging.INFO) -> logging.Logger:
    logger = logging.getLogger(name)
    root = logging.getLogger("qtp")
    if not root.handlers:
        h = logging.StreamHandler(sys.stdout)
        h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s", "%H:%M:%S"))
        root.addHandler(h)
        root.setLevel(level)
    return logger


def set_level(level: int) -> None:
    get_logger()
    logging.getLogger("qtp").setLevel(level)
