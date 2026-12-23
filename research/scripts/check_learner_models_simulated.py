"""Pipeline check of the learner models on simulated learners (known mastery). Not a result about students.

Writes experiments/raw_results/learner_model/simulated_check.json: test-set AUC / log loss / ECE per model, with clean
labels and with the pre-set grading-noise conditions (models update on graded labels; scoring uses true labels).
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from edumind_research.learner_model.bkt import BKT  # noqa: E402
from edumind_research.learner_model.elo import Elo
from edumind_research.learner_model.exponential_model import ExponentialModel
from edumind_research.learner_model.noise import grade_with_noise, random_errors
from edumind_research.learner_model.prediction import probability_metrics, sort_interactions
from edumind_research.learner_model.reference import ItemRate, OverallRate
from edumind_research.learner_model.simulate import simulate
from edumind_research.learner_model.splits import learner_split
from edumind_research.settings import RESEARCH_ROOT

SEED = 20261214
# Fixed before running (plan section 4). G1 rates: 2-way confusion on UD from RQ3.
NOISE = {"clean": None, "random_10": random_errors(0.10), "random_20": random_errors(0.20),
         "G1_like": {"accept_correct": 0.536, "accept_wrong": 0.169}}


def main() -> None:
    start = time.time()
    df, truth = simulate(n_learners=1000, n_skills=10, items_per_skill=15, seed=SEED, item_effect_sd=0.5)
    df = sort_interactions(df)
    split = learner_split(df["user_id"], seed=SEED)
    results = {"note": "simulated learners; checks the pipeline only, not evidence about real students",
               "seed": SEED, "answers": len(df), "learners": int(df.user_id.nunique()), "conditions": {}}
    for cond, rates in NOISE.items():
        data = df if rates is None else grade_with_noise(df, seed=SEED, **rates)
        obs = "correct" if rates is None else "graded"
        train, test = data[data.user_id.isin(split["train"])], data[data.user_id.isin(split["test"])]
        models = [OverallRate().fit(train, obs), ItemRate().fit(train, obs), ExponentialModel(),
                  BKT().fit(train, obs), Elo().fit(train, obs)]
        rows = {}
        for m in models:
            p = m.predict(test, observed=obs)
            met = probability_metrics(test["correct"], p)   # always scored against the truth
            rows[m.name] = {k: round(met[k], 4) for k in ("auc", "log_loss", "brier", "ece", "accuracy")}
        rows["oracle_true_p"] = {k: round(v, 4) for k, v in probability_metrics(test["correct"], test["true_p"]).items()
                                 if k in ("auc", "log_loss", "brier", "ece", "accuracy")}
        results["conditions"][cond] = {"rates": rates, "models": rows}
        print(cond, {k: v["auc"] for k, v in rows.items()})
    results["seconds"] = round(time.time() - start, 1)
    out = RESEARCH_ROOT / "experiments" / "raw_results" / "learner_model"
    out.mkdir(parents=True, exist_ok=True)
    (out / "simulated_check.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
    print("wrote", out / "simulated_check.json", f"({results['seconds']} s)")


if __name__ == "__main__":
    main()
