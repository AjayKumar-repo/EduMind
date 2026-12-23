"""SciEntsBank (SemEval-2013 Task 7). Reads the official splits, keeps the official 5-way label and adds the official
2-way and 3-way labels and EduMind's own 3-class mapping beside it."""
from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

from ..schemas import SAG_2WAY_OFFICIAL, SAG_3WAY_EDUMIND, SAG_3WAY_OFFICIAL, SAG_5WAY, SHORT_ANSWER
from ..validate import validate_records

SPLITS = {"train": "train-00001", "test_ua": "test-ua-00001", "test_uq": "test-uq-00001", "test_ud": "test-ud-00001"}


def _read_split(folder: Path, stem: str) -> list[dict]:
    """Parquet if pyarrow is installed; otherwise a JSON copy with the same stem (made once, recorded in the decision log)."""
    try:
        import pyarrow.parquet as pq
        table = pq.read_table(folder / f"{stem}.parquet")
        features = json.loads((table.schema.metadata or {})[b"huggingface"])["info"]["features"]
        if tuple(features["label"]["names"]) != SAG_5WAY:
            raise ValueError(f"label codes in {stem}.parquet differ from SAG_5WAY: {features['label']['names']}")
        rows = table.to_pylist()
    except ImportError:
        json_copy = folder / f"{stem}.json"
        if not json_copy.exists():
            raise FileNotFoundError(f"{json_copy} is missing and pyarrow is not installed to read {stem}.parquet")
        rows = json.loads(json_copy.read_text(encoding="utf-8"))
    for row in rows:
        if isinstance(row.get("label"), int):
            row["label"] = SAG_5WAY[row["label"]]
    return rows


def load(folder: str | Path) -> tuple[list[dict], dict]:
    """All official splits as canonical records, plus a statistics and validation report."""
    folder = Path(folder)
    records = []
    for split, stem in SPLITS.items():
        for row in _read_split(folder, stem):
            label = row["label"]
            records.append({"answer_id": row["id"], "question": row["question"], "reference_answer": row["reference_answer"],
                            "student_answer": row["student_answer"], "label_5way": label, "split": split,
                            "label_2way": SAG_2WAY_OFFICIAL.get(label), "label_3way": SAG_3WAY_OFFICIAL.get(label),
                            "label_edumind3": SAG_3WAY_EDUMIND.get(label)})
    report = {
        "validation": validate_records(records, SHORT_ANSWER, key_fields=("split", "answer_id")),
        "by_split": {s: {"answers": sum(r["split"] == s for r in records),
                         "questions": len({r["question"] for r in records if r["split"] == s}),
                         "labels_5way": dict(Counter(r["label_5way"] for r in records if r["split"] == s))} for s in SPLITS},
        "question_overlap_train_test_ua": len({r["question"] for r in records if r["split"] == "train"} & {r["question"] for r in records if r["split"] == "test_ua"}),
        "question_overlap_train_other_tests": len({r["question"] for r in records if r["split"] == "train"} & {r["question"] for r in records if r["split"] in ("test_uq", "test_ud")}),
        "note": "test_ua shares questions with train by design (unseen answers); test_uq and test_ud should share none.",
    }
    return records, report
