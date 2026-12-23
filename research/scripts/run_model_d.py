"""Model D: calibrated grading confidence and the noisy-grading replay (protocols/learner_modelling_plan.md section 12).
Run from research/:
    python -m scripts.run_model_d --pool     # B3 + G1 on SciEntsBank dev answers -> calibrated confidences (needs --dev-g1 run)
    python -m scripts.run_model_d --replay   # ASSISTments with borrowed grading outcomes; scored on true test labels
SciEntsBank test answers are never used here.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
os.environ.setdefault("HF_HUB_OFFLINE", "1")

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from edumind_research.evaluation.metrics import holm  # noqa: E402
from edumind_research.grading.baselines import Baseline  # noqa: E402
from edumind_research.learner_model.bkt import BKT  # noqa: E402
from edumind_research.learner_model.confidence import SOURCES, borrow, calibrate, completeness  # noqa: E402
from edumind_research.learner_model.elo import Elo  # noqa: E402
from edumind_research.learner_model.exponential_model import ExponentialModel, confidence_aware  # noqa: E402
from edumind_research.learner_model.prediction import (learner_bootstrap, paired_learner_bootstrap,  # noqa: E402
                                                       probability_metrics, sort_interactions)
from edumind_research.learner_model.reference import ItemRate  # noqa: E402
from edumind_research.learner_model.splits import future_mask, split_hash  # noqa: E402
from edumind_research.reproducibility import sha256_file, write_environment  # noqa: E402
from edumind_research.settings import RESEARCH_ROOT, load_config, path  # noqa: E402

OUT = RESEARCH_ROOT / "experiments" / "raw_results" / "learner_model"
POOL = OUT / "confidence_pool.parquet"
SEEDS = (20261214, 20261215, 20261216)


def build_pool() -> int:
    from scripts.run_grading_baselines import embedding_sims
    from scripts.run_llm_graders import Cache
    from backend import grading

    config = load_config()
    rows = [json.loads(l) for l in open(path(config, "data_processed") / "scientsbank_processed.jsonl", encoding="utf-8")]
    split = json.loads((path(config, "data_splits") / "scientsbank_dev_v1.json").read_text(encoding="utf-8"))
    choice = json.loads((RESEARCH_ROOT / "experiments" / "raw_results" / "grading_baselines_choice.json").read_text(encoding="utf-8"))
    c = choice["choice"]["2way|B3"]
    by_id = {r["answer_id"]: r for r in rows if r["split"] == "train"}
    fit = [by_id[i] for i in split["fit"]]
    dev = [{**by_id[i], "dev_part": part} for part in ("dev_ua", "dev_uq") for i in split[part]]
    emb = path(config, "data_interim") / "minilm_embeddings.npy"
    b3 = Baseline("B3", c["C"], c["class_weight"]).fit(fit, [r["label_2way"] for r in fit], embedding_sims(fit, emb))
    p_b3 = b3.predict_proba(dev, embedding_sims(dev, emb))
    cache = Cache(RESEARCH_ROOT / "experiments" / "raw_results" / "llm_graders_cache.jsonl")
    missing = [r["answer_id"] for r in dev if f"dev|G1|{r['dev_part']}|{r['answer_id']}" not in cache.data]
    if missing:
        print(f"G1 has not graded {len(missing)} dev answers yet; run scripts.run_llm_graders --dev-g1 first")
        return 1
    recs = []
    for r, p in zip(dev, p_b3):
        out = cache.data[f"dev|G1|{r['dev_part']}|{r['answer_id']}"]
        error = "error" in out
        v = "misunderstood" if error else grading.verdict(out, grading.RULE)
        recs.append({"answer_id": r["answer_id"], "question": r["question"], "dev_part": r["dev_part"],
                     "gold": int(r["label_2way"] == "correct"), "p_b3": float(p), "g1_verdict": int(v == "correct"),
                     "g1_error": int(error), "completeness": 0.0 if error else completeness(out),
                     "contradicts": 0 if error else int(bool(out.get("contradicts")))})
    pool = calibrate(pd.DataFrame(recs))
    report = {"made": datetime.now(timezone.utc).isoformat(timespec="seconds"), "answers": len(pool),
              "b3_settings": c, "g1_errors": int(pool["g1_error"].sum()), "graders": {}, "confidence_sources": {}}
    for grader, spec in SOURCES.items():
        v, gold = pool[spec["verdict"]], pool["gold"]
        report["graders"][grader] = {"accuracy": round(float((v == gold).mean()), 4),
                                     "accept_correct": round(float(v[gold == 1].mean()), 4),
                                     "accept_wrong": round(float(v[gold == 0].mean()), 4)}
        for col in spec["confidences"]:
            m = probability_metrics(pool[spec["right"]], pool[col].clip(1e-6, 1 - 1e-6))
            report["confidence_sources"][col] = {"grader": grader, "mean_c": round(float(pool[col].mean()), 4),
                                                 "auc_for_right_verdict": round(m["auc"], 4), "ece": round(m["ece"], 4),
                                                 "brier": round(m["brier"], 4)}
    OUT.mkdir(parents=True, exist_ok=True)
    pool.to_parquet(POOL, index=False)
    report["pool_sha256"] = sha256_file(POOL)
    (OUT / "confidence_calibration.json").write_text(json.dumps(report, indent=1), encoding="utf-8")
    print(json.dumps(report, indent=1))
    return 0


def replay(replicates: int) -> int:
    start = time.time()
    target = OUT / "model_d_replay.json"
    if target.exists():
        print("replay results already exist; not overwriting")
        return 1
    calib = json.loads((OUT / "confidence_calibration.json").read_text(encoding="utf-8"))
    if sha256_file(POOL) != calib["pool_sha256"]:
        print("confidence pool changed since calibration")
        return 1
    pool = pd.read_parquet(POOL)
    choice = json.loads((OUT / "choice.json").read_text(encoding="utf-8"))
    split = json.loads((RESEARCH_ROOT / "data" / "splits" / "assistments_splits.json").read_text(encoding="utf-8"))
    processed = RESEARCH_ROOT / "data" / "processed" / "assistments_interactions.parquet"
    if sha256_file(processed) != split["processed_sha256"] or split_hash(split) != split["split_sha256"]:
        print("ASSISTments data or split changed")
        return 1
    df = sort_interactions(pd.read_parquet(processed))
    df = df[df["user_id"].isin(set(split["train"]) | set(split["test"]))].reset_index(drop=True)
    a1 = choice["models"]["A1_exponential_tuned"]["params"]
    results = {"made": datetime.now(timezone.utc).isoformat(timespec="seconds"), "seeds": list(SEEDS),
               "pool_sha256": calib["pool_sha256"], "choice_sha256": __import__("hashlib").sha256((OUT / "choice.json").read_bytes()).hexdigest(),
               "graders": {}}
    for grader, spec in SOURCES.items():
        per_seed = []
        for seed in SEEDS:
            noisy = borrow(df, pool, grader, seed)
            train = noisy[noisy.user_id.isin(set(split["train"]))]
            test = noisy[noisy.user_id.isin(set(split["test"]))].reset_index(drop=True)
            scored_b = future_mask(test, split["future_setting"]["warmup_fraction"])
            preds = {
                "R1_item_rate": ItemRate(**choice["models"]["R1_item_rate"]["params"]).fit(train, "graded").predict(test, "graded"),
                "A0_exponential_shipped": ExponentialModel().predict(test, "graded"),
                "A1_exponential_tuned": ExponentialModel(**a1, round_like_app=False).predict(test, "graded"),
                "B_bkt": BKT(**choice["models"]["B_bkt"]["params"]).fit(train, "graded").predict(test, "graded"),
                "C_elo": Elo(**choice["models"]["C_elo"]["params"]).fit(train, "graded").predict(test, "graded"),
            }
            for c in spec["confidences"]:
                preds[f"D_{c}"] = confidence_aware(**a1).predict(test, "graded", confidence=c)
            seed_res = {"graded_agreement_with_truth": round(float((test["graded"] == test["correct"]).mean()), 4)}
            for setting, mask in (("A", np.ones(len(test), bool)), ("B", scored_b)):
                y, users = test["correct"].to_numpy()[mask], test["user_id"].to_numpy()[mask]
                block = {name: {k: round(v, 5) for k, v in probability_metrics(y, p[mask]).items()
                                if k in ("auc", "log_loss", "brier", "ece", "accuracy")} for name, p in preds.items()}
                if seed == SEEDS[0]:
                    for name, p in preds.items():
                        block[name]["auc_ci"] = learner_bootstrap(y, p[mask], users, replicates=replicates)
                    tests = {name: paired_learner_bootstrap(y, preds["A1_exponential_tuned"][mask], preds[name][mask], users,
                                                            replicates=replicates)
                             for name in preds if name.startswith("D_")}
                    adj = holm({k: v["p_value"] for k, v in tests.items()})
                    for k in tests:
                        tests[k]["p_holm"] = adj[k]
                    block["D_vs_A1"] = tests
                seed_res[f"setting_{setting}"] = block
            per_seed.append(seed_res)
            print(f"{grader} seed {seed} done ({time.time() - start:.0f}s):",
                  {k: v["auc"] for k, v in seed_res["setting_A"].items() if isinstance(v, dict) and "auc" in v})
        mean = {}
        for setting in ("setting_A", "setting_B"):
            names = [n for n in per_seed[0][setting] if n != "D_vs_A1"]
            mean[setting] = {n: {k: round(float(np.mean([s[setting][n][k] for s in per_seed])), 5)
                                 for k in ("auc", "log_loss", "brier", "ece", "accuracy")} for n in names}
        results["graders"][grader] = {"dev_rates": calib["graders"][grader], "per_seed": per_seed, "mean_over_seeds": mean}
    target.write_text(json.dumps(results, indent=1, default=float), encoding="utf-8")
    write_environment(RESEARCH_ROOT.parent, OUT / "environment_model_d.json")
    print(f"wrote {target.relative_to(RESEARCH_ROOT)} ({time.time() - start:.0f}s)")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pool", action="store_true")
    ap.add_argument("--replay", action="store_true")
    ap.add_argument("--replicates", type=int, default=2000)
    args = ap.parse_args()
    if args.pool:
        return build_pool()
    if args.replay:
        return replay(args.replicates)
    ap.print_help()
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
