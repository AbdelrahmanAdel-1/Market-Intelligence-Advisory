"""
One interface for every sentiment model, so they can be swapped and compared.

Every model returns, for one (article, company) pair:
    score       float in [-1, 1]   (-1 very negative, +1 very positive)
    label       'negative' | 'neutral' | 'positive'
    confidence  float in [0, 1]
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass


@dataclass
class SentimentResult:
    score: float
    label: str
    confidence: float
    raw_output: str | None = None    # keep the model's raw answer for debugging / guardrails

    def __post_init__(self):
        if not -1 <= self.score <= 1:
            raise ValueError(f"score out of range: {self.score}")
        if self.label not in ("negative", "neutral", "positive"):
            raise ValueError(f"bad label: {self.label}")


class SentimentModel(ABC):
    model_name: str = ""   # stored in nlp_models.model_name
    version: str = ""      # bump whenever the prompt / weights / thresholds change

    @abstractmethod
    def score(self, title: str, body: str, company_name: str) -> SentimentResult:
        """Sentiment of the article *towards this company* (not the article overall)."""
