"""Model C: an Elo-style model (Pelanek 2016): P(correct) = sigmoid(theta_user + theta_user,skill - difficulty_item).

Difficulties are learned in one ordered pass over the training learners, with an uncertainty-shrinking step
a / (1 + b * n_answers_seen). They are then frozen: test answers update only the learner's abilities.
An item not seen in training takes its skill's mean difficulty (weighted by answers), or 0 for a new skill.
These scores predict correctness; they are not psychological measures of ability.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np


def _sigmoid(x: float) -> float:
    return 1.0 / (1.0 + np.exp(-x))


@dataclass
class Elo:
    k_global: float = 0.4          # step for the learner's overall ability
    k_skill: float = 0.4           # step for the learner's skill-specific offset (0 = global ability only)
    difficulty_a: float = 1.0      # difficulty step during training: a / (1 + b n)
    difficulty_b: float = 0.05
    name: str = "C_elo"
    item_difficulty: dict = field(default_factory=dict)
    skill_difficulty: dict = field(default_factory=dict)

    def params(self) -> dict:
        return {"k_global": self.k_global, "k_skill": self.k_skill, "difficulty_a": self.difficulty_a,
                "difficulty_b": self.difficulty_b, "items": len(self.item_difficulty), "skills": len(self.skill_difficulty)}

    def _difficulty(self, item, skill) -> float:
        if item in self.item_difficulty:
            return self.item_difficulty[item]
        return self.skill_difficulty.get(skill, 0.0)

    def _run(self, df, observed: str, learn_difficulty: bool) -> np.ndarray:
        users, skills, items = df["user_id"].to_numpy(), df["skill_id"].to_numpy(), df["item_id"].to_numpy()
        obs = df[observed].to_numpy(dtype=float)
        seen: dict = {}
        out = np.empty(len(df))
        current_user, theta, offsets = None, 0.0, {}
        for i in range(len(df)):
            if users[i] != current_user:
                current_user, theta, offsets = users[i], 0.0, {}
            d = self._difficulty(items[i], skills[i])
            off = offsets.get(skills[i], 0.0)
            p = _sigmoid(theta + off - d)
            out[i] = p
            err = obs[i] - p
            theta += self.k_global * err
            offsets[skills[i]] = off + self.k_skill * err
            if learn_difficulty:
                n = seen.get(items[i], 0)
                self.item_difficulty[items[i]] = d - self.difficulty_a / (1 + self.difficulty_b * n) * err
                seen[items[i]] = n + 1
        if learn_difficulty:
            sums: dict = {}
            for item, skill in zip(items, skills):
                sums.setdefault(skill, []).append(self.item_difficulty[item])
            self.skill_difficulty = {s: float(np.mean(v)) for s, v in sums.items()}
        return out

    def fit(self, train, observed: str = "correct") -> "Elo":
        self.item_difficulty, self.skill_difficulty = {}, {}
        self._run(train, observed, learn_difficulty=True)
        return self

    def predict(self, df, observed: str = "correct", confidence: str | None = None) -> np.ndarray:
        return np.clip(self._run(df, observed, learn_difficulty=False), 1e-6, 1 - 1e-6)
