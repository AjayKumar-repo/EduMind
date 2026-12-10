"""Strict sources: before a question is answered, the model must quote a passage that answers it, and code checks the quote is real.

In the research version, on held-out questions, this cut answers the source doesn't support from 43% to 16%, but also turned away about one in six
questions the source does answer. That is why it is optional, and why a refusal shows the closest passages.
"""
import difflib
import logging
import re
import unicodedata
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

from backend.llm_config import CHAT_MODEL, llm_chat, parse_json_object

logger = logging.getLogger(__name__)

Excerpt = Tuple[str, str]  # ("file name, p. N", text)

REFUSAL = "The selected sources do not cover this, so I can't answer it from them."

# The wording tested in the experiments. Change it only together with a new test.
_PROMPT = """Decide whether the passages contain enough information to answer a student's question. Use only the passages, not your own knowledge.

Passages:
{passages}

Question: {question}

Some questions look answerable but are not: they name a different person, place, date or thing than the passages, swap a word for its opposite, or assume something the passages do not say. Those are UNSUPPORTED.

Return JSON with:
"a_asked": exactly what the question asks for, including every condition in it
"b_quote": the sentence copied from the passages that answers it, or "" if there is none
"c_difference": any way the question differs from that sentence (names, dates, negation, opposite words, extra conditions), or "none"
"verdict": SUPPORTED if the sentence answers exactly this question, PARTIAL if it answers only part of it, UNSUPPORTED otherwise"""

# Ollama writes keys alphabetically, so the verdict comes after the quote and the comparison.
_SCHEMA = {
    "type": "object",
    "properties": {
        "a_asked": {"type": "string", "maxLength": 200},
        "b_quote": {"type": "string", "maxLength": 500},
        "c_difference": {"type": "string", "maxLength": 250},
        "verdict": {"type": "string", "enum": ["SUPPORTED", "PARTIAL", "UNSUPPORTED"]},
    },
    "required": ["a_asked", "b_quote", "c_difference", "verdict"],
}


@dataclass
class Evidence:
    tag: str  # "file name, p. N"
    quote: str


def _normal(text: str) -> str:
    # PDFs split words across lines ("pre-\ntraining") and join letters ("ﬁ"); the model usually repairs both when it quotes.
    text = re.sub(r"(?<=\w)-\s*(?=\w)", "", unicodedata.normalize("NFKC", text))
    return " ".join(re.findall(r"\w+", text.lower()))


def _overlap(quote: str, text: str) -> float:
    blocks = difflib.SequenceMatcher(None, text, quote, autojunk=False).get_matching_blocks()
    return sum(b.size for b in blocks if b.size >= 8) / len(quote)


def locate(quote: str, excerpts: List[Excerpt]) -> Optional[Excerpt]:
    """The excerpt that contains the quote, word for word or at least 80% of it in pieces of 8 or more characters."""
    wanted = _normal(quote)
    if len(wanted) < 3 or not excerpts:
        return None
    for excerpt in excerpts:
        if wanted in _normal(excerpt[1]):
            return excerpt
    score, best = max(((_overlap(wanted, _normal(e[1])), e) for e in excerpts), key=lambda pair: pair[0])
    return best if score >= 0.8 else None


def find_evidence(question: str, excerpts: List[Excerpt]) -> Optional[Evidence]:
    """The quote that supports answering the question, or None if the question should be declined."""
    if not excerpts:
        return None
    passages = "\n\n".join(f"[{i}] {text}" for i, (_, text) in enumerate(excerpts, 1))
    prompt = _PROMPT.format(passages=passages, question=question)
    try:
        raw = llm_chat([{"role": "user", "content": prompt}], CHAT_MODEL, response_format=_SCHEMA, max_tokens=500, temperature=0.0)
        data = parse_json_object(raw)
    except ValueError as e:
        logger.warning(f"Evidence check reply unusable, declining: {e}")
        return None
    quote = str(data.get("b_quote", ""))
    found = locate(quote, excerpts)
    logger.info(f"Evidence check: {data.get('verdict')}, quote {'found' if found else 'not found'}")
    if not found or data.get("verdict") not in ("SUPPORTED", "PARTIAL"):
        return None
    return Evidence(found[0], quote)


_REFERS_BACK = re.compile(r"\b(it|its|he|she|him|her|his|they|them|their|that|this|these|those|there|then|one|same|again|more|why|else)\b", re.IGNORECASE)


def standalone(question: str, history: List[Dict[str, str]]) -> str:
    """Rewrite a follow-up such as "When did he die?" so that it can be checked on its own."""
    if not history or not (_REFERS_BACK.search(question) or len(question.split()) <= 4):
        return question
    recent = "\n".join(f"{m['role']}: {m['content'][:300]}" for m in history[-4:])
    prompt = f"""Conversation:
{recent}

New message: {question[:1500]}

Return JSON with "question": the new message as a question that makes sense on its own. Replace words like "it", "he" or "that" with what they refer to in the conversation. Change nothing else and add no facts. If the message already makes sense on its own, copy it."""
    schema = {"type": "object", "properties": {"question": {"type": "string", "maxLength": 400}}, "required": ["question"]}
    try:
        raw = llm_chat([{"role": "user", "content": prompt}], CHAT_MODEL, response_format=schema, max_tokens=150, temperature=0.0)
        return str(parse_json_object(raw).get("question", "")).strip() or question
    except ValueError as e:
        logger.warning(f"Could not rewrite the follow-up, using it as written: {e}")
        return question
