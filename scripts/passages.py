"""Search for strict sources: fewer, longer passages than normal chat, ranked by keywords and by meaning.

The evidence check needs a sentence together with its surroundings. The index holds 500-character chunks, so neighbouring
chunks on the same page are joined here, and documents don't have to be indexed again.
On 120 development questions this let 50 of 60 answerable questions through the check, against 46 with normal chat search;
a re-ranking model on top made no clear difference.
"""
import re
import unicodedata
from collections import Counter
from typing import List, Sequence, Tuple

import numpy as np

from scripts.ingest import get_embedder, get_vectorstore

TOP, DEPTH, RRF_K, OVERLAP = 3, 50, 60, 50
_STOP = set("a an and are as at be been but by did do does for from had has have he her his how i if in is it its of on or she that the their them they "
            "this to was we were what when where which who whom whose why will with would you your".split())

Window = Tuple[Tuple[int, ...], str]  # (positions of the joined chunks, text)


def _words(text: str) -> List[str]:
    # Undo what PDFs do to words: "pre-\ntraining" and the joined letters in "ﬁnetune".
    text = re.sub(r"(?<=\w)-\s*\n\s*(?=\w)", "", unicodedata.normalize("NFKC", text))
    return [w for w in re.findall(r"\w+", text.lower()) if w not in _STOP]


def _join(first: str, second: str) -> str:
    """Join neighbouring chunks, dropping the text they share."""
    for n in range(min(OVERLAP + 10, len(first), len(second)), 5, -1):
        if first.endswith(second[:n]):
            return first + second[n:]
    return f"{first} {second}"


def windows(texts: List[str], groups: Sequence) -> List[Window]:
    """Every pair of neighbouring chunks in the same group (page), and single chunks that have no neighbour."""
    out, n = [], len(texts)
    for i in range(n):
        if i + 1 < n and groups[i] == groups[i + 1]:
            out.append(((i, i + 1), _join(texts[i], texts[i + 1])))
        elif i == 0 or groups[i] != groups[i - 1]:
            out.append(((i,), texts[i]))
    return out


def _bm25(question: str, texts: List[str]) -> np.ndarray:
    counts = [Counter(_words(t)) for t in texts]
    lengths = np.array([sum(c.values()) for c in counts], float)
    norm = 1.2 * (0.25 + 0.75 * lengths / max(lengths.mean(), 1))
    score = np.zeros(len(texts))
    for word in set(_words(question)):
        tf = np.array([c[word] for c in counts], float)
        found = (tf > 0).sum()
        score += tf * 2.2 / (tf + norm) * np.log(1 + (len(texts) - found + 0.5) / (found + 0.5))
    return score


def rank(question: str, texts: List[str], groups: Sequence, similarity: np.ndarray) -> List[Window]:
    """The best passages that don't overlap. similarity holds one meaning score per chunk."""
    found = windows(texts, groups)
    if not found:
        return []
    meaning = np.array([max(similarity[i] for i in ids) for ids, _ in found])
    fused = np.zeros(len(found))
    for scores in (meaning, _bm25(question, [t for _, t in found])):
        best = np.argsort(-scores, kind="stable")[:DEPTH]
        fused[best] += 1 / (RRF_K + np.arange(1, len(best) + 1))
    chosen: List[Window] = []
    used: set = set()
    for i in np.argsort(-fused, kind="stable"):
        if not used.intersection(found[i][0]):
            chosen.append(found[i])
            used.update(found[i][0])
        if len(chosen) == TOP:
            break
    return chosen


def search(question: str, documents: List[str]) -> List[Tuple[str, str]]:
    """The passages closest to the question, as ("file name, p. N", text)."""
    found = get_vectorstore().get(where={"source": {"$in": documents}}, include=["documents", "metadatas", "embeddings"])
    rows = sorted(zip(found["metadatas"], found["documents"], found["embeddings"]), key=lambda r: (r[0]["source"], r[0]["chunk"]))
    if not rows:
        return []
    metas, texts, vectors = zip(*rows)
    vectors = np.asarray(vectors, float)
    query = np.asarray(get_embedder().embed_query(question), float)
    similarity = vectors @ query / (np.linalg.norm(vectors, axis=1) * np.linalg.norm(query) + 1e-9)
    places = [(m["source"], int(m.get("page", 0)) + 1) for m in metas]
    return [("{}, p. {}".format(*places[ids[0]]), text) for ids, text in rank(question, list(texts), places, similarity)]
