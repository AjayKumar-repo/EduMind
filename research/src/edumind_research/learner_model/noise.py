"""Noisy-grading replay: replace true labels with what an imperfect grader would have reported.

Rates are fixed in advance (see protocols/learner_modelling_plan.md section 4) and recorded with each run.
The models update on the noisy column; scoring always uses the true "correct" column.
"""
from __future__ import annotations

import numpy as np
import pandas as pd


def grade_with_noise(df: pd.DataFrame, accept_correct: float, accept_wrong: float, seed: int,
                     column: str = "graded") -> pd.DataFrame:
    """P(graded = 1 | truly correct) = accept_correct; P(graded = 1 | truly wrong) = accept_wrong."""
    for name, rate in (("accept_correct", accept_correct), ("accept_wrong", accept_wrong)):
        if not 0 <= rate <= 1:
            raise ValueError(f"{name} must be in [0, 1]")
    rng = np.random.default_rng(seed)
    truth = df["correct"].to_numpy(dtype=int)
    u = rng.random(len(df))
    out = df.copy()
    out[column] = np.where(truth == 1, u < accept_correct, u < accept_wrong).astype(int)
    return out


def random_errors(rate: float) -> dict:
    """Symmetric noise: each verdict is flipped with probability `rate`."""
    return {"accept_correct": 1 - rate, "accept_wrong": rate}


def from_confusion(matrix_2way) -> dict:
    """Rates from a 2-way confusion matrix [[correct->correct, correct->incorrect], [incorrect->correct, incorrect->incorrect]]."""
    (cc, ci), (ic, ii) = matrix_2way
    return {"accept_correct": cc / (cc + ci), "accept_wrong": ic / (ic + ii)}
