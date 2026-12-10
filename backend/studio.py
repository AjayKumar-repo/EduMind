"""Studio generators: mind maps and two-host audio overviews built from the student's PDFs."""
import json
import logging
from typing import Dict, List

from backend.llm_config import CHAT_MODEL, llm_chat, parse_json_object

logger = logging.getLogger(__name__)

MAX_SOURCE_CHARS = 16_000  # ~4k tokens of document text, leaving room for the output in the model's context
EXCERPTS = 8  # longer documents are sampled as this many evenly spaced passages

# The model is constrained to these shapes while it writes, so replies are always well-formed JSON.
# Ollama makes the model write keys in alphabetical order, hence name < note < points.
_LEAF = {"type": "object", "properties": {"name": {"type": "string"}, "note": {"type": "string"}}, "required": ["name", "note"]}
_BRANCH = {
    "type": "object",
    "properties": {"name": {"type": "string"}, "note": {"type": "string"},
                   "points": {"type": "array", "items": _LEAF, "minItems": 2, "maxItems": 5}},
    "required": ["name", "note", "points"],
}
MINDMAP_SCHEMA = {
    "type": "object",
    "properties": {"name": {"type": "string"}, "points": {"type": "array", "items": _BRANCH, "minItems": 4, "maxItems": 7}},
    "required": ["name", "points"],
}
AUDIO_SCHEMA = {
    "type": "object",
    "properties": {
        "title": {"type": "string"},
        "segments": {"type": "array", "minItems": 14, "maxItems": 22, "items": {
            "type": "object",
            "properties": {"speaker": {"type": "string", "enum": ["Maya", "Leo"]}, "text": {"type": "string"}},
            "required": ["speaker", "text"],
        }},
    },
    "required": ["title", "segments"],
}

MINDMAP_PROMPT = """Build a study mind map of the material below.

Return ONLY a JSON object, no prose and no code fences, with this shape:
{{"name": "central topic, 2-5 words",
  "points": [
    {{"name": "main branch, 1-4 words", "note": "one short sentence explaining it",
      "points": [{{"name": "sub-point, 1-5 words", "note": "one short sentence"}}]}}
  ]}}

Rules:
- 4 to 7 main branches covering the material's major themes, in a logical teaching order.
- Each main branch has 2 to 5 sub-points.
- Titles are short noun phrases a student would put on a flashcard. Notes are factual and specific to the material.
- Use only information in the material.

Material ({source_names}):
---
{text}
---"""

AUDIO_PROMPT = """Write the script for a short, engaging study podcast that walks a student through the material below.

Two hosts:
- Maya: the guide. Explains clearly, uses concrete examples and analogies.
- Leo: the curious learner. Asks the questions a student would ask, summarises in his own words, occasionally gets something slightly wrong so Maya can correct it.

Return ONLY a JSON object, no prose and no code fences:
{{"title": "episode title, under 8 words",
  "segments": [{{"speaker": "Maya", "text": "..."}}, {{"speaker": "Leo", "text": "..."}}]}}

Rules:
- 14 to 22 segments, roughly 3 to 4 minutes when read aloud. Each segment 1 to 4 sentences.
- Open with a one-line hook about why this topic matters, cover the most important ideas in a logical order, and close with a quick recap of 3 key takeaways.
- Write for the ear: natural spoken sentences, no Markdown, no bullet points, no emoji, no stage directions, no URLs. Spell out symbols (say "percent", not "%").
- Use only information in the material.

Material ({source_names}):
---
{text}
---"""


def _clip(text: str) -> str:
    text = text.strip()
    if len(text) <= MAX_SOURCE_CHARS:
        return text
    # Sample the whole document rather than only its beginning.
    size = MAX_SOURCE_CHARS // EXCERPTS
    step = (len(text) - size) / (EXCERPTS - 1)
    return "\n[...]\n".join(text[int(i * step) : int(i * step) + size] for i in range(EXCERPTS))


def _clean_node(node: dict, depth: int = 0) -> Dict:
    title = str(node.get("name", "")).strip() or "Untitled"
    cleaned = {"title": title[:80], "note": str(node.get("note", "")).strip()[:240], "children": []}
    if depth < 3:
        for child in node.get("points") or []:
            if isinstance(child, dict):
                cleaned["children"].append(_clean_node(child, depth + 1))
    return cleaned


def build_mindmap(text: str, source_names: List[str]) -> Dict:
    prompt = MINDMAP_PROMPT.format(text=_clip(text), source_names=", ".join(source_names))
    for attempt in range(2):
        raw = llm_chat([{"role": "user", "content": prompt}], model=CHAT_MODEL, response_format=MINDMAP_SCHEMA, max_tokens=3000)
        try:
            tree = _clean_node(parse_json_object(raw))
            if tree["children"]:
                return tree
        except (ValueError, json.JSONDecodeError) as e:
            logger.warning(f"Mind map JSON unusable (attempt {attempt + 1}): {e}")
    raise ValueError("The AI did not return a usable mind map. Please try again.")


def build_audio_script(text: str, source_names: List[str]) -> Dict:
    prompt = AUDIO_PROMPT.format(text=_clip(text), source_names=", ".join(source_names))
    for attempt in range(2):
        raw = llm_chat([{"role": "user", "content": prompt}], model=CHAT_MODEL, response_format=AUDIO_SCHEMA, max_tokens=3000)
        try:
            data = parse_json_object(raw)
            segments = [
                {"speaker": "Leo" if str(s.get("speaker", "")).strip().lower().startswith("leo") else "Maya",
                 "text": str(s.get("text", "")).strip()}
                for s in data.get("segments") or []
                if isinstance(s, dict) and str(s.get("text", "")).strip()
            ]
            if len(segments) >= 4:
                return {"title": str(data.get("title", "Audio overview")).strip()[:80], "segments": segments}
        except (ValueError, json.JSONDecodeError) as e:
            logger.warning(f"Audio script JSON unusable (attempt {attempt + 1}): {e}")
    raise ValueError("The AI did not return a usable audio script. Please try again.")
