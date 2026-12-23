"""Development splits carved from training data. Deterministic for a seed; saved with ids so they can be reused and audited."""
from __future__ import annotations

import random
from collections import defaultdict


def scientsbank_dev_split(train: list[dict], seed: int, uq_fraction: float = 0.2, ua_fraction: float = 0.15) -> dict:
    """dev_uq: every answer to a random fraction of questions. dev_ua: a fraction of the answers to each other question.
    fit: the rest. Returns lists of answer ids."""
    rng = random.Random(seed)
    by_question = defaultdict(list)
    for r in train:
        by_question[r["question"]].append(r["answer_id"])
    questions = sorted(by_question)
    rng.shuffle(questions)
    n_uq = round(uq_fraction * len(questions))
    uq_questions = set(questions[:n_uq])
    dev_uq, dev_ua, fit = [], [], []
    for q in sorted(by_question):
        ids = sorted(by_question[q])
        if q in uq_questions:
            dev_uq += ids
            continue
        rng.shuffle(ids)
        n_ua = max(1, round(ua_fraction * len(ids))) if len(ids) > 2 else 0
        dev_ua += ids[:n_ua]
        fit += ids[n_ua:]
    return {"seed": seed, "uq_questions": sorted(uq_questions), "dev_uq": sorted(dev_uq), "dev_ua": sorted(dev_ua), "fit": sorted(fit)}
