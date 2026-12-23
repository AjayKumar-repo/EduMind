"""Learner models: predict-before-update, hand-worked values, BKT constraints and recovery, splits, noise and metrics."""
import sys
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

from tests import _paths  # noqa: F401
from edumind_research.learner_model.bkt import BKT, fit_best, predict_step, update_step
from edumind_research.learner_model.elo import Elo
from edumind_research.learner_model.exponential_model import ExponentialModel, confidence_aware
from edumind_research.learner_model.noise import from_confusion, grade_with_noise, random_errors
from edumind_research.learner_model.prediction import (ece, learner_bootstrap, paired_learner_bootstrap,
                                                       probability_metrics, run_model, sort_interactions)
from edumind_research.learner_model.reference import ItemRate, OverallRate
from edumind_research.learner_model.simulate import simulate
from edumind_research.learner_model.splits import future_mask, learner_split


def small_table():
    rows = [("u1", "a", "a1", 0, 1), ("u1", "a", "a2", 1, 0), ("u1", "b", "b1", 2, 1), ("u1", "a", "a1", 3, 1),
            ("u2", "b", "b1", 0, 0), ("u2", "b", "b2", 1, 1), ("u2", "a", "a2", 2, 1)]
    return sort_interactions(pd.DataFrame(rows, columns=["user_id", "skill_id", "item_id", "order", "correct"]))


def fitted_models(train):
    return [ExponentialModel(), confidence_aware(), BKT(min_answers=3).fit(train), Elo().fit(train),
            OverallRate().fit(train), ItemRate().fit(train)]


class PredictBeforeUpdate(unittest.TestCase):
    def test_changing_an_answer_never_changes_earlier_or_same_predictions(self):
        df = small_table()
        for model in fitted_models(df):
            base = model.predict(df)
            for i in range(len(df)):
                flipped = df.copy()
                flipped.loc[i, "correct"] = 1 - flipped.loc[i, "correct"]
                new = model.predict(flipped)
                same_user = (df["user_id"] == df.loc[i, "user_id"]).to_numpy()
                upto = np.arange(len(df)) <= i
                np.testing.assert_allclose(new[upto], base[upto], err_msg=f"{model.name} row {i}")
                np.testing.assert_allclose(new[~same_user], base[~same_user], err_msg=f"{model.name} other learner")

    def test_probabilities_valid(self):
        df = small_table()
        for model in fitted_models(df):
            out = run_model(model, df)
            self.assertTrue(((out["p_correct"] > 0) & (out["p_correct"] < 1)).all(), model.name)


class HandWorked(unittest.TestCase):
    def test_exponential_matches_app_rule(self):
        df = small_table()
        p = ExponentialModel().predict(df)
        # u1: global 0.5 -> 0.625 -> 0.4688 -> 0.6016; skill a after 2 answers: 0.5 -> 0.675 -> 0.4388
        self.assertAlmostEqual(p[0], 0.5)
        self.assertAlmostEqual(p[1], 0.625)
        self.assertAlmostEqual(p[2], round(0.625 + 0.25 * (0 - 0.625), 4))
        self.assertAlmostEqual(p[3], round(0.675 + 0.35 * (0 - 0.675), 4))   # topic a has 2 answers -> topic ability

    def test_exponential_matches_backend_function(self):
        root = Path(__file__).resolve().parents[3]
        sys.path.insert(0, str(root))
        try:
            from backend.learner import _nudge
        except Exception as e:  # the app needs its own dependencies
            self.skipTest(f"backend not importable: {e}")
        a, seq = 0.5, [1, 0, 0, 1, 1, 1, 0]
        df = sort_interactions(pd.DataFrame({"user_id": "u", "skill_id": [f"s{i}" for i in range(7)], "item_id": "i",
                                             "order": range(7), "correct": seq}))
        p = ExponentialModel().predict(df)   # every skill new -> global ability is used
        for i, y in enumerate(seq):
            self.assertAlmostEqual(p[i], max(a, 1e-6))
            a = _nudge(a, y)

    def test_confidence_zero_freezes_and_one_matches_unrounded(self):
        df = small_table()
        df["c0"], df["c1"] = 0.0, 1.0
        np.testing.assert_allclose(confidence_aware().predict(df, confidence="c0")[df["user_id"] == "u1"], 0.5)
        np.testing.assert_allclose(confidence_aware().predict(df, confidence="c1"),
                                   ExponentialModel(round_like_app=False).predict(df))

    def test_bkt_steps(self):
        p = {"prior": 0.3, "learn": 0.2, "guess": 0.2, "slip": 0.1}
        self.assertAlmostEqual(predict_step(0.3, p), 0.41)
        L = update_step(0.3, 1, p)
        self.assertAlmostEqual(L, 0.27 / 0.41 + (1 - 0.27 / 0.41) * 0.2)
        self.assertAlmostEqual(predict_step(L, p), L * 0.9 + (1 - L) * 0.2)

    def test_elo_steps(self):
        df = sort_interactions(pd.DataFrame({"user_id": "u", "skill_id": "s", "item_id": ["x", "y"], "order": [0, 1], "correct": [1, 0]}))
        p = Elo(k_global=0.4, k_skill=0.0).predict(df)   # no training: difficulty 0
        self.assertAlmostEqual(p[0], 0.5)
        self.assertAlmostEqual(p[1], 1 / (1 + np.exp(-0.2)))


class BKTFitting(unittest.TestCase):
    def test_recovers_known_parameters(self):
        truth = {"s0": {"prior": 0.3, "learn": 0.15, "guess": 0.2, "slip": 0.1}}
        df, _ = simulate(n_learners=1500, answers_per_learner=(25, 25), seed=3, skill_params=truth)
        fit = fit_best([g["correct"].to_numpy(float) for _, g in df.groupby("user_id")])
        for k, v in truth["s0"].items():
            self.assertAlmostEqual(fit[k], v, delta=0.05, msg=k)

    def test_constraints_and_fallback(self):
        df, _ = simulate(n_learners=60, n_skills=4, seed=1)
        df = sort_interactions(df)
        model = BKT(min_answers=10**9).fit(df)          # every skill too sparse -> pooled
        self.assertEqual(model.skill_params, {})
        self.assertEqual(sorted(model.fallback_skills), sorted(df["skill_id"].unique()))
        model = BKT(min_answers=50).fit(df)
        for p in [model.pooled, *model.skill_params.values()]:
            for k in ("prior", "learn", "guess", "slip"):
                self.assertTrue(0 < p[k] < 1, k)
            self.assertLess(p["guess"], 0.5)
            self.assertLess(p["slip"], 0.5)


class Splits(unittest.TestCase):
    def test_learner_split_disjoint_complete_reproducible(self):
        users = [f"u{i}" for i in range(101)] * 3
        a, b = learner_split(users, seed=7), learner_split(users, seed=7)
        self.assertEqual(a, b)
        parts = [set(a[k]) for k in ("train", "validation", "test")]
        self.assertEqual(sum(len(p) for p in parts), 101)
        self.assertEqual(set().union(*parts), set(users))
        self.assertFalse(parts[0] & parts[1] or parts[0] & parts[2] or parts[1] & parts[2])

    def test_future_mask_scores_only_later_answers(self):
        df = small_table()
        m = future_mask(df, 0.5)
        # u1 has 4 answers -> positions 2, 3 scored; u2 has 3 -> floor(1.5) = 1 -> positions 1, 2
        self.assertEqual(m.tolist(), [False, False, True, True, False, True, True])


class NoiseAndMetrics(unittest.TestCase):
    def test_noise_rates(self):
        df = pd.DataFrame({"correct": [1] * 20000 + [0] * 20000})
        out = grade_with_noise(df, accept_correct=0.53, accept_wrong=0.17, seed=0)
        self.assertAlmostEqual(out.loc[out.correct == 1, "graded"].mean(), 0.53, delta=0.015)
        self.assertAlmostEqual(out.loc[out.correct == 0, "graded"].mean(), 0.17, delta=0.015)
        self.assertTrue((out["correct"] == df["correct"]).all())
        self.assertEqual(random_errors(0.1), {"accept_correct": 0.9, "accept_wrong": 0.1})
        self.assertEqual(from_confusion([[1, 3], [1, 4]]), {"accept_correct": 0.25, "accept_wrong": 0.2})

    def test_probability_metrics(self):
        rng = np.random.default_rng(0)
        p = rng.random(50000)
        y = (rng.random(50000) < p).astype(int)
        m = probability_metrics(y, p)
        self.assertLess(m["ece"], 0.01)
        self.assertGreater(m["auc"], 0.8)
        self.assertAlmostEqual(m["rmse"] ** 2, m["brier"])
        self.assertLess(probability_metrics(y, np.full(len(y), 0.5))["auc"], 0.51)
        self.assertGreater(ece(y, np.clip(p + 0.3, 0, 1)), 0.2)

    def test_learner_bootstrap(self):
        df, _ = simulate(n_learners=80, seed=2)
        df = sort_interactions(df)
        point = probability_metrics(df["correct"], df["true_p"])["auc"]
        ci = learner_bootstrap(df["correct"], df["true_p"], df["user_id"], replicates=200)
        self.assertLessEqual(ci["low"], point)
        self.assertGreaterEqual(ci["high"], point)
        same = paired_learner_bootstrap(df["correct"], df["true_p"], df["true_p"], df["user_id"], replicates=100)
        self.assertEqual(same["difference"], 0.0)


class Simulated(unittest.TestCase):
    def test_models_learn_something_and_bkt_is_near_oracle(self):
        df, _ = simulate(n_learners=600, n_skills=6, seed=11, item_effect_sd=0.5)
        df = sort_interactions(df)
        split = learner_split(df["user_id"], seed=5)
        train, test = df[df.user_id.isin(split["train"])], df[df.user_id.isin(split["test"])]
        oracle = probability_metrics(test["correct"], test["true_p"])["auc"]
        auc = {m.name: probability_metrics(test["correct"], m.predict(test))["auc"]
               for m in [OverallRate().fit(train), ExponentialModel(), BKT().fit(train), Elo().fit(train)]}
        self.assertTrue(np.isnan(auc["R0_overall_rate"]) or auc["R0_overall_rate"] <= 0.5 + 1e-9)
        for name in ("A0_exponential_shipped", "B_bkt", "C_elo"):
            self.assertGreater(auc[name], 0.6, name)
            self.assertLessEqual(auc[name], oracle + 0.02, name)
        # The oracle sees the hidden state, which no model can. The fair ceiling for fitted BKT is BKT with the true parameters.
        df, truth = simulate(n_learners=600, n_skills=6, seed=11)
        df = sort_interactions(df)
        train, test = df[df.user_id.isin(split["train"])], df[df.user_id.isin(split["test"])]
        known = BKT()
        known.skill_params, known.pooled = truth, next(iter(truth.values()))
        best = probability_metrics(test["correct"], known.predict(test))["auc"]
        fitted = probability_metrics(test["correct"], BKT().fit(train).predict(test))["auc"]
        self.assertGreater(fitted, best - 0.01)


if __name__ == "__main__":
    unittest.main()
