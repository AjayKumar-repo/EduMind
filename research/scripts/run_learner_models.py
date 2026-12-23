"""Learner models on ASSISTments (RQ1). Run from research/:
    python scripts/run_learner_models.py --stage dev     # fit on train, choose settings on validation, write choice.json
    python scripts/run_learner_models.py --stage test    # once: frozen settings on the test learners, settings A and B

Grids and the choice rule are fixed in protocols/learner_modelling_plan.md section 11. Test learners are never loaded here.
"""
from __future__ import annotations

import argparse
import hashlib
import itertools
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import pandas as pd  # noqa: E402

from edumind_research.learner_model.bkt import BKT  # noqa: E402
from edumind_research.learner_model.elo import Elo  # noqa: E402
from edumind_research.learner_model.exponential_model import ExponentialModel  # noqa: E402
from edumind_research.evaluation.metrics import holm  # noqa: E402
from edumind_research.learner_model.exponential_model import app_level  # noqa: E402
from edumind_research.learner_model.prediction import (learner_bootstrap, paired_learner_bootstrap,  # noqa: E402
                                                       probability_metrics, reliability, run_model, sort_interactions)
from edumind_research.learner_model.splits import future_mask  # noqa: E402
from edumind_research.learner_model.reference import ItemRate, OverallRate  # noqa: E402
from edumind_research.learner_model.splits import split_hash  # noqa: E402
from edumind_research.reproducibility import sha256_file, write_environment  # noqa: E402
from edumind_research.settings import RESEARCH_ROOT  # noqa: E402

PROCESSED = RESEARCH_ROOT / "data" / "processed" / "assistments_interactions.parquet"
SPLIT = RESEARCH_ROOT / "data" / "splits" / "assistments_splits.json"
OUT = RESEARCH_ROOT / "experiments" / "raw_results" / "learner_model"
TIE = 0.001
KEEP = ("auc", "log_loss", "brier", "ece", "accuracy", "balanced_accuracy", "macro_f1", "rmse")


def load_part(df, split, part):
    return sort_interactions(df[df["user_id"].isin(set(split[part]))])


def score(model, val):
    m = probability_metrics(val["correct"], model.predict(val))
    return {k: round(m[k], 5) for k in KEEP}


def choose(rows):
    """Highest AUC; among settings within TIE of the best, the first in grid order."""
    best = max(r["metrics"]["auc"] for r in rows)
    return next(r for r in rows if r["metrics"]["auc"] >= best - TIE)


def dev() -> int:
    start = time.time()
    if (OUT / "choice.json").exists():
        print("choice.json already exists; settings are frozen, not re-tuning")
        return 1
    split = json.loads(SPLIT.read_text(encoding="utf-8"))
    if sha256_file(PROCESSED) != split["processed_sha256"] or split_hash(split) != split["split_sha256"]:
        print("processed data or split does not match its recorded hash")
        return 1
    df = pd.read_parquet(PROCESSED)
    train, val = load_part(df, split, "train"), load_part(df, split, "validation")
    del df
    print(f"train {len(train)} answers, validation {len(val)} answers")
    grids: dict = {}

    grids["R0_overall_rate"] = [{"params": {}, "metrics": score(OverallRate().fit(train), val)}]
    grids["R1_item_rate"] = [{"params": {"prior_weight": w}, "metrics": score(ItemRate(prior_weight=w).fit(train), val)}
                             for w in (1, 5, 20)]
    grids["A0_exponential_shipped"] = [{"params": ExponentialModel().params(), "metrics": score(ExponentialModel(), val)}]
    print("A0", grids["A0_exponential_shipped"][0]["metrics"]["auc"], f"{time.time() - start:.0f}s")

    rate = round(float(train["correct"].mean()), 4)
    weights = (0.05, 0.10, 0.15, 0.25, 0.35, 0.50)
    rows = []
    for gw, tw, init, mte in itertools.product(weights, weights, (0.5, rate), (1, 2)):
        m = ExponentialModel(global_weight=gw, topic_weight=tw, initial=init, min_topic_evidence=mte,
                             round_like_app=False, name="A1_exponential_tuned")
        rows.append({"params": {"global_weight": gw, "topic_weight": tw, "initial": init, "min_topic_evidence": mte},
                     "metrics": score(m, val)})
    grids["A1_exponential_tuned"] = rows
    print("A1 best", choose(rows)["metrics"]["auc"], f"{time.time() - start:.0f}s")

    rows = []
    for kg, ks, a in itertools.product((0.1, 0.2, 0.4, 0.8), (0.0, 0.2, 0.4, 0.8), (0.5, 1.0)):
        m = Elo(k_global=kg, k_skill=ks, difficulty_a=a, difficulty_b=0.05).fit(train)
        rows.append({"params": {"k_global": kg, "k_skill": ks, "difficulty_a": a, "difficulty_b": 0.05},
                     "metrics": score(m, val)})
    grids["C_elo"] = rows
    print("Elo best", choose(rows)["metrics"]["auc"], f"{time.time() - start:.0f}s")

    bkt = BKT(min_answers=200).fit(train)
    grids["B_bkt"] = [{"params": {"min_answers": 200, "max_guess": 0.49, "max_slip": 0.49}, "metrics": score(bkt, val)}]
    print("BKT", grids["B_bkt"][0]["metrics"]["auc"], f"{time.time() - start:.0f}s")

    OUT.mkdir(parents=True, exist_ok=True)
    made = datetime.now(timezone.utc).isoformat(timespec="seconds")
    (OUT / "bkt_parameters_train.json").write_text(json.dumps(bkt.params(), indent=1, default=str), encoding="utf-8")
    (OUT / "learner_models_dev.json").write_text(json.dumps(
        {"made": made, "split_sha256": split["split_sha256"], "processed_sha256": split["processed_sha256"],
         "train_answers": len(train), "validation_answers": len(val), "grids": grids}, indent=1), encoding="utf-8")
    choice = {"made": made, "rule": f"highest validation AUC; ties within {TIE} -> first in grid order",
              "split_sha256": split["split_sha256"], "processed_sha256": split["processed_sha256"],
              "models": {name: {"params": choose(rows)["params"], "validation": choose(rows)["metrics"]}
                         for name, rows in grids.items()},
              "D_confidence_aware": {"params": "A1 chosen weights; confidence sources calibrated later on SciEntsBank dev"}}
    choice_file = OUT / "choice.json"
    if choice_file.exists():
        print("choice.json already exists; not overwriting")
        return 1
    choice_file.write_text(json.dumps(choice, indent=1), encoding="utf-8")
    write_environment(RESEARCH_ROOT.parent, OUT / "environment_dev.json")
    digest = hashlib.sha256(choice_file.read_bytes()).hexdigest()
    print(json.dumps({k: v for k, v in choice["models"].items()}, indent=1))
    print(f"choice.json sha256 {digest}  ({time.time() - start:.0f}s)")
    return 0


def build_models(choice, train):
    c = choice["models"]
    a1 = c["A1_exponential_tuned"]["params"]
    return [
        OverallRate().fit(train),
        ItemRate(**c["R1_item_rate"]["params"]).fit(train),
        ExponentialModel(),
        ExponentialModel(**a1, round_like_app=False, name="A1_exponential_tuned"),
        BKT(**c["B_bkt"]["params"]).fit(train),
        Elo(**c["C_elo"]["params"]).fit(train),
    ]


def evaluate(pred: pd.DataFrame, names, replicates: int) -> dict:
    """Overall metrics with learner-bootstrap AUC intervals, and paired AUC differences against A0 (Holm-corrected)."""
    out = {"answers": len(pred) // len(names), "learners": int(pred["user_id"].nunique()), "models": {}, "vs_A0": {}}
    base = pred[pred.model == "A0_exponential_shipped"]
    for name in names:
        part = pred[pred.model == name]
        m = {k: round(v, 5) for k, v in probability_metrics(part["correct"], part["p_correct"]).items()}
        m["auc_ci"] = learner_bootstrap(part["correct"], part["p_correct"], part["user_id"], replicates=replicates)
        out["models"][name] = m
    for name in names:
        if name in ("A0_exponential_shipped", "R0_overall_rate"):
            continue
        part = pred[pred.model == name]
        out["vs_A0"][name] = paired_learner_bootstrap(base["correct"].to_numpy(), base["p_correct"].to_numpy(),
                                                      part["p_correct"].to_numpy(), base["user_id"].to_numpy(),
                                                      replicates=replicates)
    adjusted = holm({k: v["p_value"] for k, v in out["vs_A0"].items()})
    for k in out["vs_A0"]:
        out["vs_A0"][k]["p_holm"] = adjusted[k]
    return out


def test(replicates: int) -> int:
    start = time.time()
    choice_file = OUT / "choice.json"
    if not choice_file.exists():
        print("no choice.json: run --stage dev first")
        return 1
    result_file = OUT / "learner_models_test.json"
    if result_file.exists():
        print("test results already exist; the test set is evaluated once")
        return 1
    choice = json.loads(choice_file.read_text(encoding="utf-8"))
    split = json.loads(SPLIT.read_text(encoding="utf-8"))
    if (sha256_file(PROCESSED) != split["processed_sha256"] or split_hash(split) != split["split_sha256"]
            or choice["split_sha256"] != split["split_sha256"]):
        print("data, split or choice file do not match their recorded hashes")
        return 1
    df = pd.read_parquet(PROCESSED)
    train, test_df = load_part(df, split, "train"), load_part(df, split, "test")
    del df
    models = build_models(choice, train)
    names = [m.name for m in models]
    print(f"models fitted on train ({time.time() - start:.0f}s); test {len(test_df)} answers")
    pred = pd.concat([run_model(m, test_df) for m in models], ignore_index=True)
    a0 = pred[pred.model == "A0_exponential_shipped"]
    lengths = test_df["learner_answers"].to_numpy()
    scored_b = future_mask(test_df, split["future_setting"]["warmup_fraction"])
    pred["learner_answers"] = list(lengths) * len(models)
    pred["scored_setting_B"] = list(scored_b) * len(models)

    results = {"made": datetime.now(timezone.utc).isoformat(timespec="seconds"),
               "choice_sha256": hashlib.sha256(choice_file.read_bytes()).hexdigest(),
               "split_sha256": split["split_sha256"], "processed_sha256": split["processed_sha256"],
               "replicates": replicates, "models": names}
    results["setting_A_unseen_learners"] = evaluate(pred, names, replicates)
    print(f"setting A done ({time.time() - start:.0f}s)")
    results["setting_B_future_answers"] = evaluate(pred[pred.scored_setting_B], names, replicates)
    print(f"setting B done ({time.time() - start:.0f}s)")

    windows, activity, skills, calib = {}, {}, [], {}
    bins = [(1, 9, "under_10"), (10, 49, "10_to_49"), (50, 10**9, "50_plus")]
    for name in names:
        part = pred[pred.model == name]
        windows[name] = {f"first_{w}": (probability_metrics(q["correct"], q["p_correct"]) if len(q) >= 200 else None)
                         for w in (5, 10, 20, 50) for q in [part[part.position < w]]}
        activity[name] = {label: probability_metrics(q["correct"], q["p_correct"]) for lo, hi, label in bins
                          for q in [part[(part.learner_answers >= lo) & (part.learner_answers <= hi)]] if len(q) >= 200}
        for skill, q in part.groupby("skill_id"):
            if len(q) >= 50 and 0 < q["correct"].sum() < len(q):
                m = probability_metrics(q["correct"], q["p_correct"])
                skills.append({"model": name, "skill_id": skill, "answers": len(q), "auc": round(m["auc"], 4),
                               "log_loss": round(m["log_loss"], 4), "correct_rate": round(m["positive_rate"], 4)})
        calib[name] = reliability(part["correct"], part["p_correct"])
    results["windows_setting_A"] = windows
    results["learner_activity_setting_A"] = activity
    results["calibration_bins_setting_A"] = calib

    # The app's level label before each answer (approximation: the ability A0 used for the prediction, and the
    # learner's answer count as evidence) against how often the answer was right.
    levels = [app_level(p, pos) for p, pos in zip(a0["p_correct"], a0["position"])]
    lv = pd.DataFrame({"level": levels, "correct": a0["correct"].to_numpy()})
    results["app_levels_setting_A"] = {k: {"answers": int(len(g)), "correct_rate": round(float(g["correct"].mean()), 4)}
                                       for k, g in lv.groupby("level")}

    OUT.mkdir(parents=True, exist_ok=True)
    pred.to_parquet(OUT / "learner_state_predictions.parquet", index=False)
    pd.DataFrame(skills).to_csv(OUT / "per_skill_results.csv", index=False)
    rows = []
    for setting in ("setting_A_unseen_learners", "setting_B_future_answers"):
        for name, m in results[setting]["models"].items():
            rows.append({"setting": setting, "model": name, **{k: m[k] for k in KEEP},
                         "auc_low": round(m["auc_ci"]["low"], 4), "auc_high": round(m["auc_ci"]["high"], 4)})
    pd.DataFrame(rows).to_csv(OUT / "model_comparison.csv", index=False)
    wrows = [{"model": n, "window": w, **({k: round(v[k], 4) for k in ("n", "auc", "log_loss", "ece")} if v else {})}
             for n, ws in windows.items() for w, v in ws.items()]
    pd.DataFrame(wrows).to_csv(OUT / "interaction_window_results.csv", index=False)
    results["predictions_sha256"] = sha256_file(OUT / "learner_state_predictions.parquet")
    result_file.write_text(json.dumps(results, indent=1, default=float), encoding="utf-8")
    write_environment(RESEARCH_ROOT.parent, OUT / "environment_test.json")
    for setting in ("setting_A_unseen_learners", "setting_B_future_answers"):
        print(setting)
        for name, m in results[setting]["models"].items():
            vs = results[setting]["vs_A0"].get(name)
            extra = f"  vs A0 {vs['difference']:+.4f} p_holm={vs['p_holm']:.2g}" if vs else ""
            print(f"  {name:24} AUC {m['auc']:.4f} [{m['auc_ci']['low']:.4f}, {m['auc_ci']['high']:.4f}] "
                  f"logloss {m['log_loss']:.4f} ECE {m['ece']:.4f}{extra}")
    print(f"wrote {result_file.relative_to(RESEARCH_ROOT)} ({time.time() - start:.0f}s)")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--stage", choices=["dev", "test"], required=True)
    parser.add_argument("--replicates", type=int, default=2000)
    args = parser.parse_args()
    return dev() if args.stage == "dev" else test(args.replicates)


if __name__ == "__main__":
    raise SystemExit(main())
