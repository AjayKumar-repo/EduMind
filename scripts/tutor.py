"""Decides how to handle each message, how to teach it, and which extra learning aid to offer."""
import logging
import re
from dataclasses import dataclass
from datetime import date
from typing import Dict, List, Optional

from scripts.llm_config import CHAT_MODEL, llm_chat, parse_json_object

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------- routing

INTENTS = {
    "answer": "a fact or lookup: who, what, which, when, how many, or a list of things",
    "explain": "understand an idea or how something works",
    "lesson": "be taught a topic from the start, step by step",
    "example": "see an example or analogy",
    "practice": "something to do: an exercise, activity or problem",
    "revise": "a summary, notes or flashcards for revision",
    "quiz": "be tested with questions",
    "chat": "small talk, a study plan, or a comment rather than a question",
}
ROUTES = {
    "documents": "the student's own uploaded files",
    "web": "facts that change over time or may be newer than your training data: office holders, news, prices, scores, releases, statistics",
    "hybrid": "both a lasting explanation and something current",
    "general": "lasting knowledge that does not change: concepts, maths, history, skills",
}

# Wording that always means the answer can change. These are rules so that a small model can't talk itself out of checking.
_TIME_SENSITIVE = re.compile(
    r"\b(latest|newest|today|tonight|yesterday|tomorrow|right now|nowadays|at present|presently|these days|breaking|news|up[- ]to[- ]date|"
    r"recent(ly)?|as of (now|20\d\d)|this (year|month|week|season)|so far this)\b"
    r"|(?<!electric )(?<!alternating )(?<!direct )(?<!eddy )(?<!ocean )(?<!induced )\bcurrent(ly)?\b"
    r"(?! (through|in (a|the) (wire|circuit|conductor)|divider|density|flow|and voltage))"
    r"|\bwho(?:'s| is| are)\s+(?:now\s+)?(?:the\s+)?(?:\w+\s+){0,4}?"
    r"(president|prime minister|chief minister|cm|pm|governor|minister|mayor|ceo|chair\w*|king|queen|pope|captain|coach|speaker|secretary)\b"
    r"|\b(price|exchange rate|stock price|share price|market cap|weather|live score|standings)\b.{0,30}\b(of|for|in|now)\b"
    r"|\b(released?|launch(ed)?|results?|won|winner)\b.{0,30}\b(202[5-9]|20[3-9]\d)\b",
    re.IGNORECASE,
)
_ABOUT_DOCUMENTS = re.compile(
    r"\b(this|the|my|these|our|uploaded|attached|selected)\s+(\w+\s+)?"
    r"(pdfs?|documents?|files?|papers?|notes?|slides?|sources?|chapters?|material|lectures?|articles?)\b",
    re.IGNORECASE,
)
_RESEARCH = re.compile(r"\b(research|papers?|stud(y|ies)|arxiv|preprints?|scientific|state[- ]of[- ]the[- ]art)\b", re.IGNORECASE)
_NEWS = re.compile(r"\b(news|today|yesterday|tonight|breaking|happened|happening|match|score|won|winner|announced|this week)\b", re.IGNORECASE)

ROUTE_SCHEMA = {
    "type": "object",
    # Ollama writes keys alphabetically: intent, needs, search
    "properties": {
        "intent": {"type": "string", "enum": list(INTENTS)},
        "needs": {"type": "string", "enum": list(ROUTES)},
        "search": {"type": "string", "maxLength": 120},
    },
    "required": ["intent", "needs", "search"],
}


@dataclass
class Plan:
    intent: str
    route: str  # documents, web, hybrid or general
    query: str  # what to type into a search engine
    kind: str  # facts, news or research
    time_sensitive: bool


def about_documents(question: str) -> bool:
    """Whether the message talks about the uploaded files themselves, as in "who wrote this paper?"."""
    return bool(_ABOUT_DOCUMENTS.search(question))


def plan(question: str, history: List[Dict[str, str]], documents: List[str], web_mode: str, today: date) -> Plan:
    """Work out what the student wants and where the answer should come from. web_mode is auto, on or off."""
    time_sensitive = bool(_TIME_SENSITIVE.search(question))
    recent = "\n".join(f"{m['role']}: {m['content'][:300]}" for m in history[-4:]) or "(none)"
    prompt = f"""Classify a student's message. Today is {today:%d %B %Y}.

Recent conversation:
{recent}

Uploaded files: {', '.join(documents) or 'none'}

Message: {question[:1500]}

Return JSON:
- "intent": what the student wants. {'; '.join(f'{k} = {v}' for k, v in INTENTS.items())}.
- "needs": where the answer should come from. {'; '.join(f'{k} = {v}' for k, v in ROUTES.items())}.
- "search": a short web search query of 2 to 8 words for this message. Replace words like "it" or "that" with what they refer to. Do not add facts, names or years that are not in the conversation."""
    intent, route, query = "explain", "documents" if documents else "general", question
    try:
        raw = llm_chat([{"role": "user", "content": prompt}], CHAT_MODEL, response_format=ROUTE_SCHEMA, max_tokens=100, temperature=0.0)
        data = parse_json_object(raw)
        intent, route = data["intent"], data["needs"]
        query = data["search"].strip() or question
    except (ValueError, KeyError) as e:
        logger.warning(f"Routing reply unusable, using rules only: {e}")

    about_files = bool(documents) and about_documents(question)
    if not documents and route == "documents":
        route = "general"
    if about_files and not time_sensitive:
        route = "documents"
    elif time_sensitive:
        route = "hybrid" if about_files or route == "hybrid" else "web"
    time_sensitive = time_sensitive or route in ("web", "hybrid")
    if web_mode == "on" and route in ("general", "documents"):
        route = "hybrid" if route == "documents" else "web"
    elif web_mode == "off" and route in ("web", "hybrid"):
        route = "documents" if documents else "general"

    text = f"{question} {query}"
    kind = "research" if _RESEARCH.search(text) else "news" if _NEWS.search(text) else "facts"
    return Plan(intent, route, query, kind, time_sensitive)


# ---------------------------------------------------------------- teaching instructions

INTENT_NOTES = {
    "answer": "Give the answer in one to three sentences. Nothing else.",
    "explain": "Explain it clearly: the core idea first, then how it works, then one concrete example and where it is used in practice.",
    "lesson": "Teach it as a short lesson: what it is and why it matters, the fundamentals, the hard part broken into small steps, a worked example, and a real use.",
    "example": "Teach through one well-chosen example, worked all the way through, then state the general idea it shows.",
    "practice": "Give one exercise the student can do now: the goal, what they need, and numbered steps. Do not give the solution yet; offer to check their attempt.",
    "revise": "Write compact revision notes: key points, definitions and anything easily confused.",
    "quiz": "Ask 3 to 5 numbered questions that get harder. Do not give the answers. Tell the student to reply with theirs.",
    "chat": "Reply naturally and briefly.",
}

FORMAT_NOTES = {
    "pictorial": "This student prefers pictures. Lay ideas out so they can be seen: a comparison table, or stages joined by arrows (A → B → C), and describe how things look or where they sit. Keep paragraphs to two sentences.",
    "vocal": "This student prefers listening. Write as a friendly teacher talking: flowing spoken sentences, \"you\" and \"we\", and a short story or everyday analogy. No tables, bullet lists, headings or symbols that are awkward to read aloud.",
    "kinesthetic": "This student prefers doing. Start with something they can try within a minute, then explain what it showed them. Use numbered steps, and for programming or maths give code or a calculation to run.",
    "memorizer": "This student prefers reading and memorising. Write structured notes: a bold term with its definition, numbered key points, a one-line summary, and a mnemonic when a natural one exists.",
}

LEVEL_NOTES = {
    "beginner": "Level: beginner. Assume no background. Define every technical term in plain words when it first appears, and use everyday examples.",
    "intermediate": "Level: intermediate. Assume the basics. Use the proper terms, briefly explaining the less common ones.",
    "advanced": "Level: advanced. Skip the basics. Be precise, include mechanisms, edge cases and trade-offs, and use full technical vocabulary.",
}


HANDS_ON_LESSON = "Teach it as a short hands-on lesson, in this order: something to try right now, what just happened and why, the idea in general, a slightly harder thing to try, and a real use."


def teaching_notes(intent: str, style: Optional[str], level: str, gaps: List[str]) -> str:
    hands_on = style == "kinesthetic" and intent in ("lesson", "explain")
    notes = [f"What the student wants: {HANDS_ON_LESSON if hands_on else INTENT_NOTES.get(intent, INTENT_NOTES['explain'])}"]
    if intent not in ("answer", "chat"):
        if style in FORMAT_NOTES:
            notes.append("Most important, shape the whole reply around how they learn. " + FORMAT_NOTES[style])
        notes.append(LEVEL_NOTES[level])
        if gaps:
            notes.append("This student has recently struggled with: " + "; ".join(gaps)
                         + ". If it is relevant, clear that up without mentioning their mistake.")
    return "\n".join(f"- {n}" for n in notes)


# ---------------------------------------------------------------- learning aids

TEACHING_INTENTS = {"explain", "lesson", "example", "revise"}
AID_LABELS = {
    "pictorial": "Drawing a diagram",
    "vocal": "Preparing a spoken recap",
    "kinesthetic": "Setting up an exercise",
    "memorizer": "Making flashcards",
}


def _object(**properties) -> dict:
    return {"type": "object", "properties": properties, "required": list(properties)}


def _list(item: dict, low: int, high: int) -> dict:
    return {"type": "array", "items": item, "minItems": low, "maxItems": high}


def _text(limit: int) -> dict:
    """A string with a length limit, which stops a small model from rambling inside a field."""
    return {"type": "string", "maxLength": limit}


# Keys are named so that alphabetical order is the order they should be written in.
AID_SCHEMAS = {
    "pictorial": _object(heading=_text(80), stages=_list(_object(name=_text(40), parts=_list(_text(32), 0, 4), what=_text(110)), 3, 6)),
    "vocal": _object(recap=_text(600), terms=_list(_object(name=_text(50), plain_meaning=_text(120)), 2, 4)),
    "kinesthetic": _object(challenge=_text(300), starter_code=_text(500), steps=_list(_text(180), 2, 6), worked_solution=_text(700)),
    "memorizer": _object(cards=_list(_object(cue=_text(120), meaning=_text(170)), 4, 6), memory_tip=_text(200)),
}
AID_PROMPTS = {
    "pictorial": '"aid": a flow diagram of the explanation. "heading" is its title. "stages" are 3 to 6 boxes in order. Each has a "name" (1-4 words), up to 4 "parts" inside it (1-4 words each, may be empty) and "what" happens there (under 12 words).',
    "vocal": '"aid": "recap" is three sentences to be read aloud that sum it up like a teacher closing a lesson. "terms" lists 2 to 4 key words from the explanation that are worth saying out loud, each with a "plain_meaning" under 12 words.',
    "kinesthetic": '"aid": a hands-on exercise about this. "challenge" is the task in one or two sentences. "starter_code" is short, complete, runnable code with a gap to fill in, only if the topic is programming, data or maths; otherwise "". "steps" are what to do. "worked_solution" is the full solution or expected result.',
    "memorizer": '"aid": "cards" are 4 to 6 flashcards, each with a "cue" (a question or term) and its "meaning" (under 25 words). "memory_tip" is one mnemonic or association that really fits, or "".',
}


def build_aid(question: str, answer: str, style: Optional[str], level: str) -> Optional[dict]:
    """One structured follow-up to an explanation: a format-specific aid and a question to check understanding."""
    properties = {"check": _object(ask=_text(220), good_answer=_text(350)), "topic": _text(50)}
    aid_prompt = ""
    if style in AID_SCHEMAS:
        properties["aid"] = AID_SCHEMAS[style]
        aid_prompt = f"- {AID_PROMPTS[style]}\n"
    prompt = f"""A tutor just gave the explanation below to a {level} student. Create follow-up material as JSON, using only what the explanation says.

Student asked: {question[:600]}

Explanation:
---
{answer[:6000]}
---

{aid_prompt}- "check": one short question ("ask") that shows whether the student understood the main idea rather than remembered a phrase, and what a "good_answer" covers in one or two sentences.
- "topic": the subject in 1 to 4 words."""
    for temperature in (0.2, 0.6):
        try:
            raw = llm_chat([{"role": "user", "content": prompt}], CHAT_MODEL, response_format=_object(**properties), max_tokens=1000, temperature=temperature)
            data = parse_json_object(raw)
            aid = {"kind": style, **data["aid"]} if style in AID_SCHEMAS else None
            return {"topic": data["topic"].strip()[:60], "check": data["check"], "aid": aid}
        except (ValueError, KeyError, TypeError) as e:
            logger.warning(f"Learning aid unusable: {e}")
    return None
