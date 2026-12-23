"""EduMind's language-model graders on the full official SciEntsBank test sets (protocols/llm_graders_official.md).
G0 = the earlier check (backend.learner.CHECK_PROMPT), G1 = the current rubric grader (backend.grading, rule R2).
Resumable: every reply is appended to a cache and never requested twice. Every call waits until the GPU is below the
configured temperature. Run from research/:
    python -m scripts.run_llm_graders --smoke 5            # 5 training answers, to check the setup (no test data)
    python -m scripts.run_llm_graders --run                # all test answers, both graders
    python -m scripts.run_llm_graders --analyse            # metrics from the cache
    python -m scripts.run_llm_graders --dev-g1             # G1 only, on the dev_ua/dev_uq answers (for model D calibration)
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
os.environ.setdefault("HF_HUB_OFFLINE", "1")

from backend import grading, learner, llm_config  # noqa: E402
from edumind_research.evaluation.metrics import bootstrap, mcnemar, point_metrics  # noqa: E402
from edumind_research.reproducibility import sha256_file, write_environment  # noqa: E402
from edumind_research.settings import load_config, path, save_resolved_config  # noqa: E402

TESTS = ("test_ua", "test_uq", "test_ud")
EDU3 = ("correct", "partial", "misunderstood")
OLD_EDU3 = {"ua": "test_ua", "uq": "test_uq", "ud": "test_ud"}


def guard(max_c: int, log: Path):
    """Make every model call wait until the GPU is cooler than max_c."""
    original = llm_config._post

    def temp():
        try:
            return int(subprocess.check_output(["nvidia-smi", "--query-gpu=temperature.gpu", "--format=csv,noheader,nounits"], timeout=10).split()[0])
        except Exception:
            return 0

    def cooled(*a, **k):
        t, waited = temp(), 0
        while t >= max_c:
            time.sleep(5); waited += 5; t = temp()
        with open(log, "a") as f:
            f.write(f"{datetime.now():%Y-%m-%d %H:%M:%S} {t}C waited {waited}s\n")
        return original(*a, **k)

    llm_config._post = cooled


def g0(r):
    raw = llm_config.llm_chat([{"role": "user", "content": learner.CHECK_PROMPT.format(ask=r["question"], good_answer=r["reference_answer"], answer=r["student_answer"])}],
                              llm_config.CHAT_MODEL, response_format=learner.CHECK_SCHEMA, max_tokens=250, temperature=0.0, seed=1)
    try:
        return {"verdict": llm_config.parse_json_object(raw).get("verdict", "misunderstood")}
    except ValueError:
        return {"error": "unparseable", "verdict": "misunderstood"}


def g1(r):
    try:
        return grading.rubric(r["question"], r["reference_answer"], r["student_answer"])
    except ValueError as e:
        return {"error": str(e)}


def predict(design, out):
    """EduMind-3 verdict, plus the official 3-way where the design can give it (G1: contradiction flag)."""
    if design == "G0":
        v = out.get("verdict") if out.get("verdict") in EDU3 else "misunderstood"
        return v, None
    if "error" in out:
        return "misunderstood", "incorrect"
    v = grading.verdict(out, grading.RULE)
    return v, ("correct" if v == "correct" else "contradictory" if out["contradicts"] else "incorrect")


class Cache:
    def __init__(self, file: Path):
        self.file = file
        self.data = {}
        if file.exists():
            for line in open(file, encoding="utf-8"):
                item = json.loads(line)
                self.data[item["key"]] = item["value"]

    def get(self, key, make):
        if key not in self.data:
            self.data[key] = make()
            with open(self.file, "a", encoding="utf-8") as f:
                f.write(json.dumps({"key": key, "value": self.data[key]}, ensure_ascii=False) + "\n")
        return self.data[key]


def run(rows, cache: Cache, tag: str, designs=("G1", "G0")):
    start, done = time.time(), 0
    fns = {"G1": g1, "G0": g0}
    for i, r in enumerate(rows, 1):
        for design, fn in ((d, fns[d]) for d in designs):
            key = f"{tag}|{design}|{r['split']}|{r['answer_id']}"
            if key not in cache.data:
                cache.get(key, lambda: fn(r)); done += 1
        if i % 25 == 0:
            rate = (time.time() - start) / max(done, 1)
            print(f"{datetime.now():%H:%M} {i}/{len(rows)} answers, {rate:.1f} s per new call", flush=True)


def analyse(rows, cache: Cache, config, out_file: Path):
    boot = config["bootstrap"]
    results = {}
    for t in TESTS:
        part = [r for r in rows if r["split"] == t]
        keys = {d: [f"test|{d}|{t}|{r['answer_id']}" for r in part] for d in ("G0", "G1")}
        if not all(k in cache.data for d in keys for k in keys[d]):
            results[t] = {"status": "incomplete", "graded": {d: sum(k in cache.data for k in keys[d]) for d in keys}, "total": len(part)}
            continue
        qs = [r["question"] for r in part]
        gold3, gold2, gold_off3 = [r["label_edumind3"] for r in part], [r["label_2way"] for r in part], [r["label_3way"] for r in part]
        preds = {d: [predict(d, cache.data[k]) for k in keys[d]] for d in keys}
        res = {}
        for d, p in preds.items():
            e3 = [x[0] for x in p]
            two = ["correct" if x == "correct" else "incorrect" for x in e3]
            res[d] = {"edumind3": point_metrics(gold3, e3, EDU3), "2way": point_metrics(gold2, two, ("correct", "incorrect")),
                      "errors": sum("error" in cache.data[k] for k in keys[d])}
            res[d]["edumind3"]["macro_f1_ci"] = bootstrap(gold3, e3, qs, EDU3, "macro_f1", boot["replicates"], config["seed"], boot["confidence"])
            res[d]["2way"]["macro_f1_ci"] = bootstrap(gold2, two, qs, ("correct", "incorrect"), "macro_f1", boot["replicates"], config["seed"], boot["confidence"])
            if d == "G1":
                off3 = [x[1] for x in p]
                res[d]["3way"] = point_metrics(gold_off3, off3, ("correct", "contradictory", "incorrect"))
        res["mcnemar_edumind3_G1_vs_G0"] = mcnemar([p[0] == g for p, g in zip(preds["G1"], gold3)], [p[0] == g for p, g in zip(preds["G0"], gold3)])
        results[t] = res
    out_file.write_text(json.dumps({"made": datetime.now(timezone.utc).isoformat(timespec="seconds"), "results": results}, indent=1), encoding="utf-8")
    for t, r in results.items():
        if "status" in r:
            print(t, r)
        else:
            print(t, {d: round(r[d]["edumind3"]["macro_f1"], 3) for d in ("G0", "G1")}, "2-way", {d: round(r[d]["2way"]["macro_f1"], 3) for d in ("G0", "G1")})


def reproducibility_check(cache: Cache):
    """Verdicts on the 450 answers graded in December (balanced_test/) against this run's verdicts."""
    old = {}
    for line in open(REPO / "research/balanced_test/model_outputs.jsonl", encoding="utf-8"):
        item = json.loads(line)
        if item["key"].startswith("test|G1|"):
            _, _, split, aid = item["key"].split("|")
            old[("G1", OLD_EDU3.get(split, split), aid)] = item["value"]
    same = total = 0
    for (d, split, aid), value in old.items():
        key = f"test|{d}|{split}|{aid}"
        if key in cache.data:
            total += 1
            same += predict(d, cache.data[key])[0] == predict(d, value)[0]
    print(f"G1 verdicts identical to the December run: {same}/{total}")
    return {"G1_same": same, "G1_compared": total}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--smoke", type=int)
    ap.add_argument("--run", action="store_true")
    ap.add_argument("--analyse", action="store_true")
    ap.add_argument("--dev-g1", action="store_true")
    args = ap.parse_args()
    config = load_config()
    exp = path(config, "experiments")
    for sub in ("raw_results", "logs"):
        (exp / sub).mkdir(parents=True, exist_ok=True)
    data = path(config, "data_processed") / "scientsbank_processed.jsonl"
    rows = [json.loads(l) for l in open(data, encoding="utf-8")]
    cache = Cache(exp / "raw_results" / "llm_graders_cache.jsonl")
    if args.smoke or args.run or args.dev_g1:
        guard(config["hardware_guard"]["gpu_max_temperature_c"], exp / "logs" / "gpu_temperature.log")
        llm_config.start_server()
        name = "llm_graders_dev_g1" if args.dev_g1 else "llm_graders_official"
        save_resolved_config({**config, "experiment": name, "model": llm_config.CHAT_MODEL, "rule": grading.RULE,
                              "data_sha256": sha256_file(data)}, name)
        write_environment(REPO, exp / "logs" / f"{name}_environment.json" if args.dev_g1 else exp / "logs" / "llm_graders_environment.json")
    if args.smoke:
        run([r for r in rows if r["split"] == "train"][: args.smoke], cache, "smoke")
    if args.run:
        # Smaller sets first so that partial results are complete per test set if the run stops.
        run([r for t in ("test_ua", "test_uq", "test_ud") for r in rows if r["split"] == t], cache, "test")
    if args.dev_g1:
        split = json.loads((path(config, "data_splits") / "scientsbank_dev_v1.json").read_text(encoding="utf-8"))
        by_id = {r["answer_id"]: r for r in rows if r["split"] == "train"}
        dev_rows = [{**by_id[i], "split": part} for part in ("dev_ua", "dev_uq") for i in split[part]]
        run(dev_rows, cache, "dev", designs=("G1",))
        print("DEV G1 FINISHED", flush=True)
    if args.analyse:
        analyse(rows, cache, config, exp / "raw_results" / "llm_graders_official.json")
        reproducibility_check(cache)


if __name__ == "__main__":
    main()
