"""One logging setup for all scripts: messages to the console and to experiments/logs/<run>.log."""
from __future__ import annotations

import logging
from pathlib import Path


def setup_logging(log_dir: str | Path, run_name: str, level: int = logging.INFO) -> logging.Logger:
    Path(log_dir).mkdir(parents=True, exist_ok=True)
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    logger = logging.getLogger("edumind_research")
    logger.setLevel(level)
    logger.handlers.clear()
    for handler in (logging.StreamHandler(), logging.FileHandler(Path(log_dir) / f"{run_name}.log", encoding="utf-8")):
        handler.setFormatter(fmt)
        logger.addHandler(handler)
    return logger
