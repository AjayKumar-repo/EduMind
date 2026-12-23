"""Seeds, environment capture and file checksums, so that every result can be traced to the code, data and machine that made it."""
from __future__ import annotations

import hashlib
import importlib.metadata
import json
import os
import platform
import random
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable

PACKAGES = ("numpy", "scipy", "scikit-learn", "pyyaml", "torch", "sentence-transformers", "chromadb", "pandas", "pyarrow", "statsmodels", "matplotlib", "pytest")


def set_seed(seed: int) -> None:
    """Seed Python, NumPy and (if installed) PyTorch."""
    random.seed(seed)
    os.environ["PYTHONHASHSEED"] = str(seed)
    try:
        import numpy as np
        np.random.seed(seed)
    except ImportError:
        pass
    try:
        import torch
        torch.manual_seed(seed)
    except ImportError:
        pass


def sha256_file(file: str | Path, chunk: int = 1 << 20) -> str:
    digest = hashlib.sha256()
    with open(file, "rb") as handle:
        for block in iter(lambda: handle.read(chunk), b""):
            digest.update(block)
    return digest.hexdigest()


def checksum_manifest(files: Iterable[str | Path]) -> dict[str, dict]:
    return {str(f): {"sha256": sha256_file(f), "bytes": Path(f).stat().st_size} for f in files}


def _run(cmd: list[str]) -> str | None:
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=20, check=True).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return None


def package_versions(names: Iterable[str] = PACKAGES) -> dict[str, str | None]:
    out = {}
    for name in names:
        try:
            out[name] = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            out[name] = None   # recorded as missing, never guessed
    return out


def environment_record(repo_root: str | Path) -> dict:
    """What machine and software produced a result. Missing tools are recorded as null."""
    gpu = _run(["nvidia-smi", "--query-gpu=name,memory.total,driver_version", "--format=csv,noheader"])
    return {
        "recorded_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "processor": platform.processor(),
        "gpu": gpu,
        "ollama": _run(["ollama", "--version"]),
        "git_commit": _run(["git", "-C", str(repo_root), "rev-parse", "HEAD"]),
        "git_dirty": bool(_run(["git", "-C", str(repo_root), "status", "--porcelain"])),
        "packages": package_versions(),
    }


def write_environment(repo_root: str | Path, target: str | Path) -> dict:
    record = environment_record(repo_root)
    Path(target).parent.mkdir(parents=True, exist_ok=True)
    Path(target).write_text(json.dumps(record, indent=2), encoding="utf-8")
    return record
