"""ASSISTments 2009-2010 skill builder (corrected, collapsed) -> canonical knowledge-tracing interactions.

Cleaning rules are fixed in protocols/learner_modelling_plan.md section 10; every drop is counted in the report.
The raw file must never be committed or shared (ASSISTments terms of use).
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd

from ..schemas import KNOWLEDGE_TRACING
from ..validate import discover_mapping

USECOLS = ["order_id", "user_id", "assistment_id", "problem_id", "original", "correct", "skill_id", "skill_name",
           "attempt_count", "hint_count"]


def load_raw(path: str | Path) -> pd.DataFrame:
    return pd.read_csv(path, encoding="latin-1", usecols=USECOLS, low_memory=False)


def clean(raw: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    report: dict = {"raw_rows": len(raw), "raw_learners": int(raw["user_id"].nunique()),
                    "schema": discover_mapping(raw.columns, KNOWLEDGE_TRACING), "dropped": {}}
    df = raw

    def drop(mask, reason):
        nonlocal df
        report["dropped"][reason] = int(mask.sum())
        df = df[~mask]

    drop(df["user_id"].isna(), "no_learner_id")
    drop(df["original"] != 1, "scaffolding_original_0")
    drop(df["skill_id"].isna() | (df["skill_id"].astype(str).str.strip() == ""), "no_skill_id")
    drop(~df["correct"].isin([0, 1]), "correct_not_0_or_1")
    df = df.sort_values(["user_id", "order_id"], kind="mergesort")
    drop(df.duplicated(["user_id", "problem_id"], keep="first"), "repeat_of_same_problem")
    if df["order_id"].duplicated().any():
        raise ValueError("order_id is not unique; ordering would be ambiguous")

    out = pd.DataFrame({
        "user_id": df["user_id"].astype(int).astype(str),
        "item_id": df["problem_id"].astype(int).astype(str),
        "assistment_id": df["assistment_id"].astype(int).astype(str),
        "skill_id": df["skill_id"].astype(str).str.strip(),
        "skill_name": df["skill_name"].astype(str),
        "order": df["order_id"].astype("int64"),
        "correct": df["correct"].astype(int),
        "attempt_count": df["attempt_count"],
        "hint_count": df["hint_count"],
    }).reset_index(drop=True)

    per_learner = out.groupby("user_id").size()
    per_skill = out.groupby("skill_id").size()
    report.update({
        "rows": len(out), "learners": int(out["user_id"].nunique()), "items": int(out["item_id"].nunique()),
        "skills": int(out["skill_id"].nunique()),
        "combined_skill_rows": int(out["skill_id"].str.contains("_").sum()),
        "combined_skill_labels": int(out.loc[out["skill_id"].str.contains("_"), "skill_id"].nunique()),
        "correct_rate": round(float(out["correct"].mean()), 4),
        "answers_per_learner": {q: float(per_learner.quantile(v)) for q, v in
                                (("min", 0), ("p25", .25), ("median", .5), ("p75", .75), ("max", 1))},
        "learners_with_one_answer": int((per_learner == 1).sum()),
        "answers_per_skill": {q: float(per_skill.quantile(v)) for q, v in
                              (("min", 0), ("median", .5), ("max", 1))},
        "skills_under_200_answers": int((per_skill < 200).sum()),
        "timestamps": "none in this release; order from order_id",
    })
    return out, report


def skill_counts(df: pd.DataFrame) -> pd.DataFrame:
    g = df.groupby("skill_id").agg(skill_name=("skill_name", "first"), answers=("correct", "size"),
                                   learners=("user_id", "nunique"), correct_rate=("correct", "mean"))
    return g.reset_index().sort_values("answers", ascending=False)
