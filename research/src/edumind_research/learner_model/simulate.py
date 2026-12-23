"""Simulated learners with known mastery, for testing the models. These are simulation settings, not data about students.

Each skill follows a BKT process with its own (prior, learn, guess, slip). Items within a skill shift the
probability of a correct answer a little (item effect on the log-odds scale), so item-aware models have something to find.
"""
from __future__ import annotations

import numpy as np
import pandas as pd


def simulate(n_learners: int = 300, n_skills: int = 8, items_per_skill: int = 10, answers_per_learner=(20, 80),
             seed: int = 0, item_effect_sd: float = 0.0, skill_params: dict | None = None) -> tuple[pd.DataFrame, dict]:
    rng = np.random.default_rng(seed)
    if skill_params is None:
        skill_params = {f"s{k}": {"prior": float(rng.uniform(0.1, 0.5)), "learn": float(rng.uniform(0.05, 0.3)),
                                  "guess": float(rng.uniform(0.1, 0.3)), "slip": float(rng.uniform(0.05, 0.15))}
                        for k in range(n_skills)}
    skills = list(skill_params)
    item_shift = {(s, j): float(rng.normal(0, item_effect_sd)) for s in skills for j in range(items_per_skill)}
    rows = []
    for u in range(n_learners):
        known = {s: rng.random() < skill_params[s]["prior"] for s in skills}
        for t in range(int(rng.integers(answers_per_learner[0], answers_per_learner[1] + 1))):
            s = skills[int(rng.integers(len(skills)))]
            j = int(rng.integers(items_per_skill))
            p = skill_params[s]
            base = 1 - p["slip"] if known[s] else p["guess"]
            prob = 1 / (1 + np.exp(-(np.log(base / (1 - base)) + item_shift[(s, j)])))
            y = int(rng.random() < prob)
            rows.append({"user_id": f"u{u}", "skill_id": s, "item_id": f"{s}_i{j}", "order": t, "correct": y,
                         "true_known": int(known[s]), "true_p": float(prob)})
            if not known[s] and rng.random() < p["learn"]:
                known[s] = True
    return pd.DataFrame(rows), skill_params
