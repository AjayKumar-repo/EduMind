"""Reference rows: the overall training correct-rate, and each item's training correct-rate (smoothed)."""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np


@dataclass
class OverallRate:
    name: str = "R0_overall_rate"
    rate: float = 0.5

    def params(self) -> dict:
        return {"rate": self.rate}

    def fit(self, train, observed: str = "correct") -> "OverallRate":
        self.rate = float(train[observed].mean())
        return self

    def predict(self, df, observed: str = "correct", confidence=None) -> np.ndarray:
        return np.full(len(df), self.rate)


@dataclass
class ItemRate:
    """(correct + prior_weight * overall) / (answers + prior_weight) per item; unseen items get the overall rate."""
    prior_weight: float = 5.0
    name: str = "R1_item_rate"
    overall: float = 0.5
    rates: dict = field(default_factory=dict)

    def params(self) -> dict:
        return {"prior_weight": self.prior_weight, "overall": self.overall, "items": len(self.rates)}

    def fit(self, train, observed: str = "correct") -> "ItemRate":
        self.overall = float(train[observed].mean())
        g = train.groupby("item_id")[observed].agg(["sum", "count"])
        self.rates = ((g["sum"] + self.prior_weight * self.overall) / (g["count"] + self.prior_weight)).to_dict()
        return self

    def predict(self, df, observed: str = "correct", confidence=None) -> np.ndarray:
        return df["item_id"].map(self.rates).fillna(self.overall).to_numpy(dtype=float)
