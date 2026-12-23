"""Schema discovery and validation: missing ids, invalid labels, duplicates, chronology, unexpected schemas, empty data."""
import unittest

from tests import _paths  # noqa: F401
from edumind_research.data.schemas import KNOWLEDGE_TRACING, SAG_2WAY_OFFICIAL, SAG_3WAY_EDUMIND, SAG_3WAY_OFFICIAL, SAG_5WAY, SHORT_ANSWER
from edumind_research.data.validate import check_chronology, discover_mapping, to_binary, validate_records


class SchemaDiscovery(unittest.TestCase):
    def test_assistments_style_columns_are_mapped(self):
        found = discover_mapping(["order_id", "user_id", "problem_id", "skill_name", "correct"], KNOWLEDGE_TRACING)
        self.assertEqual(found["mapping"], {"user_id": "user_id", "item_id": "problem_id", "skill_id": "skill_name", "correctness": "correct", "timestamp": "order_id"})
        self.assertEqual(found["missing_required"], [])

    def test_unexpected_schema_reports_missing_fields_instead_of_guessing(self):
        found = discover_mapping(["learner", "score"], KNOWLEDGE_TRACING)
        self.assertIn("user_id", found["missing_required"])
        self.assertIn("correctness", found["missing_required"])
        self.assertNotIn("user_id", found["mapping"])


class Validation(unittest.TestCase):
    def test_binary_values(self):
        self.assertEqual([to_binary(v) for v in (1, "0", "True", "incorrect", 0.0)], [1, 0, 1, 0, 0])
        self.assertIsNone(to_binary("maybe"))
        self.assertIsNone(to_binary(None))

    def test_missing_invalid_and_duplicate_records_are_counted(self):
        records = [{"user_id": "a", "item_id": "q1", "correctness": 1},
                   {"user_id": "", "item_id": "q1", "correctness": 1},     # missing learner id
                   {"user_id": "b", "item_id": "q2", "correctness": "?"},  # invalid label
                   {"user_id": "a", "item_id": "q1", "correctness": 0}]    # duplicate key
        report = validate_records(records, KNOWLEDGE_TRACING, key_fields=("user_id", "item_id"))
        self.assertEqual(report["missing"], {"user_id": 1})
        self.assertEqual(report["invalid"], {"correctness": 1})
        self.assertEqual(report["duplicates"], 1)
        self.assertEqual(report["valid_records"], 2)

    def test_empty_dataset(self):
        report = validate_records([], SHORT_ANSWER)
        self.assertEqual((report["n_records"], report["valid_records"]), (0, 0))

    def test_label_outside_the_official_set_is_invalid(self):
        record = {"answer_id": "1", "question": "q", "reference_answer": "r", "student_answer": "s", "label_5way": "partial", "split": "train"}
        self.assertEqual(validate_records([record], SHORT_ANSWER)["invalid"], {"label_5way": 1})

    def test_chronology_violations_are_found(self):
        records = [{"user_id": "a", "timestamp": 1}, {"user_id": "a", "timestamp": 3}, {"user_id": "a", "timestamp": 2}, {"user_id": "b", "timestamp": 5}]
        self.assertEqual(check_chronology(records), {"backwards_steps": 1, "users_affected": 1})


class LabelMappings(unittest.TestCase):
    def test_every_official_label_is_mapped_in_every_scheme(self):
        for scheme in (SAG_2WAY_OFFICIAL, SAG_3WAY_OFFICIAL, SAG_3WAY_EDUMIND):
            self.assertEqual(set(scheme), set(SAG_5WAY))

    def test_official_and_edumind_three_class_schemes_differ(self):
        # The official 3-way groups partial answers with incorrect; EduMind keeps them separate. They must never be mixed up.
        self.assertEqual(SAG_3WAY_OFFICIAL["partially_correct_incomplete"], "incorrect")
        self.assertEqual(SAG_3WAY_EDUMIND["partially_correct_incomplete"], "partial")


if __name__ == "__main__":
    unittest.main()
