"""Model D confidence: completeness score, out-of-fold calibration, and borrowing grading outcomes by gold label."""
import unittest

import numpy as np
import pandas as pd

from tests import _paths  # noqa: F401
from edumind_research.learner_model.confidence import borrow, calibrate, completeness


def made_up_pool(n=600, seed=0):
    rng = np.random.default_rng(seed)
    gold = rng.integers(0, 2, n)
    p_b3 = np.clip(0.5 + (gold - 0.5) * 0.5 + rng.normal(0, 0.2, n), 0.01, 0.99)
    g1 = np.where(rng.random(n) < 0.75, gold, 1 - gold)
    return pd.DataFrame({"answer_id": [f"a{i}" for i in range(n)], "question": [f"q{i % 30}" for i in range(n)],
                         "gold": gold, "p_b3": p_b3, "g1_verdict": g1,
                         "completeness": np.clip(g1 * 0.7 + rng.normal(0, 0.2, n), 0, 1), "contradicts": rng.integers(0, 2, n)})


class Confidence(unittest.TestCase):
    def test_completeness(self):
        self.assertEqual(completeness({"ideas": [{"status": "covered"}, {"status": "partly"}, {"status": "missing"}]}), 0.5)
        self.assertEqual(completeness({"ideas": []}), 0.0)

    def test_calibrated_columns_are_probabilities_and_informative(self):
        pool = calibrate(made_up_pool())
        for c in ("c_S1", "c_S2", "c_S3", "c_S4"):
            self.assertTrue(((pool[c] >= 0) & (pool[c] <= 1)).all(), c)
        self.assertTrue((pool["c_S1"] >= 0.5).all())          # confidence in the calibrated verdict
        self.assertEqual(set(pool["c_oracle_G1"]), {0.0, 1.0})
        # agreement with B3 carries information about whether G1 is right
        agree = pool["g1_verdict"] == pool["b3_verdict"]
        self.assertGreater(pool.loc[agree, "c_S2"].mean(), pool.loc[~agree, "c_S2"].mean())

    def test_borrow_keeps_gold_label_and_rates(self):
        pool = calibrate(made_up_pool())
        df = pd.DataFrame({"correct": [1] * 5000 + [0] * 5000})
        out = borrow(df, pool, "G1", seed=1)
        gold_of = dict(zip(pool["answer_id"], pool["gold"]))
        self.assertTrue((out["pool_answer"].map(gold_of) == out["correct"]).all())
        expect = pool.loc[pool.gold == 1, "g1_verdict"].mean()
        self.assertAlmostEqual(out.loc[out.correct == 1, "graded"].mean(), expect, delta=0.03)
        self.assertTrue(borrow(df, pool, "G1", seed=1).equals(out))


if __name__ == "__main__":
    unittest.main()
