from types import SimpleNamespace

import pytest

from egx_mi.nlp.entity_linking import normalize
from egx_mi.nlp.guardrails import run_guardrails
from egx_mi.nlp.sentiment.base import SentimentResult


def row(body="x" * 200, link_confidence=1.0):
    return SimpleNamespace(body=body, link_confidence=link_confidence)


def test_good_score_passes():
    res = SentimentResult(score=0.7, label="positive", confidence=0.9)
    assert run_guardrails(row(), res).passed


def test_failures_are_explained():
    res = SentimentResult(score=-0.5, label="positive", confidence=0.3)
    out = run_guardrails(row(body="short", link_confidence=0.2), res)
    assert not out.passed
    assert set(out.reasons) == {"low_model_confidence", "weak_company_link",
                                "article_too_short", "label_score_contradiction"}


def test_sentiment_result_is_validated():
    with pytest.raises(ValueError):
        SentimentResult(score=1.5, label="positive", confidence=0.9)
    with pytest.raises(ValueError):
        SentimentResult(score=0.1, label="bullish", confidence=0.9)


def test_arabic_normalisation():
    assert normalize("أبوقير  للأسمدة") == normalize("ابوقير للاسمده")
