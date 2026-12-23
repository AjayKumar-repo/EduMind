"""Model B: standard Bayesian Knowledge Tracing (Corbett & Anderson 1995), no forgetting, fitted by EM per skill.

Parameters per skill: prior (P(known) at the first answer), learn, guess, slip. Each fit is constrained to (0, 1) and
guess, slip <= max_guess / max_slip. Skills with fewer than `min_answers` training answers, and skills never seen in
training, use one pooled set of parameters fitted on all training sequences; `fallback_skills` lists them.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

EPS = 1e-4


def _pad(sequences: list[np.ndarray]) -> tuple[np.ndarray, np.ndarray]:
    length = max(len(s) for s in sequences)
    obs = np.zeros((len(sequences), length))
    mask = np.zeros((len(sequences), length), dtype=bool)
    for i, s in enumerate(sequences):
        obs[i, : len(s)], mask[i, : len(s)] = s, True
    return obs, mask


def _e_step(obs, mask, prior, learn, guess, slip):
    """Scaled forward-backward for a 2-state HMM (0 = not known, 1 = known). Padded steps emit 1 and carry no evidence."""
    n, T = obs.shape
    emit = np.empty((n, T, 2))
    emit[..., 0] = np.where(obs == 1, guess, 1 - guess)
    emit[..., 1] = np.where(obs == 1, 1 - slip, slip)
    emit[~mask] = 1.0
    A = np.array([[1 - learn, learn], [0.0, 1.0]])
    alpha, scale = np.empty((n, T, 2)), np.empty((n, T))
    a = np.array([1 - prior, prior]) * emit[:, 0]
    scale[:, 0] = a.sum(1)
    alpha[:, 0] = a / scale[:, :1]
    for t in range(1, T):
        a = (alpha[:, t - 1] @ A) * emit[:, t]
        scale[:, t] = a.sum(1)
        alpha[:, t] = a / scale[:, t : t + 1]
    beta = np.ones((n, T, 2))
    for t in range(T - 2, -1, -1):
        beta[:, t] = (emit[:, t + 1] * beta[:, t + 1]) @ A.T / scale[:, t + 1 : t + 2]
    gamma = alpha * beta
    # expected 0 -> 1 transitions between consecutive real steps
    xi01 = alpha[:, :-1, 0] * learn * emit[:, 1:, 1] * beta[:, 1:, 1] / scale[:, 1:]
    pair = mask[:, 1:]
    loglik = float(np.log(scale[mask]).sum())
    return gamma, xi01, pair, loglik


def fit_em(sequences: list[np.ndarray], start=(0.4, 0.1, 0.2, 0.1), iterations: int = 200, tol: float = 1e-6,
           max_guess: float = 0.49, max_slip: float = 0.49) -> dict:
    obs, mask = _pad(sequences)
    prior, learn, guess, slip = start
    previous = -np.inf
    for it in range(iterations):
        gamma, xi01, pair, loglik = _e_step(obs, mask, prior, learn, guess, slip)
        g0, g1 = gamma[..., 0] * mask, gamma[..., 1] * mask
        prior = gamma[:, 0, 1].mean()
        learn = (xi01 * pair).sum() / max((gamma[:, :-1, 0] * pair).sum(), 1e-12)
        guess = (g0 * (obs == 1)).sum() / max(g0.sum(), 1e-12)
        slip = (g1 * (obs == 0)).sum() / max(g1.sum(), 1e-12)
        prior, learn = (float(np.clip(x, EPS, 1 - EPS)) for x in (prior, learn))
        guess, slip = float(np.clip(guess, EPS, max_guess)), float(np.clip(slip, EPS, max_slip))
        if abs(loglik - previous) < tol * max(1.0, abs(loglik)):
            break
        previous = loglik
    loglik = _e_step(obs, mask, prior, learn, guess, slip)[3]
    return {"prior": prior, "learn": learn, "guess": guess, "slip": slip, "loglik": loglik, "iterations": it + 1,
            "answers": int(mask.sum()), "sequences": len(sequences)}


STARTS = ((0.4, 0.1, 0.2, 0.1), (0.2, 0.3, 0.1, 0.05), (0.6, 0.05, 0.3, 0.2))


def fit_best(sequences, **kw) -> dict:
    """EM from several starting points; keeps the highest training likelihood."""
    return max((fit_em(sequences, start=s, **kw) for s in STARTS), key=lambda r: r["loglik"])


def predict_step(L: float, p: dict) -> float:
    return L * (1 - p["slip"]) + (1 - L) * p["guess"]


def update_step(L: float, y: float, p: dict) -> float:
    if y >= 0.5:
        post = L * (1 - p["slip"]) / max(predict_step(L, p), 1e-12)
    else:
        post = L * p["slip"] / max(1 - predict_step(L, p), 1e-12)
    return post + (1 - post) * p["learn"]


def skill_sequences(df, observed: str = "correct") -> dict:
    """{skill: [array of 0/1 per learner, in order]} from a table sorted by user then order."""
    out: dict = {}
    for (skill, _user), grp in df.groupby(["skill_id", "user_id"], sort=False):
        out.setdefault(skill, []).append(grp[observed].to_numpy(dtype=float))
    return out


@dataclass
class BKT:
    min_answers: int = 200
    max_guess: float = 0.49
    max_slip: float = 0.49
    name: str = "B_bkt"
    skill_params: dict = field(default_factory=dict)
    pooled: dict | None = None
    fallback_skills: list = field(default_factory=list)

    def params(self) -> dict:
        return {"min_answers": self.min_answers, "max_guess": self.max_guess, "max_slip": self.max_slip,
                "pooled": self.pooled, "skills": self.skill_params, "fallback_skills": self.fallback_skills}

    def fit(self, train, observed: str = "correct") -> "BKT":
        seqs = skill_sequences(train, observed)
        kw = {"max_guess": self.max_guess, "max_slip": self.max_slip}
        self.pooled = fit_best([s for v in seqs.values() for s in v], **kw)
        self.skill_params, self.fallback_skills = {}, []
        for skill, s in seqs.items():
            if sum(len(x) for x in s) >= self.min_answers:
                self.skill_params[skill] = fit_best(s, **kw)
            else:
                self.fallback_skills.append(skill)
        return self

    def parameters_for(self, skill) -> dict:
        return self.skill_params.get(skill, self.pooled)

    def predict(self, df, observed: str = "correct", confidence: str | None = None) -> np.ndarray:
        users, skills, obs = df["user_id"].to_numpy(), df["skill_id"].to_numpy(), df[observed].to_numpy(dtype=float)
        out = np.empty(len(df))
        current_user, state = None, {}
        for i in range(len(df)):
            if users[i] != current_user:
                current_user, state = users[i], {}
            p = self.parameters_for(skills[i])
            L = state.get(skills[i], p["prior"])
            out[i] = predict_step(L, p)
            state[skills[i]] = update_step(L, obs[i], p)
        return np.clip(out, 1e-6, 1 - 1e-6)
