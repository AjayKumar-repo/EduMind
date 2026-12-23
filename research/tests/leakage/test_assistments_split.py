"""ASSISTments: cleaning rules on a tiny made-up table, and leakage checks on the real processed data and frozen split."""
import json
import unittest

import pandas as pd

from tests import _paths  # noqa: F401
from edumind_research.data.adapters.assistments import clean
from edumind_research.learner_model.prediction import sort_interactions
from edumind_research.learner_model.splits import future_mask, split_hash
from edumind_research.reproducibility import sha256_file
from edumind_research.settings import RESEARCH_ROOT

PROCESSED = RESEARCH_ROOT / "data" / "processed" / "assistments_interactions.parquet"
SPLIT = RESEARCH_ROOT / "data" / "splits" / "assistments_splits.json"


class CleaningRules(unittest.TestCase):
    def test_rules_on_made_up_rows(self):
        raw = pd.DataFrame({
            "order_id":      [5, 1, 2, 3, 4, 6, 7],
            "user_id":       [1, 1, 1, 1, 1, 2, None],
            "assistment_id": [10, 10, 11, 12, 13, 10, 10],
            "problem_id":    [100, 100, 101, 102, 103, 100, 100],
            "original":      [1, 1, 0, 1, 1, 1, 1],
            "correct":       [1, 0, 1, 1, 0, 1, 1],
            "skill_id":      ["7", "7", "7", None, "7_8", "7", "7"],
            "skill_name":    ["a"] * 7, "attempt_count": [1] * 7, "hint_count": [0] * 7})
        df, report = clean(raw)
        self.assertEqual(report["dropped"], {"no_learner_id": 1, "scaffolding_original_0": 1, "no_skill_id": 1,
                                             "correct_not_0_or_1": 0, "repeat_of_same_problem": 1})
        # learner 1 keeps order 1 (first attempt at problem 100, not the later order 5) and order 4
        self.assertEqual(df[df.user_id == "1"]["order"].tolist(), [1, 4])
        self.assertEqual(df[df.user_id == "1"]["correct"].tolist(), [0, 0])
        self.assertEqual(df.loc[df.order == 4, "skill_id"].item(), "7_8")


@unittest.skipUnless(PROCESSED.exists() and SPLIT.exists(), "ASSISTments not prepared on this machine")
class RealDataLeakage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.df = pd.read_parquet(PROCESSED)
        cls.split = json.loads(SPLIT.read_text(encoding="utf-8"))

    def test_processed_file_is_the_one_the_split_was_made_from(self):
        self.assertEqual(sha256_file(PROCESSED), self.split["processed_sha256"])
        self.assertEqual(split_hash(self.split), self.split["split_sha256"])

    def test_no_learner_in_two_parts_and_all_covered(self):
        parts = [set(self.split[k]) for k in ("train", "validation", "test")]
        self.assertFalse(parts[0] & parts[1] or parts[0] & parts[2] or parts[1] & parts[2])
        self.assertEqual(set().union(*parts), set(self.df["user_id"]))

    def test_order_valid_and_rules_held(self):
        df = self.df
        self.assertTrue(df["order"].is_unique)
        self.assertFalse(df.duplicated(["user_id", "item_id"]).any())
        self.assertTrue(df["correct"].isin([0, 1]).all())
        self.assertFalse(df["skill_id"].isna().any())
        s = sort_interactions(df)
        self.assertTrue((s.groupby("user_id")["order"].diff().dropna() > 0).all())

    def test_future_setting_scores_only_after_warmup(self):
        s = sort_interactions(self.df[self.df.user_id.isin(self.split["test"])])
        m = future_mask(s, 0.70)
        scored = s[m].groupby("user_id")["order"].min()
        warm = s[~m].groupby("user_id")["order"].max()
        both = scored.index.intersection(warm.index)
        self.assertTrue((scored[both] > warm[both]).all())


if __name__ == "__main__":
    unittest.main()
