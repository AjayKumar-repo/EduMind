"""Inspect and prepare datasets.  Run from research/:
    python -m scripts.prepare_datasets --inspect                 # registry, file checks, licence audit (downloads nothing)
    python -m scripts.prepare_datasets --dataset scientsbank     # canonical records + statistics
    python -m scripts.prepare_datasets --dataset squad_v2
    python -m scripts.prepare_datasets --dataset scientsbank --dry-run
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from edumind_research.data.adapters import scientsbank, squad          # noqa: E402
from edumind_research.data.registry import load_registry, write_reports  # noqa: E402
from edumind_research.reproducibility import sha256_file                 # noqa: E402
from edumind_research.settings import RESEARCH_ROOT, load_config, path   # noqa: E402

ADAPTERS = {"scientsbank": ("short_answer_grading", lambda e: scientsbank.load(Path(e.files[0]["path"]).parent)),
            "squad_v2": ("grounded_qa_and_abstention", lambda e: squad.load(e.files[0]["path"]))}


def write_jsonl(records, target: Path) -> None:
    with open(target, "w", encoding="utf-8") as handle:
        for record in records:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--inspect", action="store_true")
    parser.add_argument("--dataset", choices=sorted(ADAPTERS))
    parser.add_argument("--dry-run", action="store_true", help="read and validate, write nothing")
    args = parser.parse_args()
    config = load_config("datasets.yaml")
    registry = load_registry()
    for entry in registry.values():
        entry.check_files(with_checksums=args.inspect)

    if args.inspect:
        inventory, audit = write_reports(registry, path(config, "reports"))
        for e in registry.values():
            print(f"{e.name:12} status={e.status:15} licence={e.licence_status:24} usable={e.usable_for_publication}")
        print("wrote", inventory.relative_to(RESEARCH_ROOT), "and", audit.relative_to(RESEARCH_ROOT))

    if args.dataset:
        entry = registry[args.dataset]
        if not entry.usable_for_publication:
            print(f"{entry.name} is not usable: status={entry.status}, licence={entry.licence_status}")
            return 1
        records, report = ADAPTERS[args.dataset][1](entry)
        report["source_files"] = {f["path"]: sha256_file(f["path"]) for f in entry.files if f["exists"]}
        print(json.dumps({k: v for k, v in report.items() if k != "source_files"}, indent=1)[:3000])
        if args.dry_run:
            print("dry run: nothing written")
            return 0
        out = path(config, "data_processed")
        out.mkdir(parents=True, exist_ok=True)
        write_jsonl(records, out / f"{args.dataset}_processed.jsonl")
        if config["storage"]["table_format"] == "parquet":
            import pandas as pd
            pd.DataFrame(records).to_parquet(out / f"{args.dataset}_processed.parquet", index=False)
        (out / f"{args.dataset}_statistics.json").write_text(json.dumps(report, indent=1), encoding="utf-8")
        if args.dataset == "scientsbank":
            with open(out / "scientsbank_label_distribution.csv", "w", newline="", encoding="utf-8") as handle:
                writer = csv.writer(handle)
                writer.writerow(["split", "label_5way", "count"])
                for split, info in report["by_split"].items():
                    for label, count in sorted(info["labels_5way"].items()):
                        writer.writerow([split, label, count])
        print("wrote", out.relative_to(RESEARCH_ROOT))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
