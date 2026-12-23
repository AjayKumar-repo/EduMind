"""Recompute the learner-model metrics from the saved predictions, check them against the run's numbers, and write
reports/learner_model_results.md. Run from research/: python scripts/report_learner_models.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import pandas as pd  # noqa: E402

from edumind_research.learner_model.prediction import probability_metrics  # noqa: E402
from edumind_research.reproducibility import sha256_file  # noqa: E402
from edumind_research.settings import RESEARCH_ROOT  # noqa: E402

OUT = RESEARCH_ROOT / "experiments" / "raw_results" / "learner_model"
LABELS = {"R0_overall_rate": "Overall correct-rate", "R1_item_rate": "Item correct-rate",
          "A0_exponential_shipped": "A0 EduMind as shipped", "A1_exponential_tuned": "A1 EduMind rule, tuned",
          "B_bkt": "B BKT", "C_elo": "C Elo"}
SETTINGS = {"setting_A_unseen_learners": "Setting A: unseen learners (all test answers)",
            "setting_B_future_answers": "Setting B: later answers (last 30% of each test learner)"}


def main() -> int:
    res = json.loads((OUT / "learner_models_test.json").read_text(encoding="utf-8"))
    pq = OUT / "learner_state_predictions.parquet"
    if sha256_file(pq) != res["predictions_sha256"]:
        print("predictions file changed since the run")
        return 1
    pred = pd.read_parquet(pq)
    checks = []
    for setting in SETTINGS:
        part = pred if setting.startswith("setting_A") else pred[pred.scored_setting_B]
        for name, m in res[setting]["models"].items():
            q = part[part.model == name]
            again = probability_metrics(q["correct"], q["p_correct"])
            for k in ("auc", "log_loss", "brier", "ece", "accuracy"):
                ok = abs(again[k] - m[k]) < 1e-4 or (again[k] != again[k] and m[k] != m[k])
                checks.append(ok)
                if not ok:
                    print(f"MISMATCH {setting} {name} {k}: {again[k]} vs {m[k]}")
    if not all(checks):
        return 1

    lines = ["# Learner modelling results (RQ1), ASSISTments 2009-2010 corrected", "",
             f"Generated from `experiments/raw_results/learner_model/learner_models_test.json` (made {res['made']}). "
             f"Protocol: `protocols/learner_modelling_plan.md`. Settings frozen in `choice.json` (SHA-256 {res['choice_sha256'][:16]}...), "
             "chosen on validation learners; the test learners were evaluated once. All metrics below were recomputed from the saved "
             f"predictions and matched the run ({len(checks)} checks). AUC intervals: 95% bootstrap over learners ({res['replicates']} replicates). "
             "Differences: paired bootstrap against A0, Holm-corrected.", ""]
    for setting, title in SETTINGS.items():
        r = res[setting]
        lines += [f"## {title}", "", f"{r['answers']} answers, {r['learners']} learners.", "",
                  "| Model | AUC [95% CI] | Log loss | Brier | ECE | Accuracy | AUC vs A0 [95% CI] | p (Holm) |",
                  "|---|---|---|---|---|---|---|---|"]
        for name, m in r["models"].items():
            vs = r["vs_A0"].get(name)
            diff = f"{vs['difference']:+.3f} [{vs['low']:+.3f}, {vs['high']:+.3f}]" if vs else ""
            p = (f"{vs['p_holm']:.3g}" if vs["p_holm"] > 0 else f"< {2 * len(r['vs_A0']) / res['replicates']:.3g}") if vs else ""
            lines.append(f"| {LABELS[name]} | {m['auc']:.3f} [{m['auc_ci']['low']:.3f}, {m['auc_ci']['high']:.3f}] | "
                         f"{m['log_loss']:.3f} | {m['brier']:.3f} | {m['ece']:.3f} | {m['accuracy']:.3f} | {diff} | {p} |")
        lines.append("")
    lines += ["## First answers of each learner (setting A)", "", "AUC on each learner's first N answers (cold start).", "",
              "| Model | " + " | ".join(f"first {w}" for w in (5, 10, 20, 50)) + " |", "|---|---|---|---|---|"]
    for name, ws in res["windows_setting_A"].items():
        cells = [f"{v['auc']:.3f} (n={v['n']})" if v else "too few" for v in ws.values()]
        lines.append(f"| {LABELS[name]} | " + " | ".join(cells) + " |")
    lines += ["", "## By learner activity (setting A)", "", "| Model | under 10 answers | 10-49 | 50+ |", "|---|---|---|---|"]
    for name, acts in res["learner_activity_setting_A"].items():
        lines.append(f"| {LABELS[name]} | " + " | ".join(
            f"{acts[k]['auc']:.3f} (n={acts[k]['n']})" if k in acts else "too few" for k in ("under_10", "10_to_49", "50_plus")) + " |")
    skills = pd.read_csv(OUT / "per_skill_results.csv")
    wide = skills.pivot_table(index="skill_id", columns="model", values="auc")
    lines += ["", "## Per skill (setting A)", "",
              f"{len(wide)} skills with at least 50 test answers (both outcomes present). Share of skills where each model has the best AUC, and median AUC:", "",
              "| Model | Best on | Median AUC |", "|---|---|---|"]
    winners = wide.drop(columns=["R0_overall_rate"], errors="ignore").idxmax(axis=1).value_counts()
    for name in wide.columns:
        if name == "R0_overall_rate":
            continue
        lines.append(f"| {LABELS[name]} | {int(winners.get(name, 0))} of {len(wide)} | {wide[name].median():.3f} |")
    lv = res["app_levels_setting_A"]
    lines += ["", "## EduMind's level labels (setting A)", "",
              "The level EduMind would show before each test answer (approximated from A0's ability and the learner's answer count), "
              "and how often that answer was right.", "", "| Level | Answers | Correct rate |", "|---|---|---|"]
    for k in ("beginner", "intermediate", "advanced"):
        if k in lv:
            lines.append(f"| {k} | {lv[k]['answers']} | {lv[k]['correct_rate']:.3f} |")
    target = RESEARCH_ROOT / "reports" / "learner_model_results.md"
    target.parent.mkdir(exist_ok=True)
    target.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("wrote", target.relative_to(RESEARCH_ROOT))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
