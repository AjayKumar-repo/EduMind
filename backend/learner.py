"""What EduMind has learned about the student: level, topics and feedback. Stored in user_data/learner.json.

The learning format (pictorial, vocal, kinesthetic, memorizer) is a preference the student can change at any
time, not a diagnosis. The level is estimated only after several pieces of evidence, and can be set by hand.
"""
import json
import logging
import os
import threading
import time
from typing import Dict, List, Literal, Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from backend import grading
from backend.llm_config import CHAT_MODEL, LLMError, llm_chat, parse_json_object

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/learner", tags=["learner"])

PROFILE_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "user_data", "learner.json")
FORMATS = ("pictorial", "vocal", "kinesthetic", "memorizer")
LEVELS = ("beginner", "intermediate", "advanced")
MIN_EVIDENCE = 3  # pieces of evidence needed before the estimate moves off "intermediate"
MAX_TOPICS = 60

Format = Literal["pictorial", "vocal", "kinesthetic", "memorizer"]
_lock = threading.Lock()


def _blank() -> dict:
    # ability runs from 0 (new to this) to 1 (advanced)
    return {"level_setting": "auto", "ability": 0.5, "evidence": 0, "topics": {}, "format_requests": {}}


def _load() -> dict:
    try:
        with open(PROFILE_PATH, encoding="utf-8") as f:
            return {**_blank(), **json.load(f)}
    except FileNotFoundError:
        return _blank()
    except (OSError, ValueError) as e:
        logger.error(f"Could not read the learner profile, using a blank one: {e}")
        return _blank()


def _save(profile: dict) -> None:
    os.makedirs(os.path.dirname(PROFILE_PATH), exist_ok=True)
    temp = PROFILE_PATH + ".tmp"
    with open(temp, "w", encoding="utf-8") as f:
        json.dump(profile, f, ensure_ascii=False, indent=1)
    os.replace(temp, PROFILE_PATH)


def _level(ability: float, evidence: int) -> str:
    if evidence < MIN_EVIDENCE:
        return "intermediate"
    return "beginner" if ability < 0.38 else "advanced" if ability > 0.72 else "intermediate"


def _nudge(old: float, target: float, weight: float = 0.25) -> float:
    return round(old + weight * (target - old), 4)


def _topic_key(topic: str) -> str:
    return " ".join(topic.split()).strip(" .?!").lower()[:60]


def record(target: float, topic: str = "", weak_point: Optional[str] = None) -> None:
    """Add one piece of evidence (0 = struggled, 1 = mastered), overall and for the topic."""
    with _lock:
        p = _load()
        p["ability"], p["evidence"] = _nudge(p["ability"], target), p["evidence"] + 1
        key = _topic_key(topic)
        if key:
            t = p["topics"].setdefault(key, {"name": topic.strip()[:60], "ability": 0.5, "evidence": 0, "weak_points": []})
            t["ability"], t["evidence"], t["last"] = _nudge(t["ability"], target, 0.35), t["evidence"] + 1, int(time.time() * 1000)
            if weak_point:
                t["weak_points"] = [weak_point[:160]] + [w for w in t["weak_points"] if w != weak_point[:160]][:2]
            elif target >= 0.9:
                t["weak_points"] = t["weak_points"][1:]  # a correct answer clears the most recent gap
            if len(p["topics"]) > MAX_TOPICS:
                del p["topics"][min(p["topics"], key=lambda k: p["topics"][k]["last"])]
        _save(p)


def view() -> dict:
    with _lock:
        p = _load()
    estimated = _level(p["ability"], p["evidence"])
    top = max(p["format_requests"], key=p["format_requests"].get, default=None)
    topics = sorted(p["topics"].values(), key=lambda t: t["last"], reverse=True)
    return {
        "level_setting": p["level_setting"],
        "level": estimated if p["level_setting"] == "auto" else p["level_setting"],
        "evidence": p["evidence"],
        "evidence_needed": MIN_EVIDENCE,
        "suggested_format": top if top and p["format_requests"][top] >= 3 else None,
        "topics": [{"name": t["name"], "mastery": round(t["ability"] * 100), "evidence": t["evidence"], "weak_points": t["weak_points"]} for t in topics[:12]],
    }


def teaching_context(question: str) -> Dict[str, object]:
    """The level to teach at, and known gaps on topics this question touches."""
    with _lock:
        p = _load()
    words = set(question.lower().replace("?", " ").replace(",", " ").split())
    related = [t for k, t in p["topics"].items() if set(w for w in k.split() if len(w) > 3) & words]
    level = p["level_setting"] if p["level_setting"] != "auto" else _level(p["ability"], p["evidence"])
    if p["level_setting"] == "auto":
        known = [t for t in related if t["evidence"] >= 2]
        if known:
            level = _level(sum(t["ability"] for t in known) / len(known), MIN_EVIDENCE)
    return {"level": level, "gaps": [w for t in related for w in t["weak_points"]][:3]}


# ---------------------------------------------------------------- checking understanding

VERDICTS = {"correct": 1.0, "partial": 0.5, "misunderstood": 0.0}

# The previous check, kept only so that earlier experiments can be rerun. On 450 expert-graded answers it accepted 1 of 150
# correct ones, because it wrote its comment on what was missing before the verdict. The app uses grading.py instead.
CHECK_PROMPT = """A student answered a quick question to check their understanding. Judge what they understood, not their wording, spelling or length.

Question: {ask}
What a good answer covers: {good_answer}
Student's answer: {answer}

Return JSON with, in this order:
- "comment": one or two sentences spoken directly to them as "you" (never "the student" or "they"). Say what they got right, then what is missing or mistaken and why. Be kind and specific. Don't just repeat the good answer.
- "gap": the specific idea they are missing or have wrong, in under 12 words, or "" if there is none.
- "verdict": "correct" if the key idea is there, "partial" if part of it is missing or vague, "misunderstood" if it is wrong, or if they don't know."""

CHECK_SCHEMA = {
    "type": "object",
    "properties": {"comment": {"type": "string", "maxLength": 400}, "gap": {"type": "string", "maxLength": 120}, "verdict": {"type": "string", "enum": list(VERDICTS)}},
    "required": ["comment", "gap", "verdict"],
}


class CheckAnswer(BaseModel):
    topic: str = Field("", max_length=200)
    ask: str = Field(..., max_length=1000)
    good_answer: str = Field(..., max_length=2000)
    answer: str = Field(..., min_length=1, max_length=4000)


class Feedback(BaseModel):
    kind: Literal["too_hard", "too_easy", "other_format"]
    topic: str = Field("", max_length=200)
    format: Optional[Format] = None


class LevelSetting(BaseModel):
    level_setting: Literal["auto", "beginner", "intermediate", "advanced"]


class TestResult(BaseModel):
    document: str = Field("", max_length=300)
    correct: int = Field(..., ge=0)
    total: int = Field(..., gt=0)


@router.get("")
def get_learner():
    return view()


@router.put("")
def set_level(setting: LevelSetting):
    with _lock:
        _save({**_load(), "level_setting": setting.level_setting})
    return view()


@router.delete("")
def forget_learner():
    with _lock:
        _save(_blank())
    return view()


@router.post("/check")
def check_understanding(req: CheckAnswer):
    if not req.answer.strip():
        raise HTTPException(status_code=400, detail="Write an answer first.")
    # The verdict comes from a rubric decided by code; feedback is written afterwards and cannot change it (see grading.py).
    try:
        rubric = grading.rubric(req.ask, req.good_answer, req.answer)
        verdict = grading.verdict(rubric, grading.RULE)
        note = grading.feedback(req.ask, req.good_answer, req.answer, verdict, rubric)
    except LLMError as e:
        raise HTTPException(status_code=502, detail=str(e))
    except ValueError:
        raise HTTPException(status_code=502, detail="Couldn't check that answer. Please try again.")
    gap = (note["gap"] or None) if verdict != "correct" else None
    record(VERDICTS[verdict], req.topic, gap)
    return {"verdict": verdict, "comment": note["comment"], "gap": gap, "learner": view()}


@router.post("/feedback")
def give_feedback(req: Feedback):
    if req.kind == "other_format":
        if not req.format:
            raise HTTPException(status_code=400, detail="Choose a format.")
        with _lock:
            p = _load()
            p["format_requests"][req.format] = p["format_requests"].get(req.format, 0) + 1
            _save(p)
    else:
        record(0.1 if req.kind == "too_hard" else 0.95, req.topic)
    return view()


@router.delete("/suggestion")
def clear_suggestion():
    with _lock:
        _save({**_load(), "format_requests": {}})
    return view()


@router.post("/test-result")
def add_test_result(req: TestResult):
    record(min(req.correct, req.total) / req.total, os.path.splitext(req.document)[0])
    return view()
