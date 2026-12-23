"""Clean ASSISTments 2009-2010 (corrected) and freeze the learner split. Run from research/:
    python scripts/prepare_assistments.py            # writes processed data, statistics and the split
    python scripts/prepare_assistments.py --dry-run  # report only

Refuses to overwrite an existing split, so the split cannot change after models have been tuned on it.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import yaml  # noqa: E402

from edumind_research.data.adapters import assistments  # noqa: E402
from edumind_research.learner_model.splits import learner_split, split_hash  # noqa: E402
from edumind_research.reproducibility import sha256_file  # noqa: E402
from edumind_research.settings import RESEARCH_ROOT  # noqa: E402

SEED = 20261214
FRACTIONS = (0.70, 0.15, 0.15)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    entry = yaml.safe_load((RESEARCH_ROOT / "config" / "datasets.yaml").read_text(encoding="utf-8"))["datasets"]["assistments"]
    raw_path = RESEARCH_ROOT / entry["local_files"][0]
    digest = sha256_file(raw_path)
    if digest != entry["expected_sha256"]:
        print(f"checksum mismatch: {digest}")
        return 1

    df, report = assistments.clean(assistments.load_raw(raw_path))
    report["source"] = {"file": entry["local_files"][0], "sha256": digest, "version": entry["version"]}
    print(json.dumps({k: v for k, v in report.items() if k != "schema"}, indent=1))
    if args.dry_run:
        print("dry run: nothing written")
        return 0

    processed, splits = RESEARCH_ROOT / "data" / "processed", RESEARCH_ROOT / "data" / "splits"
    processed.mkdir(parents=True, exist_ok=True)
    splits.mkdir(parents=True, exist_ok=True)
    split_file = splits / "assistments_splits.json"
    if split_file.exists():
        print(f"{split_file.relative_to(RESEARCH_ROOT)} already exists; not overwriting")
        return 1

    table = processed / "assistments_interactions.parquet"
    df.to_parquet(table, index=False)
    assistments.skill_counts(df).to_csv(processed / "assistments_skill_counts.csv", index=False)
    report["made"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    report["processed_sha256"] = sha256_file(table)
    (processed / "assistments_statistics.json").write_text(json.dumps(report, indent=1), encoding="utf-8")

    split = learner_split(df["user_id"], seed=SEED, fractions=FRACTIONS)
    sizes = {k: {"learners": len(split[k]), "answers": int(df["user_id"].isin(split[k]).sum())}
             for k in ("train", "validation", "test")}
    record = {"dataset": "assistments 2009-2010 corrected", "made": report["made"], "seed": SEED, "fractions": list(FRACTIONS),
              "processed_sha256": report["processed_sha256"], "split_sha256": split_hash(split), "sizes": sizes,
              "future_setting": {"warmup_fraction": 0.70, "applies_to": "test learners"},
              "train": split["train"], "validation": split["validation"], "test": split["test"]}
    split_file.write_text(json.dumps(record, indent=1), encoding="utf-8")
    print("split sizes", sizes)
    print("wrote", table.relative_to(RESEARCH_ROOT), "and", split_file.relative_to(RESEARCH_ROOT))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
