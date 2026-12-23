"""Configuration: YAML files in research/config, merged over base.yaml, with every run's resolved copy saved."""
from __future__ import annotations

import copy
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml

RESEARCH_ROOT = Path(__file__).resolve().parents[2]
CONFIG_DIR = RESEARCH_ROOT / "config"


def _merge(base: dict, override: dict) -> dict:
    out = copy.deepcopy(base)
    for key, value in (override or {}).items():
        out[key] = _merge(out[key], value) if isinstance(value, dict) and isinstance(out.get(key), dict) else copy.deepcopy(value)
    return out


def load_config(name: str | Path | None = None) -> dict[str, Any]:
    """base.yaml, overridden by the named file (a file name in config/ or a path)."""
    base = yaml.safe_load((CONFIG_DIR / "base.yaml").read_text(encoding="utf-8")) or {}
    if name is None:
        return base
    path = Path(name)
    if not path.is_absolute() and not path.exists():
        path = CONFIG_DIR / path
    return _merge(base, yaml.safe_load(path.read_text(encoding="utf-8")) or {})


def path(config: dict, key: str) -> Path:
    """An absolute path from config['paths'][key]."""
    return (RESEARCH_ROOT / config["paths"][key]).resolve()


def save_resolved_config(config: dict, run_name: str) -> Path:
    """Write the exact configuration a run used next to its results, as JSON."""
    out_dir = path(config, "experiments") / "configs"
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    target = out_dir / f"{run_name}_{stamp}.json"
    target.write_text(json.dumps(config, indent=2, sort_keys=True, default=str), encoding="utf-8")
    return target
