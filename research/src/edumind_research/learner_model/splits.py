"""Learner splits (setting A) and within-learner warm-up / scored parts (setting B)."""
from __future__ import annotations

import hashlib
import json

import numpy as np
import pandas as pd


def learner_split(users, seed: int, fractions=(0.70, 0.15, 0.15)) -> dict:
    """Shuffle the distinct learners with `seed` and cut them into train / validation / test. No learner is in two parts."""
    if abs(sum(fractions) - 1) > 1e-9:
        raise ValueError("fractions must sum to 1")
    keys = sorted(set(users), key=str)
    order = np.random.default_rng(seed).permutation(len(keys))
    shuffled = [keys[i] for i in order]
    n_train = int(round(fractions[0] * len(keys)))
    n_val = int(round(fractions[1] * len(keys)))
    return {"seed": seed, "fractions": list(fractions),
            "train": shuffled[:n_train], "validation": shuffled[n_train:n_train + n_val], "test": shuffled[n_train + n_val:]}


def split_hash(split: dict) -> str:
    payload = json.dumps({k: [str(u) for u in split[k]] for k in ("train", "validation", "test")}, sort_keys=True)
    return hashlib.sha256(payload.encode()).hexdigest()


def future_mask(df: pd.DataFrame, warmup_fraction: float = 0.70) -> np.ndarray:
    """True for answers that are scored in setting B: those after the first `warmup_fraction` of each learner's answers.
    Needs the `position` and `learner_answers` columns from prediction.sort_interactions."""
    cut = np.floor(df["learner_answers"].to_numpy() * warmup_fraction)
    return df["position"].to_numpy() >= cut
