"""Model A: EduMind's exponential learner model (backend/learner.py), and model D, its confidence-aware variant.

The app keeps a global ability and one ability per topic, each starting at 0.5 and moved by a <- a + w (result - a),
rounded to 4 decimals (w = 0.25 global, 0.35 topic). When it needs a level for a topic with at least 2 pieces of
evidence it uses the topic ability, otherwise the global one. The prediction here follows that rule.
"""
from __future__ import annotations

from dataclasses import dataclass, asdict

import numpy as np


@dataclass
class ExponentialModel:
    global_weight: float = 0.25
    topic_weight: float = 0.35
    initial: float = 0.5
    min_topic_evidence: int = 2
    round_like_app: bool = True      # the app stores round(a, 4)
    name: str = "A0_exponential_shipped"

    def params(self) -> dict:
        return asdict(self)

    def fit(self, train) -> "ExponentialModel":  # nothing to fit; settings are chosen by grid search on validation
        return self

    def _nudge(self, old: float, target: float, weight: float) -> float:
        new = old + weight * (target - old)
        return round(new, 4) if self.round_like_app else new

    def predict(self, df, observed: str = "correct", confidence: str | None = None) -> np.ndarray:
        """P(correct) for each row, computed before that row's update. With `confidence`, each step is scaled by it (model D)."""
        users, skills, obs = df["user_id"].to_numpy(), df["skill_id"].to_numpy(), df[observed].to_numpy(dtype=float)
        conf = df[confidence].to_numpy(dtype=float) if confidence else np.ones(len(df))
        out = np.empty(len(df))
        current_user, ability, topics = None, self.initial, {}
        for i in range(len(df)):
            if users[i] != current_user:
                current_user, ability, topics = users[i], self.initial, {}
            t_ability, t_evidence = topics.get(skills[i], (self.initial, 0))
            out[i] = t_ability if t_evidence >= self.min_topic_evidence else ability
            c = conf[i]
            ability = self._nudge(ability, obs[i], self.global_weight * c)
            topics[skills[i]] = (self._nudge(t_ability, obs[i], self.topic_weight * c), t_evidence + 1)
        return np.clip(out, 1e-6, 1 - 1e-6)


def confidence_aware(**kwargs) -> ExponentialModel:
    """Model D: a <- a + w * c * (result - a). Use predict(..., confidence=<column>)."""
    kwargs.setdefault("name", "D_confidence_aware")
    kwargs.setdefault("round_like_app", False)
    return ExponentialModel(**kwargs)


def app_level(ability: float, evidence: int, min_evidence: int = 3) -> str:
    """The app's level rule (learner._level)."""
    if evidence < min_evidence:
        return "intermediate"
    return "beginner" if ability < 0.38 else "advanced" if ability > 0.72 else "intermediate"
