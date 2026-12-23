"""The dataset registry: one entry per dataset from config/datasets.yaml, with local files checked and checksummed.
Writes reports/dataset_inventory.csv and reports/dataset_licence_audit.md. Downloads nothing."""
from __future__ import annotations

import csv
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

import yaml

from ..reproducibility import sha256_file
from ..settings import CONFIG_DIR, RESEARCH_ROOT

USABLE_LICENCE_STATUSES = {"verified_official_site", "verified_on_mirror_card", "verified_manually"}


@dataclass
class DatasetEntry:
    name: str
    task: str
    source_url: str
    version: str
    licence: str
    licence_status: str
    citation: str
    status: str
    notes: str = ""
    local_files: list[str] = field(default_factory=list)
    files: list[dict] = field(default_factory=list)   # filled by check_files()

    @property
    def usable_for_publication(self) -> bool:
        """A dataset enters the publication pipeline only if it is on disk and its licence has been verified."""
        return self.status == "available" and self.licence_status in USABLE_LICENCE_STATUSES and all(f["exists"] for f in self.files)

    def check_files(self, with_checksums: bool = True) -> None:
        self.files = []
        for rel in self.local_files:
            p = (RESEARCH_ROOT / rel).resolve()
            info = {"path": str(p), "exists": p.exists(), "bytes": p.stat().st_size if p.exists() else None}
            if with_checksums and p.exists():
                info["sha256"] = sha256_file(p)
            self.files.append(info)


def load_registry(config_file: Path | None = None) -> dict[str, DatasetEntry]:
    raw = yaml.safe_load(Path(config_file or CONFIG_DIR / "datasets.yaml").read_text(encoding="utf-8"))["datasets"]
    keys = DatasetEntry.__dataclass_fields__
    return {name: DatasetEntry(name=name, **{k: v for k, v in entry.items() if k in keys}) for name, entry in raw.items()}


def write_reports(registry: dict[str, DatasetEntry], reports_dir: Path) -> tuple[Path, Path]:
    reports_dir.mkdir(parents=True, exist_ok=True)
    inventory = reports_dir / "dataset_inventory.csv"
    with open(inventory, "w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["dataset", "task", "status", "licence", "licence_status", "usable_for_publication", "file", "exists", "bytes", "sha256", "checked_on"])
        for entry in registry.values():
            for f in entry.files or [{"path": "", "exists": False, "bytes": None}]:
                writer.writerow([entry.name, entry.task, entry.status, entry.licence, entry.licence_status, entry.usable_for_publication,
                                 f["path"], f["exists"], f["bytes"], f.get("sha256", ""), date.today().isoformat()])
    audit = reports_dir / "dataset_licence_audit.md"
    lines = ["# Dataset licence audit", "", f"Generated {date.today().isoformat()} from config/datasets.yaml. A dataset is blocked from the publication pipeline until its licence status is verified.", "",
             "| Dataset | Licence | Licence status | Data status | Usable for publication |", "|---|---|---|---|---|"]
    lines += [f"| {e.name} | {e.licence} | {e.licence_status} | {e.status} | {'yes' if e.usable_for_publication else 'no'} |" for e in registry.values()]
    lines += ["", "## Notes", ""] + [f"- **{e.name}**: {e.notes}" for e in registry.values() if e.notes]
    audit.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return inventory, audit
