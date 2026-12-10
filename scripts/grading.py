"""Checking a student's answer: the verdict first, from a rubric, and feedback afterwards.

The earlier check asked the model to comment on what was missing before giving a verdict, and it then called nearly every
correct answer partial (1 of 150 expert-graded correct answers accepted). Here the model only compares the answer with the
key ideas of the reference; code turns that into the verdict, and the feedback is written separately so it cannot change it.
"""
import logging
from typing import Dict, List, Optional

from scripts.llm_config import CHAT_MODEL, llm_chat, parse_json_object

logger = logging.getLogger(__name__)

VERDICTS = ("correct", "partial", "misunderstood")
# Chosen on 300 SciEntsBank training answers, then tested once on 450 test answers: macro-F1 0.58 against 0.39 for the
# previous check, 76 of 150 correct answers accepted (was 1), 14 of 150 wrong ones accepted (was 0). See paper/v4.
RULE = "R2"
STATUS = ("covered", "partly", "missing")

RUBRIC_PROMPT = """Compare a student's answer with a reference answer to a short question. Do not judge style, spelling or length.

Question: {question}
Reference answer: {reference}
Student's answer: {answer}
{examples}
Return JSON with:
"a_ideas": the key ideas the reference answer needs (one to four, each in a few words), and for each one "status":
  "covered" if the student's answer states it, in any words with the same meaning,
  "partly" if it is hinted at or stated vaguely,
  "missing" if it is absent.
  Do not ask for detail, examples or reasons that the reference answer itself does not give.
"b_contradicts": "yes" if the student's answer states something that conflicts with the reference answer, otherwise "no"."""

RUBRIC_SCHEMA = {
    "type": "object",
    "properties": {
        "a_ideas": {
            "type": "array", "minItems": 1, "maxItems": 4,
            "items": {"type": "object", "properties": {"idea": {"type": "string", "maxLength": 120}, "status": {"type": "string", "enum": list(STATUS)}}, "required": ["idea", "status"]},
        },
        "b_contradicts": {"type": "string", "enum": ["yes", "no"]},
    },
    "required": ["a_ideas", "b_contradicts"],
}

FEEDBACK_PROMPT = """A student answered a quick question. The verdict is already decided: {verdict}. Write feedback that fits it.

Question: {question}
Reference answer: {reference}
Student's answer: {answer}
Ideas still missing or vague: {missing}

Return JSON with:
- "comment": one or two sentences spoken directly to the student as "you". Say what they got right. If the verdict is not correct, say what is missing or mistaken and why. Be kind and specific. If the verdict is correct, do not ask for more.
- "gap": the specific idea they are missing or have wrong, in under 12 words, or "" if the verdict is correct."""

FEEDBACK_SCHEMA = {
    "type": "object",
    "properties": {"comment": {"type": "string", "maxLength": 400}, "gap": {"type": "string", "maxLength": 120}},
    "required": ["comment", "gap"],
}


def format_examples(examples: List[Dict]) -> str:
    """Worked examples graded by people, shown to the model to calibrate it."""
    if not examples:
        return ""
    lines = ["", "Examples graded by teachers:"]
    for e in examples:
        lines.append(f"- Question: {e['question']} | Reference: {e['reference']} | Student: {e['answer']} | Grade: {e['grade']}")
    return "\n".join(lines) + "\n"


def rubric(question: str, reference: str, answer: str, examples: Optional[List[Dict]] = None) -> Dict:
    """The model's comparison of the answer with the reference. Raises ValueError if the reply is unusable."""
    prompt = RUBRIC_PROMPT.format(question=question, reference=reference, answer=answer, examples=format_examples(examples or []))
    raw = llm_chat([{"role": "user", "content": prompt}], CHAT_MODEL, response_format=RUBRIC_SCHEMA, max_tokens=300, temperature=0.0, seed=1)
    data = parse_json_object(raw)
    ideas = [i for i in data.get("a_ideas", []) if isinstance(i, dict) and i.get("status") in STATUS]
    if not ideas:
        raise ValueError("No key ideas in the rubric reply.")
    return {"ideas": ideas, "contradicts": data.get("b_contradicts") == "yes"}


def verdict(r: Dict, rule: str = "R1") -> str:
    """Turn a rubric into a verdict. R1: every idea covered. R2: every idea at least partly, one fully. R3: two thirds covered, none missing."""
    if r["contradicts"]:
        return "misunderstood"
    s = [i["status"] for i in r["ideas"]]
    covered, partly, missing = s.count("covered"), s.count("partly"), s.count("missing")
    full = {"R1": covered == len(s),
            "R2": missing == 0 and covered >= 1,
            "R3": missing == 0 and covered >= 2 * len(s) / 3}[rule]
    if full:
        return "correct"
    return "partial" if covered + partly > 0 else "misunderstood"


def feedback(question: str, reference: str, answer: str, decided: str, r: Dict) -> Dict:
    missing = "; ".join(i["idea"] for i in r["ideas"] if i["status"] != "covered") or "none"
    prompt = FEEDBACK_PROMPT.format(question=question, reference=reference, answer=answer, verdict=decided, missing=missing)
    try:
        data = parse_json_object(llm_chat([{"role": "user", "content": prompt}], CHAT_MODEL, response_format=FEEDBACK_SCHEMA, max_tokens=200, temperature=0.0))
        return {"comment": str(data.get("comment", "")).strip(), "gap": str(data.get("gap", "")).strip() if decided != "correct" else ""}
    except ValueError:
        return {"comment": "", "gap": missing if decided != "correct" else ""}
