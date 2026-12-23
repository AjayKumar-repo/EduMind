"""Metrics, bootstrap, McNemar, Holm, the development split and the lexical features."""
import unittest

from tests import _paths  # noqa: F401
from edumind_research.data.splits import scientsbank_dev_split
from edumind_research.evaluation.metrics import bootstrap, holm, mcnemar, point_metrics
from edumind_research.grading.baselines import Baseline, lexical_features


class Metrics(unittest.TestCase):
    def test_perfect_and_known_values(self):
        m = point_metrics(["a", "b", "a", "b"], ["a", "b", "a", "a"], ["a", "b"])
        self.assertAlmostEqual(m["accuracy"], 0.75)
        self.assertEqual(m["matrix"], [[2, 0], [1, 1]])
        self.assertAlmostEqual(m["recall"]["b"], 0.5)
        self.assertEqual(point_metrics(["a", "b"], ["a", "b"], ["a", "b"])["macro_f1"], 1.0)

    def test_bootstrap_interval_contains_point_and_is_reproducible(self):
        gold = ["a", "b"] * 30
        pred = ["a", "b", "a", "a", "b", "b"] * 10
        groups = [i // 6 for i in range(60)]
        first = bootstrap(gold, pred, groups, ["a", "b"], replicates=200)
        second = bootstrap(gold, pred, groups, ["a", "b"], replicates=200)
        self.assertEqual(first, second)
        point = point_metrics(gold, pred, ["a", "b"])["macro_f1"]
        self.assertLessEqual(first["low"], point)
        self.assertGreaterEqual(first["high"], point)
        self.assertEqual(first["groups"], 10)

    def test_fast_matrix_metrics_match_sklearn(self):
        import numpy as np
        from edumind_research.evaluation.metrics import _fast
        rng = np.random.default_rng(0)
        gold, pred = rng.choice(list("abc"), 300).tolist(), rng.choice(list("abc"), 300).tolist()
        m = point_metrics(gold, pred, list("abc"))
        for metric in ("macro_f1", "weighted_f1", "accuracy"):
            self.assertAlmostEqual(_fast(np.array(m["matrix"], float), metric), m[metric])

    def test_mcnemar_and_holm(self):
        r = mcnemar([1, 1, 1, 1, 0], [0, 0, 0, 1, 0])
        self.assertEqual((r["only_a_correct"], r["only_b_correct"]), (3, 0))
        self.assertAlmostEqual(r["p_value"], 0.25)
        self.assertEqual(holm({"x": 0.01, "y": 0.04, "z": 0.03}), {"x": 0.03, "z": 0.06, "y": 0.06})


class DevSplit(unittest.TestCase):
    def setUp(self):
        self.train = [{"answer_id": f"{q}.{i}", "question": f"q{q}"} for q in range(20) for i in range(10)]

    def test_split_is_a_partition_and_deterministic(self):
        s = scientsbank_dev_split(self.train, seed=1)
        ids = s["fit"] + s["dev_ua"] + s["dev_uq"]
        self.assertEqual(sorted(ids), sorted(r["answer_id"] for r in self.train))
        self.assertEqual(len(set(ids)), len(ids))
        self.assertEqual(s, scientsbank_dev_split(self.train, seed=1))

    def test_unseen_question_part_shares_no_question_with_fit(self):
        s = scientsbank_dev_split(self.train, seed=1)
        q = lambda ids: {i.split(".")[0] for i in ids}
        self.assertFalse(q(s["dev_uq"]) & q(s["fit"]))
        self.assertEqual(len(s["uq_questions"]), 4)


class Baselines(unittest.TestCase):
    def test_question_words_earn_nothing_after_demoting(self):
        f = lexical_features("What does a magnet attract?", "a magnet attracts iron", "a magnet")
        self.assertGreater(f[1], 0)      # plain recall counts "magnet"
        self.assertEqual(f[4], 0)        # demoted recall does not

    def test_baseline_fits_only_on_training_rows(self):
        rows = [{"question": "q", "reference_answer": "iron nickel", "student_answer": a} for a in ("iron nickel", "iron", "wood", "nickel iron", "plastic", "iron and nickel")]
        y = ["correct", "partial", "wrong", "correct", "wrong", "correct"]
        model = Baseline("B1", C=1.0).fit(rows, y)
        self.assertEqual(len(model.predict(rows)), 6)
        self.assertEqual(model.scaler.n_samples_seen_, 6)


if __name__ == "__main__":
    unittest.main()
