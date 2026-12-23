"""Paired difference in macro-F1 between the redesigned check (G1) and the trained baseline (B3), bootstrap over questions.
Added after the label correction; post hoc, reported as such.
Run from research/:  python -m scripts.compare_check_with_baseline"""
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from edumind_research.settings import load_config, path  # noqa: E402
from scripts.run_llm_graders import EDU3, Cache, predict  # noqa: E402


def macro_f1(m):
    tp = np.diagonal(m, axis1=-2, axis2=-1)
    return (2 * tp / np.maximum(m.sum(-1) + m.sum(-2), 1)).mean(-1)


def main(replicates=10000, seed=42):
    config = load_config()
    raw = path(config, "experiments") / "raw_results"
    rows = [json.loads(l) for l in open(path(config, "data_processed") / "scientsbank_processed.jsonl", encoding="utf-8")]
    cache = Cache(raw / "llm_graders_cache.jsonl")
    b3 = json.loads((path(config, "experiments") / "predictions" / "grading_baselines_test.json").read_text(encoding="utf-8"))
    rng, out = np.random.default_rng(seed), {}
    for scheme, field, labels in (("edumind3", "label_edumind3", EDU3), ("2way", "label_2way", ("correct", "incorrect"))):
        for t in ("test_ua", "test_uq", "test_ud"):
            part = [r for r in rows if r["split"] == t]
            qs = sorted({r["question"] for r in part}); at = {q: i for i, q in enumerate(qs)}
            m = np.zeros((2, len(qs), len(labels), len(labels)))
            for r in part:
                v = predict("G1", cache.data[f"test|G1|{t}|{r['answer_id']}"])[0]
                g1 = v if scheme == "edumind3" else ("correct" if v == "correct" else "incorrect")
                for k, p in enumerate((g1, b3[f"{scheme}|B3|{t}"][r["answer_id"]])):
                    m[k, at[r["question"]], labels.index(r[field]), labels.index(p)] += 1
            f = macro_f1(m.sum(1))
            w = rng.multinomial(len(qs), np.full(len(qs), 1 / len(qs)), size=replicates)
            d = macro_f1(np.einsum("bq,qij->bij", w, m[0])) - macro_f1(np.einsum("bq,qij->bij", w, m[1]))
            lo, hi = np.percentile(d, [2.5, 97.5])
            out[f"{scheme}|{t}"] = {"check": f[0], "baseline": f[1], "difference": f[0] - f[1], "ci": [lo, hi], "questions": len(qs)}
            print(scheme, t, {k: np.round(v, 3).tolist() for k, v in out[f"{scheme}|{t}"].items()})
    (raw / "check_vs_baseline.json").write_text(json.dumps({"replicates": replicates, "seed": seed, "results": out}, indent=1, default=float), encoding="utf-8")


if __name__ == "__main__":
    main()
