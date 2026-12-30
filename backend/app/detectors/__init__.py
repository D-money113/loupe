"""Detection signals.

Every check returns `Signal` objects that speak one common language: log-odds.
0 means "no opinion", positive leans AI-generated, negative leans authentic.
Log-odds add up, so `fusion.py` can combine unrelated evidence with a sum.
"""
from __future__ import annotations

import math
from dataclasses import dataclass


@dataclass
class Signal:
    id: str
    group: str        # model | provenance | camera | pixels | motion | file
    title: str        # short, plain-language finding
    detail: str       # one or two sentences of explanation
    log_odds: float = 0.0
    quote: str = ""          # words copied from the file itself, shown as a quotation
    decisive: bool = False  # explicit declaration of origin, outranks statistics

    def to_dict(self) -> dict:
        lean = "neutral" if abs(self.log_odds) < 0.05 else "ai" if self.log_odds > 0 else "authentic"
        size = abs(self.log_odds)
        strength = "strong" if size >= 1.5 else "moderate" if size >= 0.5 else "weak"
        return {
            "id": self.id, "group": self.group, "title": self.title, "detail": self.detail,
            "lean": lean, "strength": strength if lean != "neutral" else "none",
            "weight": round(self.log_odds, 2),
            "quote": " ".join(self.quote.split())[:160],
        }


def logit(p: float) -> float:
    p = min(max(p, 1e-6), 1 - 1e-6)
    return math.log(p / (1 - p))


def sigmoid(x: float) -> float:
    return 1 / (1 + math.exp(-x)) if x >= 0 else math.exp(x) / (1 + math.exp(x))
