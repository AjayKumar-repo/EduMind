"""Classification metrics with bootstrap intervals that resample groups (e.g. questions), not single answers."""
from __future__ import annotations


import numpy as np
from scipy.stats import binomtest
from sklearn.metrics import accuracy_score, cohen_kappa_score, confusion_matrix, f1_score, recall_score


def point_metrics(y_true, y_pred, labels) -> dict:
    labels = list(labels)
    return {
        "n": len(y_true),
        "macro_f1": float(f1_score(y_true, y_pred, labels=labels, average="macro", zero_division=0)),
        "weighted_f1": float(f1_score(y_true, y_pred, labels=labels, average="weighted", zero_division=0)),
        "accuracy": float(accuracy_score(y_true, y_pred)),
        "kappa": float(cohen_kappa_score(y_true, y_pred, labels=labels)) if len(set(y_true) | set(y_pred)) > 1 else 0.0,
        "recall": {l: float(r) for l, r in zip(labels, recall_score(y_true, y_pred, labels=labels, average=None, zero_division=0))},
        "labels": labels,
        "matrix": confusion_matrix(y_true, y_pred, labels=labels).tolist(),
    }


def _fast(matrix: np.ndarray, metric: str) -> float:
    """macro_f1, weighted_f1 or accuracy from a confusion matrix (rows = gold), matching sklearn with zero_division=0."""
    tp, gold, pred = np.diag(matrix), matrix.sum(1), matrix.sum(0)
    if metric == "accuracy":
        return float(tp.sum() / max(matrix.sum(), 1))
    denom = gold + pred
    f1 = np.where(denom > 0, 2 * tp / np.maximum(denom, 1), 0.0)
    if metric == "macro_f1":
        return float(f1.mean())
    if metric == "weighted_f1":
        return float((f1 * gold).sum() / max(gold.sum(), 1))
    raise ValueError(metric)


def bootstrap(y_true, y_pred, groups, labels, metric: str = "macro_f1", replicates: int = 2000, seed: int = 42, confidence: float = 0.95) -> dict:
    """Percentile interval from resampling whole groups with replacement. Each group's confusion matrix is computed once
    and resamples add them up, so this is exact and fast."""
    labels = list(labels)
    index = {l: i for i, l in enumerate(labels)}
    keys = sorted(set(groups))
    gi = {g: i for i, g in enumerate(keys)}
    per_group = np.zeros((len(keys), len(labels), len(labels)))
    for g, t, p in zip(groups, y_true, y_pred):
        if t in index and p in index:
            per_group[gi[g], index[t], index[p]] += 1
    rng = np.random.default_rng(seed)
    scores = []
    for _ in range(replicates):
        counts = np.bincount(rng.integers(0, len(keys), len(keys)), minlength=len(keys))
        scores.append(_fast(np.tensordot(counts, per_group, axes=1), metric))
    alpha = (1 - confidence) / 2
    return {"metric": metric, "low": float(np.quantile(scores, alpha)), "high": float(np.quantile(scores, 1 - alpha)),
            "groups": len(keys), "replicates": replicates}


def mcnemar(correct_a, correct_b) -> dict:
    """Exact McNemar test on paired correctness (two systems, same items)."""
    a, b = np.asarray(correct_a, bool), np.asarray(correct_b, bool)
    only_a, only_b = int(np.sum(a & ~b)), int(np.sum(~a & b))
    p = binomtest(only_a, only_a + only_b, 0.5).pvalue if only_a + only_b else 1.0
    return {"only_a_correct": only_a, "only_b_correct": only_b, "p_value": float(p)}


def holm(p_values: dict) -> dict:
    """Holm-Bonferroni adjusted p-values."""
    items = sorted(p_values.items(), key=lambda kv: kv[1])
    m, running, out = len(items), 0.0, {}
    for i, (name, p) in enumerate(items):
        running = max(running, min(1.0, (m - i) * p))
        out[name] = running
    return out
