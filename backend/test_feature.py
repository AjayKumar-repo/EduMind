"""Generates a 16-question multiple-choice test from document text."""
import json
import logging
import random
import uuid
from typing import Dict, List, Optional, Set

from backend.llm_config import TEST_MODEL, LLMError, llm_chat, parse_json_object

logger = logging.getLogger(__name__)

# Each category with the definition given to the model.
SKILLS = {
    "Cognitive Memory": "recalling a fact, term, name, date or definition stated in the text",
    "Logical Reasoning": "working out a relationship, cause and effect, or conclusion that follows from the text",
    "Critical Thinking": "analysing, evaluating or judging claims, evidence or viewpoints in the text",
    "Creative Application": "applying an idea from the text to a new or hypothetical situation",
}
CATEGORIES = list(SKILLS)
QUESTIONS_PER_CATEGORY = 4
MAX_ATTEMPTS_PER_CATEGORY = 6  # bounds the number of model calls per test
MAX_CHUNK_CHARS = 18_000  # ~4.5k tokens, leaving room for the questions in the model's context


def _parse_questions(raw_text: str, category: str) -> List[Dict]:
    questions = parse_json_object(raw_text).get("questions")
    if not isinstance(questions, list):
        raise ValueError("AI response has no 'questions' list.")
    parsed = []
    for q in questions:
        if not isinstance(q, dict) or not isinstance(q.get("wrong"), list):
            continue
        correct = str(q.get("correct", "")).strip()
        options = [correct, *(str(w).strip() for w in q["wrong"])]
        random.shuffle(options)  # the model never chooses where the right answer goes
        parsed.append({
            "category": category,
            "questionText": str(q.get("ask", "")).strip(),
            "options": options,
            "correctAnswer": correct,
        })
    return parsed


def generate_questions_from_chunk(chunk: str, category: str, num_questions: int) -> List[Dict]:
    """Ask the model for `num_questions` questions of one category from one chunk.

    Raises LLMError when the model itself fails (server down, model not downloaded),
    so the caller can stop instead of retrying a request that can't succeed.
    Returns [] when the model replies but the JSON is unusable.
    """
    prompt_text = f"""Write {num_questions} multiple-choice questions for a student, based ONLY on the document text below.

Thinking skill to test: {category}, which means {SKILLS[category]}. Every question must need this skill.

Return a JSON object with one key, "questions": a list of {num_questions} objects, each with these keys in this order:
- "ask": the question. It must make sense to someone who has not seen the options.
- "correct": the one correct answer, fully supported by the text.
- "wrong": a list of three different answers that are plausible but clearly incorrect according to the text.

Keep all four answers similar in length and style, so the correct one does not stand out. Do not put letters such as "A)" in front of them.

Document text:
---
{chunk[:MAX_CHUNK_CHARS]}
---"""
    # Ollama makes the model write keys in alphabetical order, hence the names: the question must come first.
    schema = {
        "type": "object",
        "properties": {"questions": {"type": "array", "minItems": num_questions, "maxItems": num_questions, "items": {
            "type": "object",
            "properties": {
                "ask": {"type": "string"},
                "correct": {"type": "string"},
                "wrong": {"type": "array", "items": {"type": "string"}, "minItems": 3, "maxItems": 3},
            },
            "required": ["ask", "correct", "wrong"],
        }}},
        "required": ["questions"],
    }
    raw = llm_chat(
        [{"role": "user", "content": prompt_text}],
        model=TEST_MODEL,
        response_format=schema,
        temperature=0.7,
    )
    try:
        return _parse_questions(raw, category)
    except (json.JSONDecodeError, ValueError) as e:
        logger.warning(f"Unusable JSON for category {category}: {e}")
        return []


def _is_valid(q: Dict, category: str) -> bool:
    options = q.get("options")
    return (
        isinstance(q.get("questionText"), str)
        and q["questionText"].strip() != ""
        and isinstance(options, list)
        and len(options) == 4
        and all(options)
        and len(set(options)) == 4
        and q.get("correctAnswer") in options
    )


def _questions_for_category(
    document_chunks: List[str],
    category: str,
    target: int = QUESTIONS_PER_CATEGORY,
    exclude: Optional[Set[str]] = None,
) -> List[Dict]:
    collected: List[Dict] = []
    seen = set(exclude or ())
    for attempt in range(MAX_ATTEMPTS_PER_CATEGORY):
        needed = target - len(collected)
        if needed <= 0:
            break
        chunk = random.choice(document_chunks)
        for q in generate_questions_from_chunk(chunk, category, needed):
            if not isinstance(q, dict) or not _is_valid(q, category):
                continue
            text = q["questionText"].strip()
            if text in seen:
                continue
            seen.add(text)
            collected.append({
                "category": category,
                "questionText": text,
                "options": q["options"],
                "correctAnswer": q["correctAnswer"],
            })
            if len(collected) >= target:
                break
    return collected


def create_mcq_test(document_chunks: List[str]) -> Dict:
    """Generate up to 16 questions (4 per category), one category at a time (a single GPU gains nothing from parallel requests)."""
    document_chunks = [c for c in document_chunks if c and c.strip()]
    if not document_chunks:
        return {"testId": None, "questions": []}

    results = {cat: _questions_for_category(document_chunks, cat) for cat in CATEGORIES}

    final_questions: List[Dict] = []
    seen_texts: Set[str] = set()
    for cat in CATEGORIES:
        for q in results.get(cat, []):
            if q["questionText"] not in seen_texts:
                seen_texts.add(q["questionText"])
                final_questions.append(q)

    # Top up any category that came up short (e.g. its question duplicated another category's).
    for cat in CATEGORIES:
        missing = QUESTIONS_PER_CATEGORY - sum(q["category"] == cat for q in final_questions)
        if missing > 0:
            extra = _questions_for_category(document_chunks, cat, target=missing, exclude=seen_texts)
            for q in extra:
                seen_texts.add(q["questionText"])
                final_questions.append(q)

    total_needed = len(CATEGORIES) * QUESTIONS_PER_CATEGORY
    if len(final_questions) < total_needed:
        logger.warning(f"Generated only {len(final_questions)}/{total_needed} valid questions.")

    random.shuffle(final_questions)
    for i, question in enumerate(final_questions):
        question["id"] = i + 1

    logger.info(
        "Generated test distribution: %s",
        {cat: sum(q["category"] == cat for q in final_questions) for cat in CATEGORIES},
    )
    return {"testId": str(uuid.uuid4()), "questions": final_questions}


__all__ = ["create_mcq_test", "LLMError"]
