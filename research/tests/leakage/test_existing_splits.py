"""Leakage checks on the data already used: SciEntsBank split structure, and that the grader's development sample,
worked examples and test sample never shared answers."""
import json
import unittest
from pathlib import Path

from tests import _paths  # noqa: F401
from edumind_research.data.adapters import scientsbank
from edumind_research.settings import RESEARCH_ROOT

DATA = RESEARCH_ROOT / "data" / "raw" / "scientsbank"


@unittest.skipUnless(DATA.exists(), "SciEntsBank not downloaded")
class SciEntsBankSplits(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.records, cls.report = scientsbank.load(DATA)

    def test_identical_answers_across_splits_are_a_known_count(self):
        """Different students sometimes wrote word-for-word the same short answer, so 24 question+answer texts occur in
        both train and test-UA. Any model trained or prompted with train answers
        must exclude these from its test evaluation; this test fails if the count changes unexpectedly."""
        keys = {}
        for r in self.records:
            keys.setdefault((r["question"], r["student_answer"].strip().lower()), set()).add(r["split"])
        shared = [k for k, splits in keys.items() if "train" in splits and len(splits) > 1]
        self.assertEqual(len(shared), 24)
        self.assertTrue(all(keys[k] <= {"train", "test_ua"} for k in shared))

    def test_label_names_match_the_text_labels_of_the_release(self):
        """Regression test for the label-order bug: integer codes must decode to the released names."""
        counts = self.report["by_split"]["test_ua"]["labels_5way"]
        self.assertEqual((counts["partially_correct_incomplete"], counts["contradictory"]), (113, 58))

    def test_unseen_question_and_domain_sets_share_no_question_with_train(self):
        self.assertEqual(self.report["question_overlap_train_other_tests"], 0)


@unittest.skipUnless(DATA.exists(), "SciEntsBank not downloaded")
class GraderRedesignSamples(unittest.TestCase):
    """The redesign was chosen on train answers and tested once on the balanced sample; they must not overlap."""

    def test_development_examples_and_test_are_disjoint(self):
        ids = json.loads((RESEARCH_ROOT / "balanced_test" / "sample_ids.json").read_text(encoding="utf-8"))
        rows = {(r["split"], r["answer_id"]): (r["question"], r["student_answer"].strip().lower()) for r in scientsbank.load(DATA)[0]}
        seen = {rows["train", i] for i in ids["development"] + ids["worked_examples"]}
        test = {rows["test_" + split, i] for split, i in ids["test"]}
        self.assertEqual((len(ids["development"]), len(ids["test"])), (300, 450))
        self.assertFalse(seen & test)


if __name__ == "__main__":
    unittest.main()
