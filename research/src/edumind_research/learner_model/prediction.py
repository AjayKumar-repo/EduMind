"""Running models over interactions, probability metrics, and learner-level bootstrap intervals.

Every model predicts each answer before updating on it (see the models). run_model saves the prediction next to the
row with its position in the learner's sequence, so metrics can always be recomputed from saved predictions.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.metrics import balanced_accuracy_score, f1_score, roc_auc_score

REQUIRED = ("user_id", "skill_id", "item_id", "order", "correct")


def sort_interactions(df: pd.DataFrame) -> pd.DataFrame:
    missing = [c for c in REQUIRED if c not in df.columns]
    if missing:
        raise ValueError(f"missing columns: {missing}")
    out = df.sort_values(["user_id", "order"], kind="mergesort").reset_index(drop=True)
    out["position"] = out.groupby("user_id").cumcount()          # 0-based index within the learner's answers
    out["learner_answers"] = out.groupby("user_id")["order"].transform("size")
    return out


def run_model(model, df: pd.DataFrame, observed: str = "correct", confidence: str | None = None) -> pd.DataFrame:
    p = model.predict(df, observed=observed, confidence=confidence)
    if len(p) != len(df) or not np.all((p > 0) & (p < 1)) or not np.all(np.isfinite(p)):
        raise ValueError(f"{model.name}: invalid probabilities")
    out = df[["user_id", "skill_id", "item_id", "order", "position", "correct"]].copy()
    if observed != "correct":
        out["observed"] = df[observed].to_numpy()
    out["model"], out["p_correct"] = model.name, p
    return out


def ece(y, p, bins: int = 10) -> float:
    """Expected calibration error with equal-width bins."""
    y, p = np.asarray(y, float), np.asarray(p, float)
    idx = np.minimum((p * bins).astype(int), bins - 1)
    total = 0.0
    for b in range(bins):
        m = idx == b
        if m.any():
            total += m.sum() / len(p) * abs(y[m].mean() - p[m].mean())
    return float(total)


def reliability(y, p, bins: int = 10) -> list[dict]:
    y, p = np.asarray(y, float), np.asarray(p, float)
    idx = np.minimum((p * bins).astype(int), bins - 1)
    return [{"bin": b, "n": int((idx == b).sum()), "mean_p": float(p[idx == b].mean()), "observed": float(y[idx == b].mean())}
            for b in range(bins) if (idx == b).any()]


def probability_metrics(y, p, threshold: float = 0.5) -> dict:
    y, p = np.asarray(y, int), np.clip(np.asarray(p, float), 1e-6, 1 - 1e-6)
    pred = (p >= threshold).astype(int)
    both = len(set(y)) > 1
    return {
        "n": int(len(y)),
        "positive_rate": float(y.mean()),
        "auc": float(roc_auc_score(y, p)) if both else float("nan"),
        "log_loss": float(-np.mean(y * np.log(p) + (1 - y) * np.log(1 - p))),
        "brier": float(np.mean((p - y) ** 2)),
        "rmse": float(np.sqrt(np.mean((p - y) ** 2))),
        "ece": ece(y, p),
        "accuracy": float((pred == y).mean()),
        "balanced_accuracy": float(balanced_accuracy_score(y, pred)) if both else float("nan"),
        "macro_f1": float(f1_score(y, pred, average="macro", labels=[0, 1], zero_division=0)),
    }


def _metric(y, p, metric: str) -> float:
    if metric == "auc":
        return float(roc_auc_score(y, p)) if 0 < y.sum() < len(y) else float("nan")
    return probability_metrics(y, p)[metric]


def learner_bootstrap(y, p, users, metric: str = "auc", replicates: int = 2000, seed: int = 42, confidence: float = 0.95) -> dict:
    """Percentile interval from resampling whole learners (their answers are not independent)."""
    y, p, users = np.asarray(y, int), np.asarray(p, float), np.asarray(users)
    keys, inv = np.unique(users, return_inverse=True)
    rows = [np.flatnonzero(inv == g) for g in range(len(keys))]
    rng = np.random.default_rng(seed)
    scores = []
    for _ in range(replicates):
        pick = np.concatenate([rows[g] for g in rng.integers(0, len(keys), len(keys))])
        scores.append(_metric(y[pick], p[pick], metric))
    alpha = (1 - confidence) / 2
    return {"metric": metric, "low": float(np.nanquantile(scores, alpha)), "high": float(np.nanquantile(scores, 1 - alpha)),
            "learners": len(keys), "replicates": replicates}


def paired_learner_bootstrap(y, p_a, p_b, users, metric: str = "auc", replicates: int = 2000, seed: int = 42) -> dict:
    """Difference metric(b) - metric(a) on the same resampled learners; two-sided p from the share crossing 0."""
    y, p_a, p_b, users = np.asarray(y, int), np.asarray(p_a, float), np.asarray(p_b, float), np.asarray(users)
    keys, inv = np.unique(users, return_inverse=True)
    rows = [np.flatnonzero(inv == g) for g in range(len(keys))]
    rng = np.random.default_rng(seed)
    diffs = []
    for _ in range(replicates):
        pick = np.concatenate([rows[g] for g in rng.integers(0, len(keys), len(keys))])
        diffs.append(_metric(y[pick], p_b[pick], metric) - _metric(y[pick], p_a[pick], metric))
    diffs = np.asarray(diffs)
    point = _metric(y, p_b, metric) - _metric(y, p_a, metric)
    p_value = min(1.0, 2 * min((diffs <= 0).mean(), (diffs >= 0).mean()))
    return {"metric": metric, "difference": float(point), "low": float(np.quantile(diffs, 0.025)),
            "high": float(np.quantile(diffs, 0.975)), "p_value": float(p_value), "replicates": replicates}


def window_metrics(pred: pd.DataFrame, windows=(5, 10, 20, 50), min_answers: int = 200) -> dict:
    """Metrics on each learner's first N answers; a window is reported only with at least `min_answers` answers."""
    out = {}
    for w in windows:
        part = pred[pred["position"] < w]
        out[f"first_{w}"] = probability_metrics(part["correct"], part["p_correct"]) if len(part) >= min_answers else None
    return out
