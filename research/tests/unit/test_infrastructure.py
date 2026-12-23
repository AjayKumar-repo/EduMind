"""Configuration, reproducibility utilities and the dataset registry."""
import random
import tempfile
import unittest
from pathlib import Path

from tests import _paths  # noqa: F401
from edumind_research.data.registry import DatasetEntry, load_registry
from edumind_research.reproducibility import environment_record, set_seed, sha256_file
from edumind_research.settings import RESEARCH_ROOT, _merge, load_config


class Settings(unittest.TestCase):
    def test_base_config_loads(self):
        config = load_config()
        self.assertEqual(config["seed"], 42)
        self.assertEqual(config["bootstrap"]["replicates"], 2000)

    def test_override_merges_without_losing_base_keys(self):
        merged = _merge({"a": 1, "b": {"x": 1, "y": 2}}, {"b": {"y": 3}})
        self.assertEqual(merged, {"a": 1, "b": {"x": 1, "y": 3}})


class Reproducibility(unittest.TestCase):
    def test_same_seed_same_draws(self):
        set_seed(7); first = [random.random() for _ in range(3)]
        set_seed(7); second = [random.random() for _ in range(3)]
        self.assertEqual(first, second)

    def test_checksum_is_stable(self):
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "x.txt"; f.write_bytes(b"edumind")
            import hashlib
            self.assertEqual(sha256_file(f), hashlib.sha256(b"edumind").hexdigest())
            self.assertEqual(sha256_file(f), sha256_file(f))

    def test_environment_record_marks_missing_packages_as_none(self):
        record = environment_record(RESEARCH_ROOT.parent)
        self.assertIn("packages", record)
        self.assertTrue(all(v is None or isinstance(v, str) for v in record["packages"].values()))


class Registry(unittest.TestCase):
    def test_registry_lists_all_planned_datasets(self):
        self.assertTrue({"scientsbank", "squad_v2", "assistments", "ednet_kt1", "junyi"} <= set(load_registry()))

    def test_unverified_licence_blocks_publication_use(self):
        entry = DatasetEntry("x", "t", "u", "v", "?", "needs_review", "c", "available")
        entry.files = [{"exists": True}]
        self.assertFalse(entry.usable_for_publication)

    def test_missing_file_blocks_publication_use(self):
        entry = DatasetEntry("x", "t", "u", "v", "CC BY", "verified_manually", "c", "available")
        entry.files = [{"exists": False}]
        self.assertFalse(entry.usable_for_publication)


if __name__ == "__main__":
    unittest.main()
