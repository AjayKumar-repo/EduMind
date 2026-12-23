"""Writes reports/model_d_results.md from experiments/raw_results/learner_model/{confidence_calibration,model_d_replay}.json.
Run from research/: python scripts/report_model_d.py"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from edumind_research.settings import RESEARCH_ROOT  # noqa: E402

OUT = RESEARCH_ROOT / "experiments" / "raw_results" / "learner_model"
LABELS = {"R1_item_rate": "Item correct-rate", "A0_exponential_shipped": "A0 EduMind as shipped",
          "A1_exponential_tuned": "A1 EduMind rule, tuned", "B_bkt": "B BKT", "C_elo": "C Elo",
          "D_c_S1": "D, confidence S1 (B3 probability)", "D_c_S2": "D, confidence S2 (agreement with B3)",
          "D_c_S3": "D, confidence S3 (rubric completeness)", "D_c_S4": "D, confidence S4 (hybrid)",
          "D_c_oracle_B3": "D, oracle confidence (ceiling)", "D_c_oracle_G1": "D, oracle confidence (ceiling)"}
CLEAN_TEST_AUC = {"A0_exponential_shipped": 0.698, "A1_exponential_tuned": 0.706, "B_bkt": 0.727, "C_elo": 0.757}


def main() -> None:
    cal = json.loads((OUT / "confidence_calibration.json").read_text(encoding="utf-8"))
    rep = json.loads((OUT / "model_d_replay.json").read_text(encoding="utf-8"))
    L = ["# Model D: confidence-aware learner model under grading errors", "",
         f"Generated from `confidence_calibration.json` and `model_d_replay.json` (made {rep['made']}). Design fixed in "
         "`protocols/learner_modelling_plan.md` section 12. SciEntsBank test answers were not used. Scores use the true labels "
         "of the 625 ASSISTments test learners; models update on the borrowed grader verdicts.", "",
         "## Graders and confidence sources (SciEntsBank dev, 1,524 answers, out-of-fold)", "",
         "| Grader | Accuracy | Marks correct answers correct | Accepts wrong answers |", "|---|---|---|---|"]
    for g, v in cal["graders"].items():
        L.append(f"| {g} | {v['accuracy']:.3f} | {v['accept_correct']:.3f} | {v['accept_wrong']:.3f} |")
    L += ["", "| Confidence source | Grader | AUC for a right verdict | ECE | Brier |", "|---|---|---|---|---|"]
    for name, v in cal["confidence_sources"].items():
        if "oracle" in name:
            continue
        L.append(f"| {name} | {v['grader']} | {v['auc_for_right_verdict']:.3f} | {v['ece']:.3f} | {v['brier']:.3f} |")
    for g, v in rep["graders"].items():
        agree = [p["graded_agreement_with_truth"] for p in v["per_seed"]]
        L += ["", f"## Replay with grader {g}", "",
              f"The grader's verdict matched the truth on {min(agree):.3f}-{max(agree):.3f} of ASSISTments answers (3 seeds). "
              "Mean over 3 seeds; AUC interval and D-vs-A1 tests from the first seed (learner bootstrap, Holm-corrected).", ""]
        for setting, title in (("setting_A", "Setting A, unseen learners"), ("setting_B", "Setting B, later answers")):
            first = v["per_seed"][0][setting]
            L += [f"### {title}", "", "| Model | AUC | AUC 95% CI (seed 1) | Log loss | ECE | AUC with true grading (setting A) |",
                  "|---|---|---|---|---|---|"]
            for name, m in v["mean_over_seeds"][setting].items():
                ci = first[name]["auc_ci"]
                clean = CLEAN_TEST_AUC.get(name, "") if setting == "setting_A" else ""
                L.append(f"| {LABELS[name]} | {m['auc']:.3f} | [{ci['low']:.3f}, {ci['high']:.3f}] | {m['log_loss']:.3f} | "
                         f"{m['ece']:.3f} | {clean} |")
            L += ["", "| D versus A1 (same weights, same grader) | AUC difference [95% CI] | p (Holm) |", "|---|---|---|"]
            for name, t in first["D_vs_A1"].items():
                p = f"{t['p_holm']:.3g}" if t["p_holm"] > 0 else f"< {2 * len(first['D_vs_A1']) / t['replicates']:.3g}"
                L.append(f"| {LABELS[name]} | {t['difference']:+.3f} [{t['low']:+.3f}, {t['high']:+.3f}] | {p} |")
            L.append("")
    L += ["## Limits", "",
          "- Grading outcomes are borrowed from science short answers and attached to maths answers by gold label only, so "
          "grading errors are independent of the learner and the skill. Real errors may cluster.",
          "- The replay is binary: a G1 verdict of 'partial' counts as not correct (0), whereas the app records 0.5. The G1 rows therefore describe a binary version of EduMind's update, not the app exactly.",
          "- 88 of the 1,524 dev answers were also among the 300 training answers used to choose G1's rule in December, so G1's dev rates may be slightly optimistic.",
          "- D uses A1's weights, chosen with correct labels; nothing was re-tuned for noise.",
          "- BKT and Elo were refitted on noisy training labels but received no confidence; a confidence-aware BKT or Elo was not tested."]
    target = RESEARCH_ROOT / "reports" / "model_d_results.md"
    target.parent.mkdir(exist_ok=True)
    target.write_text("\n".join(L) + "\n", encoding="utf-8")
    print("wrote", target.relative_to(RESEARCH_ROOT))


if __name__ == "__main__":
    main()
