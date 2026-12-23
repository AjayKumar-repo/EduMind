"""SQuAD 2.0. Flattens the official JSON into one record per question, keeping context, answers with start positions
and the impossible-question flag. The answer key is kept in its own field and must never be passed to a retriever."""
from __future__ import annotations

import json
from pathlib import Path

from ..schemas import QA
from ..validate import validate_records


def load(file: str | Path) -> tuple[list[dict], dict]:
    data = json.loads(Path(file).read_text(encoding="utf-8"))
    records = []
    for article_index, article in enumerate(data["data"]):
        for paragraph_index, paragraph in enumerate(article["paragraphs"]):
            for qa in paragraph["qas"]:
                records.append({"qa_id": qa["id"], "article": article["title"], "article_index": article_index,
                                "paragraph_index": paragraph_index, "context": paragraph["context"], "question": qa["question"],
                                "answerable": not qa.get("is_impossible", False),
                                "answers": [{"text": a["text"], "answer_start": a["answer_start"]} for a in qa.get("answers", [])],
                                "plausible_answers": [{"text": a["text"], "answer_start": a["answer_start"]} for a in qa.get("plausible_answers", [])]})
    bad_spans = sum(1 for r in records for a in r["answers"] if r["context"][a["answer_start"]:a["answer_start"] + len(a["text"])] != a["text"])
    report = {"version": data.get("version"), "validation": validate_records(records, QA, key_fields=("qa_id",)),
              "articles": len(data["data"]), "questions": len(records), "answerable": sum(r["answerable"] for r in records),
              "unanswerable": sum(not r["answerable"] for r in records), "answer_spans_not_matching_context": bad_spans}
    return records, report
