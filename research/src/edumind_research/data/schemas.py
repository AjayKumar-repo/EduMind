"""Canonical record schemas. Adapters map each source onto one of these; nothing is invented when a field is missing."""
from __future__ import annotations

from dataclasses import dataclass, field

# Short-answer grading. The official SemEval-2013 labels are kept as they are; derived label sets are added beside them.
# Order = the integer codes of the nkazi/SciEntsBank files. The adapter checks it against the files' own metadata.
SAG_5WAY = ("correct", "contradictory", "partially_correct_incomplete", "irrelevant", "non_domain")
SAG_3WAY_OFFICIAL = {"correct": "correct", "contradictory": "contradictory",
                     "partially_correct_incomplete": "incorrect", "irrelevant": "incorrect", "non_domain": "incorrect"}
SAG_2WAY_OFFICIAL = {label: ("correct" if label == "correct" else "incorrect") for label in SAG_5WAY}
# EduMind's own three classes, used in the earlier paper. NOT the official 3-way scheme; always reported under this name.
SAG_3WAY_EDUMIND = {"correct": "correct", "partially_correct_incomplete": "partial",
                    "contradictory": "misunderstood", "irrelevant": "misunderstood", "non_domain": "misunderstood"}


@dataclass(frozen=True)
class FieldSpec:
    name: str
    required: bool
    kind: str                 # "str", "int", "float", "bool", "binary"
    aliases: tuple[str, ...] = field(default_factory=tuple)
    allowed: tuple = ()       # empty = any value of the kind


KNOWLEDGE_TRACING = (
    FieldSpec("user_id", True, "str", ("user_id", "student_id", "studentid", "user", "learner_id", "anon_student_id")),
    FieldSpec("item_id", True, "str", ("item_id", "problem_id", "question_id", "problemid", "exercise", "exercise_id")),
    FieldSpec("skill_id", False, "str", ("skill_id", "skill", "skill_name", "kc", "concept", "tags", "knowledge_component")),
    FieldSpec("correctness", True, "binary", ("correct", "correctness", "is_correct", "answer_correct")),
    FieldSpec("timestamp", False, "str", ("timestamp", "start_time", "order_id", "time", "ms_first_response")),
)

SHORT_ANSWER = (
    FieldSpec("answer_id", True, "str", ("id", "answer_id")),
    FieldSpec("question", True, "str", ("question",)),
    FieldSpec("reference_answer", True, "str", ("reference_answer", "reference")),
    FieldSpec("student_answer", True, "str", ("student_answer", "answer")),
    FieldSpec("label_5way", True, "str", ("label",), SAG_5WAY),
    FieldSpec("split", True, "str", ("split",)),
)

QA = (
    FieldSpec("qa_id", True, "str", ("id", "qa_id")),
    FieldSpec("article", True, "str", ("title", "article")),
    FieldSpec("context", True, "str", ("context",)),
    FieldSpec("question", True, "str", ("question",)),
    FieldSpec("answerable", True, "bool", ("answerable",)),
    FieldSpec("answers", False, "str", ("answers",)),
)

SCHEMAS = {"knowledge_tracing": KNOWLEDGE_TRACING, "short_answer_grading": SHORT_ANSWER, "grounded_qa_and_abstention": QA}
