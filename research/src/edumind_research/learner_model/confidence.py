"""Calibrated grading confidence for model D (protocols/learner_modelling_plan.md section 12).

A pool of SciEntsBank dev answers carries, per answer: the gold 2-way label, B3's P(correct), G1's verdict and rubric.
Every confidence is an out-of-fold estimate of P(this grader's verdict is right): 5 folds grouped by question,
logistic calibration fitted on the other folds. Raw LLM self-confidence is never used.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import GroupKFold

FOLDS = 5


def completeness(rubric: dict) -> float:
    ideas = rubric.get("ideas") or []
    if not ideas:
        return 0.0
    score = {"covered": 1.0, "partly": 0.5}
    return sum(score.get(i.get("status"), 0.0) for i in ideas) / len(ideas)


def _logit(p):
    p = np.clip(np.asarray(p, float), 1e-4, 1 - 1e-4)
    return np.log(p / (1 - p))


def out_of_fold(X: np.ndarray, y: np.ndarray, groups) -> np.ndarray:
    """P(y = 1) for every row from a logistic model fitted on the other question-grouped folds."""
    out = np.empty(len(y))
    for fit, held in GroupKFold(n_splits=FOLDS).split(X, y, groups):
        model = LogisticRegression(C=1.0, max_iter=2000).fit(X[fit], y[fit])
        out[held] = model.predict_proba(X[held])[:, 1]
    return out


def calibrate(pool: pd.DataFrame) -> pd.DataFrame:
    """Adds B3's verdict and the confidence columns c_S1..c_S4, plus oracle confidences.
    Needs columns: question, gold (1 = correct), p_b3, g1_verdict (1 = correct), completeness, contradicts."""
    df = pool.copy()
    gold, groups = df["gold"].to_numpy(int), df["question"].to_numpy()
    # S1: B3's probability, recalibrated; the verdict follows the calibrated probability
    p_cal = out_of_fold(_logit(df["p_b3"]).reshape(-1, 1), gold, groups)
    df["p_b3_calibrated"] = p_cal
    df["b3_verdict"] = (p_cal >= 0.5).astype(int)
    df["c_S1"] = np.maximum(p_cal, 1 - p_cal)
    df["b3_right"] = (df["b3_verdict"] == df["gold"]).astype(int)
    # G1 sources: P(G1's verdict is right)
    g1 = df["g1_verdict"].to_numpy(int)
    right = (g1 == gold).astype(int)
    df["g1_right"] = right
    agree = (g1 == df["b3_verdict"].to_numpy()).astype(int)
    comp, contra = df["completeness"].to_numpy(float), df["contradicts"].to_numpy(int)
    s2 = np.column_stack([agree, g1, agree * g1])
    s3 = np.column_stack([comp, contra, g1, comp * g1])
    s4 = np.column_stack([s2, s3[:, [0, 1, 3]], _logit(df["p_b3"]), _logit(df["p_b3"]) * g1])
    for name, X in (("c_S2", s2), ("c_S3", s3), ("c_S4", s4)):
        df[name] = out_of_fold(X.astype(float), right, groups)
    df["c_oracle_B3"] = df["b3_right"].astype(float)
    df["c_oracle_G1"] = df["g1_right"].astype(float)
    return df


SOURCES = {"B3": {"verdict": "b3_verdict", "right": "b3_right", "confidences": ["c_S1", "c_oracle_B3"]},
           "G1": {"verdict": "g1_verdict", "right": "g1_right", "confidences": ["c_S2", "c_S3", "c_S4", "c_oracle_G1"]}}


def borrow(df: pd.DataFrame, pool: pd.DataFrame, grader: str, seed: int) -> pd.DataFrame:
    """Give every interaction a grading outcome drawn from a pool answer with the same gold label.
    Adds 'graded' (the grader's verdict), the confidence columns, and 'pool_answer'."""
    spec = SOURCES[grader]
    rng = np.random.default_rng(seed)
    truth = df["correct"].to_numpy(int)
    picked = np.empty(len(df), dtype=int)
    for y in (0, 1):
        candidates = np.flatnonzero(pool["gold"].to_numpy(int) == y)
        rows = np.flatnonzero(truth == y)
        picked[rows] = rng.choice(candidates, size=len(rows), replace=True)
    out = df.copy()
    out["graded"] = pool[spec["verdict"]].to_numpy(int)[picked]
    for c in spec["confidences"]:
        out[c] = pool[c].to_numpy(float)[picked]
    out["pool_answer"] = pool["answer_id"].to_numpy()[picked]
    return out
