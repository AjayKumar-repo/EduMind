"""Balanced test of the original (G0) and redesigned (G1, rule R2) check, and the effect of their errors on the taught level.
Reads the saved model outputs, so no GPU or language model is needed. The design was chosen as described in protocol.md.
Run from research/ after `python -m scripts.prepare_datasets --dataset scientsbank`:  python -m balanced_test.run"""
import json
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from backend import grading, learner  # noqa: E402

V = ("correct", "partial", "misunderstood")
LEVELS = ("beginner", "intermediate", "advanced")


def verdict(out, rule="R2"):
    if "verdict" in out:
        return out["verdict"] if out["verdict"] in V else "misunderstood"
    return "misunderstood" if "error" in out else grading.verdict(out, rule)


def macro_f1(m):
    return float((2 * np.diag(m) / np.maximum(m.sum(0) + m.sum(1), 1)).mean())


def confusion(gold, pred):
    m = np.zeros((3, 3), int)
    np.add.at(m, (gold, pred), 1)
    return m


def simulate(checks=10, errors=None, n=1000, seed=20261208):
    """Simulated learners (not students): rows are the true level, columns the taught level after `checks` graded answers."""
    rng, m, values = np.random.default_rng(seed), np.zeros((3, 3), int), [learner.VERDICTS[v] for v in V]
    for i, (lo, hi) in enumerate(((0, .38), (.38, .72), (.72, 1))):
        for p in rng.uniform(lo, hi, n):
            a = 0.5
            for _ in range(checks):
                true = 0 if rng.random() < p else 2
                a = learner._nudge(a, values[true if errors is None else rng.choice(3, p=errors[true])])
            m[i, LEVELS.index(learner._level(a, checks))] += 1
    return m


def main():
    ids = json.loads((HERE / "sample_ids.json").read_text(encoding="utf-8"))
    out = {j["key"]: j["value"] for j in map(json.loads, open(HERE / "model_outputs.jsonl", encoding="utf-8"))}
    data = HERE.parent / "data" / "processed" / "scientsbank_processed.jsonl"
    rows = {(r["split"], r["answer_id"]): r for r in map(json.loads, open(data, encoding="utf-8"))}

    gold = [V.index(rows["train", i]["label_edumind3"]) for i in ids["development"]]
    print("Development, macro-F1 on 300 training answers:")
    for design, rules in (("G0", ("-",)), ("G1", ("R1", "R2", "R3")), ("G2", ("R1", "R2", "R3"))):
        print("  ", design, {r: round(macro_f1(confusion(gold, [V.index(verdict(out[f"dev|{design}|train|{i}"], r)) for i in ids["development"]])), 3) for r in rules})

    gold = np.array([V.index(rows["test_" + s, i]["label_edumind3"]) for s, i in ids["test"]])
    m = {d: confusion(gold, [V.index(verdict(out[f"test|{d}|{s}|{i}"])) for s, i in ids["test"]]) for d in ("G0", "G1")}
    for d in m:
        print(f"Balanced test {d}: macro-F1 {macro_f1(m[d]):.3f}, matrix (rows = experts) {m[d].tolist()}")
    for name, errors in (("perfect grading", None), ("G0 errors", m["G0"] / 150), ("G1 errors", m["G1"] / 150)):
        s = simulate(errors=errors)
        print(f"Simulated level after 10 checks, {name}: {np.trace(s) / s.sum():.0%} right, {s[2, 2]} of 1,000 advanced recognised")


if __name__ == "__main__":
    main()
