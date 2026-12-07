"""
Option A: an Arabic transformer classifier (e.g. an AraBERT / CAMeLBERT sentiment
checkpoint, ideally fine-tuned on financial text).   Owner: <team member>

TODO
- Choose a checkpoint; note its training data in docs/decisions/.
- Arabic news is long: score title + first ~400 tokens, or the sentences that mention the company.
- Map the classifier's probabilities to score = P(pos) - P(neg), confidence = max probability.
"""
from egx_mi.nlp.sentiment.base import SentimentModel, SentimentResult


class TransformerSentiment(SentimentModel):
    model_name = "arabic-transformer"
    version = "0.0"

    def __init__(self, checkpoint: str):
        self.checkpoint = checkpoint      # from transformers import pipeline

    def score(self, title: str, body: str, company_name: str) -> SentimentResult:
        raise NotImplementedError
