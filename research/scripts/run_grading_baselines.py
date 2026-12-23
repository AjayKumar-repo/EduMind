"""Grading baselines on SciEntsBank, following protocols/grading_baselines.md.  Run from research/:
    python -m scripts.run_grading_baselines --stage dev     # make the dev split, select settings, write the choice file
    python -m scripts.run_grading_baselines --stage test    # once: refit on train, evaluate on the official test sets
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
os.environ.setdefault("HF_HUB_OFFLINE", "1")

import numpy as np  # noqa: E402

from edumind_research.data.splits import scientsbank_dev_split  # noqa: E402
from edumind_research.evaluation.metrics import bootstrap, point_metrics  # noqa: E402
from edumind_research.grading.baselines import Baseline  # noqa: E402
from edumind_research.reproducibility import set_seed, sha256_file, write_environment  # noqa: E402
from edumind_research.settings import RESEARCH_ROOT, load_config, path, save_resolved_config  # noqa: E402

SPLIT_SEED = 20261211
SCHEMES = {"5way": ("label_5way", ("correct", "partially_correct_incomplete", "contradictory", "irrelevant", "non_domain")),
           "3way": ("label_3way", ("correct", "contradictory", "incorrect")),
           "2way": ("label_2way", ("correct", "incorrect")),
           "edumind3": ("label_edumind3", ("correct", "partial", "misunderstood"))}
KINDS = ("B0", "B1", "B2", "B3")
GRID = [(C, w) for C in (0.01, 0.1, 1.0, 10.0) for w in (None, "balanced")]
TESTS = ("test_ua", "test_uq", "test_ud")


def load_records(config):
    file = path(config, "data_processed") / "scientsbank_processed.jsonl"
    rows = [json.loads(line) for line in open(file, encoding="utf-8")]
    return rows, sha256_file(file)


def embedding_sims(rows, cache: Path) -> np.ndarray:
    """Cosine(student, reference) and cosine(student, question) with all-MiniLM-L6-v2, cached by text hash."""
    store = dict(np.load(cache, allow_pickle=True).item()) if cache.exists() else {}
    texts = sorted({t for r in rows for t in (r["student_answer"], r["reference_answer"], r["question"])})
    key = lambda t: hashlib.sha1(t.encode("utf-8")).hexdigest()
    todo = [t for t in texts if key(t) not in store]
    if todo:
        from sentence_transformers import SentenceTransformer
        model = SentenceTransformer("all-MiniLM-L6-v2", device="cpu")
        for t, v in zip(todo, model.encode(todo, batch_size=64, normalize_embeddings=True, show_progress_bar=False)):
            store[key(t)] = v.astype(np.float32)
        cache.parent.mkdir(parents=True, exist_ok=True)
        np.save(cache, store, allow_pickle=True)
    e = lambda t: store[key(t)]
    return np.array([[float(e(r["student_answer"]) @ e(r["reference_answer"])), float(e(r["student_answer"]) @ e(r["question"]))] for r in rows])


def run_dev(config, rows, data_hash, out_dir: Path):
    train = [r for r in rows if r["split"] == "train"]
    split_file = path(config, "data_splits") / "scientsbank_dev_v1.json"
    if split_file.exists():
        split = json.loads(split_file.read_text(encoding="utf-8"))
    else:
        split = scientsbank_dev_split(train, SPLIT_SEED)
        split["source_sha256"] = data_hash
        split_file.parent.mkdir(parents=True, exist_ok=True)
        split_file.write_text(json.dumps(split, indent=1), encoding="utf-8")
    by_id = {r["answer_id"]: r for r in train}
    parts = {name: [by_id[i] for i in split[name]] for name in ("fit", "dev_ua", "dev_uq")}
    sims = {name: embedding_sims(part, path(config, "data_interim") / "minilm_embeddings.npy") for name, part in parts.items()}
    print({k: len(v) for k, v in parts.items()}, "questions held out:", len(split["uq_questions"]))

    dev_results, choice = {}, {}
    for scheme, (field, labels) in SCHEMES.items():
        for kind in KINDS:
            grid = [(None, None)] if kind == "B0" else GRID
            scores = []
            for C, w in grid:
                model = Baseline(kind, C or 1.0, w).fit(parts["fit"], [r[field] for r in parts["fit"]], sims["fit"])
                s = {d: point_metrics([r[field] for r in parts[d]], model.predict(parts[d], sims[d]), labels)["macro_f1"] for d in ("dev_ua", "dev_uq")}
                scores.append({"C": C, "class_weight": w, **s, "mean": (s["dev_ua"] + s["dev_uq"]) / 2})
            best = max(s["mean"] for s in scores)
            tied = [s for s in scores if s["mean"] >= best - 0.005]
            pick = sorted(tied, key=lambda s: ((s["C"] or 0), s["class_weight"] is not None))[0]
            dev_results[f"{scheme}|{kind}"] = scores
            choice[f"{scheme}|{kind}"] = {"C": pick["C"], "class_weight": pick["class_weight"], "dev_mean_macro_f1": pick["mean"]}
            print(f"{scheme:9} {kind}: C={pick['C']} weight={pick['class_weight']} dev UA={pick['dev_ua']:.3f} UQ={pick['dev_uq']:.3f}")
    stamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
    (out_dir / "grading_baselines_dev.json").write_text(json.dumps({"made": stamp, "data_sha256": data_hash, "results": dev_results}, indent=1), encoding="utf-8")
    choice_file = out_dir / "grading_baselines_choice.json"
    choice_file.write_text(json.dumps({"made": stamp, "data_sha256": data_hash, "split_sha256": sha256_file(split_file), "choice": choice}, indent=1), encoding="utf-8")
    print("choice written:", choice_file.relative_to(RESEARCH_ROOT))


def run_test(config, rows, data_hash, out_dir: Path):
    choice_file, result_file = out_dir / "grading_baselines_choice.json", out_dir / "grading_baselines_test.json"
    if not choice_file.exists():
        sys.exit("No choice file: run --stage dev first. The test sets are not touched before settings are chosen.")
    if result_file.exists():
        sys.exit(f"{result_file.name} exists: the test stage runs once and does not overwrite results.")
    choice = json.loads(choice_file.read_text(encoding="utf-8"))
    if choice["data_sha256"] != data_hash:
        sys.exit("The processed data changed since the settings were chosen.")
    train = [r for r in rows if r["split"] == "train"]
    train_keys = {(r["question"], r["student_answer"].strip().lower()) for r in train}
    cache = path(config, "data_interim") / "minilm_embeddings.npy"
    train_sims = embedding_sims(train, cache)
    tests = {t: [r for r in rows if r["split"] == t] for t in TESTS}
    test_sims = {t: embedding_sims(v, cache) for t, v in tests.items()}
    boot = config["bootstrap"]
    results, predictions = {}, {}
    for scheme, (field, labels) in SCHEMES.items():
        for kind in KINDS:
            c = choice["choice"][f"{scheme}|{kind}"]
            model = Baseline(kind, c["C"] or 1.0, c["class_weight"]).fit(train, [r[field] for r in train], train_sims)
            for t, part in tests.items():
                pred = model.predict(part, test_sims[t])
                gold = [r[field] for r in part]
                predictions[f"{scheme}|{kind}|{t}"] = dict(zip([r["answer_id"] for r in part], pred))
                m = point_metrics(gold, pred, labels)
                m["macro_f1_ci"] = bootstrap(gold, pred, [r["question"] for r in part], labels, "macro_f1", boot["replicates"], config["seed"], boot["confidence"])
                results[f"{scheme}|{kind}|{t}"] = m
                if t == "test_ua":
                    keep = [i for i, r in enumerate(part) if (r["question"], r["student_answer"].strip().lower()) not in train_keys]
                    m2 = point_metrics([gold[i] for i in keep], [pred[i] for i in keep], labels)
                    results[f"{scheme}|{kind}|test_ua_dedup"] = m2
            print(f"{scheme:9} {kind}: " + "  ".join(f"{t[5:].upper()} {results[f'{scheme}|{kind}|{t}']['macro_f1']:.3f}" for t in TESTS))
    stamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
    result_file.write_text(json.dumps({"made": stamp, "data_sha256": data_hash, "choice_sha256": sha256_file(choice_file), "results": results}, indent=1), encoding="utf-8")
    (path(config, "experiments") / "predictions" / "grading_baselines_test.json").write_text(json.dumps(predictions), encoding="utf-8")
    print("results written:", result_file.relative_to(RESEARCH_ROOT))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--stage", choices=("dev", "test"), required=True)
    args = parser.parse_args()
    config = load_config()
    set_seed(config["seed"])
    for sub in ("raw_results", "predictions", "logs"):
        (path(config, "experiments") / sub).mkdir(parents=True, exist_ok=True)
    save_resolved_config({**config, "experiment": "grading_baselines", "stage": args.stage, "split_seed": SPLIT_SEED,
                          "grid": GRID, "protocol": "protocols/grading_baselines.md"}, f"grading_baselines_{args.stage}")
    write_environment(RESEARCH_ROOT.parent, path(config, "experiments") / "logs" / f"grading_baselines_{args.stage}_environment.json")
    rows, data_hash = load_records(config)
    out_dir = path(config, "experiments") / "raw_results"
    (run_dev if args.stage == "dev" else run_test)(config, rows, data_hash, out_dir)


if __name__ == "__main__":
    main()
