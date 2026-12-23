"""Non-LLM grading baselines: majority class, lexical overlap, lexical + embedding similarity, and + answer words (TF-IDF)."""
from __future__ import annotations

import re
from collections import Counter

import numpy as np
from scipy.sparse import csr_matrix, hstack
from sklearn.feature_extraction.text import ENGLISH_STOP_WORDS, TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import StandardScaler

TOKEN = re.compile(r"[a-z0-9]+")
LEXICAL_NAMES = ("precision", "recall", "f1", "precision_qd", "recall_qd", "f1_qd", "bigram_recall", "answer_len", "reference_len", "len_ratio")


def tokens(text: str) -> list[str]:
    return TOKEN.findall(text.lower())


def content(text: str) -> list[str]:
    return [t for t in tokens(text) if t not in ENGLISH_STOP_WORDS]


def _overlap(answer: set, reference: set) -> tuple[float, float, float]:
    common = len(answer & reference)
    p = common / len(answer) if answer else 0.0
    r = common / len(reference) if reference else 0.0
    return p, r, (2 * p * r / (p + r) if p + r else 0.0)


def lexical_features(question: str, reference: str, answer: str) -> list[float]:
    a, ref, q = set(content(answer)), set(content(reference)), set(content(question))
    p, r, f = _overlap(a, ref)
    pq, rq, fq = _overlap(a - q, ref - q)          # "question demoting": words copied from the question earn nothing
    at, rt = tokens(answer), tokens(reference)
    a_bi, r_bi = set(zip(at, at[1:])), set(zip(rt, rt[1:]))
    bigram_recall = len(a_bi & r_bi) / len(r_bi) if r_bi else 0.0
    return [p, r, f, pq, rq, fq, bigram_recall, len(at), len(rt), len(at) / max(1, len(rt))]


class Majority:
    def fit(self, X, y):
        self.label = Counter(y).most_common(1)[0][0]
        return self

    def predict(self, X):
        return [self.label] * X.shape[0]


def build_matrix(rows: list[dict], kind: str, embed_sims: np.ndarray | None, vectorizer: TfidfVectorizer | None):
    """kind: B0, B1, B2 or B3. embed_sims: n x 2 (student-reference, student-question cosine)."""
    lex = np.array([lexical_features(r["question"], r["reference_answer"], r["student_answer"]) for r in rows], dtype=float)
    if kind in ("B0", "B1"):
        return lex
    dense = np.hstack([lex, embed_sims])
    if kind == "B2":
        return dense
    return dense, vectorizer.transform([r["student_answer"] for r in rows])


class Baseline:
    """Fits scaling (and TF-IDF for B3) on the training rows only."""

    def __init__(self, kind: str, C: float = 1.0, class_weight: str | None = None, seed: int = 42):
        self.kind, self.C, self.class_weight, self.seed = kind, C, class_weight, seed

    def _x(self, rows, sims, fit: bool):
        if self.kind == "B3":
            if fit:
                self.vectorizer = TfidfVectorizer(ngram_range=(1, 2), min_df=2, sublinear_tf=True).fit([r["student_answer"] for r in rows])
            dense, sparse = build_matrix(rows, "B3", sims, self.vectorizer)
        else:
            dense, sparse = build_matrix(rows, self.kind, sims, None), None
        if fit:
            self.scaler = StandardScaler().fit(dense)
        dense = self.scaler.transform(dense)
        return hstack([csr_matrix(dense), sparse]).tocsr() if sparse is not None else dense

    def fit(self, rows, y, sims=None):
        X = self._x(rows, sims, fit=True)
        self.model = Majority() if self.kind == "B0" else LogisticRegression(C=self.C, class_weight=self.class_weight, max_iter=5000, random_state=self.seed)
        self.model.fit(X, y)
        return self

    def predict(self, rows, sims=None):
        return list(self.model.predict(self._x(rows, sims, fit=False)))

    def predict_proba(self, rows, sims=None, positive: str = "correct"):
        """P(positive class) for each row (logistic baselines only)."""
        proba = self.model.predict_proba(self._x(rows, sims, fit=False))
        return proba[:, list(self.model.classes_).index(positive)]
