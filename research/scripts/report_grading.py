"""Writes reports/grading_results.md and tables/grading_baselines_test.csv from the raw result files (no hand-typed numbers).
Run from research/:  python -m scripts.report_grading"""
from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from edumind_research.settings import RESEARCH_ROOT  # noqa: E402

RAW = RESEARCH_ROOT / "experiments" / "raw_results"
SCHEMES = {"5way": "5-way (official)", "3way": "3-way (official)", "2way": "2-way (official)", "edumind3": "EduMind-3 (own mapping)"}
NAMES = {"B0": "B0 majority", "B1": "B1 lexical", "B2": "B2 lexical + semantic", "B3": "B3 + answer words"}
TESTS = (("test_ua", "UA"), ("test_ua_dedup", "UA without 24 duplicates"), ("test_uq", "UQ"), ("test_ud", "UD"))


def main():
    base = json.loads((RAW / "grading_baselines_test.json").read_text(encoding="utf-8"))
    res = base["results"]
    lines = ["# Grading results on the official SciEntsBank test sets", "",
             f"Generated from `experiments/raw_results/grading_baselines_test.json` (made {base['made']}). Protocol: `protocols/grading_baselines.md`. "
             "Macro-F1 with 95% bootstrap interval over questions; weighted F1 (SemEval-2013 ranking metric) in the second table. "
             "Settings were chosen on development data carved from train; each test set was evaluated once.", ""]
    rows_csv = []
    for scheme, title in SCHEMES.items():
        lines += [f"## {title}", "", "| Baseline | " + " | ".join(t for _, t in TESTS) + " |", "|---|" + "---|" * len(TESTS)]
        for kind, name in NAMES.items():
            cells = []
            for t, _ in TESTS:
                m = res[f"{scheme}|{kind}|{t}"]
                ci = m.get("macro_f1_ci")
                cells.append(f"{m['macro_f1']:.3f}" + (f" [{ci['low']:.2f}, {ci['high']:.2f}]" if ci else ""))
                rows_csv.append([scheme, kind, t, m["n"], round(m["macro_f1"], 4), round(m["weighted_f1"], 4), round(m["accuracy"], 4), round(m["kappa"], 4),
                                 round(ci["low"], 4) if ci else "", round(ci["high"], 4) if ci else ""])
            lines.append(f"| {name} | " + " | ".join(cells) + " |")
        lines.append("")
    lines += ["## Weighted F1 (for comparison with published SemEval-2013 results)", "", "| Scheme | Baseline | UA | UQ | UD |", "|---|---|---|---|---|"]
    for scheme in SCHEMES:
        for kind in ("B2", "B3"):
            lines.append(f"| {SCHEMES[scheme]} | {NAMES[kind]} | " + " | ".join(f"{res[f'{scheme}|{kind}|{t}']['weighted_f1']:.3f}" for t in ("test_ua", "test_uq", "test_ud")) + " |")
    llm = RAW / "llm_graders_official.json"
    lines += ["", "## Language-model graders (G0, G1 + R2)", ""]
    if llm.exists():
        data = json.loads(llm.read_text(encoding="utf-8"))["results"]
        lines += ["| Test set | G0 EduMind-3 macro-F1 | G1 EduMind-3 macro-F1 | B3 EduMind-3 macro-F1 | G0 2-way | G1 2-way | B3 2-way |", "|---|---|---|---|---|---|---|"]
        for t, label in (("test_ua", "UA"), ("test_uq", "UQ"), ("test_ud", "UD")):
            r = data.get(t, {})
            if "status" in r or not r:
                lines.append(f"| {label} | not complete | | | | | |")
                continue
            lines.append(f"| {label} | {r['G0']['edumind3']['macro_f1']:.3f} | {r['G1']['edumind3']['macro_f1']:.3f} | {res[f'edumind3|B3|{t}']['macro_f1']:.3f} | "
                         f"{r['G0']['2way']['macro_f1']:.3f} | {r['G1']['2way']['macro_f1']:.3f} | {res[f'2way|B3|{t}']['macro_f1']:.3f} |")
    else:
        lines.append("Not run yet (about 6 hours per grader on this laptop; see `protocols/llm_graders_official.md`).")
    (RESEARCH_ROOT / "reports").mkdir(exist_ok=True)
    (RESEARCH_ROOT / "reports" / "grading_results.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    (RESEARCH_ROOT / "tables").mkdir(exist_ok=True)
    with open(RESEARCH_ROOT / "tables" / "grading_baselines_test.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["scheme", "baseline", "test_set", "n", "macro_f1", "weighted_f1", "accuracy", "kappa", "macro_f1_ci_low", "macro_f1_ci_high"])
        w.writerows(rows_csv)
    print("wrote reports/grading_results.md and tables/grading_baselines_test.csv")


if __name__ == "__main__":
    main()
