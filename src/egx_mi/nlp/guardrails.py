"""
Guardrails: decide whether a sentiment score is trustworthy enough to feed Model B.
A failed check never deletes anything: the score is stored with passed_guardrails = false,
the reasons are recorded, and the case goes to review_queue for a human.

Owner: <your name>

Each check is a small function returning a reason string (failed) or None (passed),
so checks can be added, removed and measured one by one in the evaluation.

TODO (design decisions to make and document in docs/decisions/):
- thresholds below
- duplicate stories: keep the first article per content_hash, or down-weight copies?
- cross-model check: once two models exist, flag pairs where they disagree strongly
"""
from __future__ import annotations

from dataclasses import dataclass, field

MIN_MODEL_CONFIDENCE = 0.6      # TODO: tune on the labelled sample
MIN_LINK_CONFIDENCE = 0.5       # how sure entity linking is that the article is about the company
MIN_BODY_CHARS = 80             # very short items (headlines only, tickers lists) are unreliable


@dataclass
class GuardrailResult:
    passed: bool
    reasons: list[str] = field(default_factory=list)


def check_confidence(row, res):
    if res.confidence < MIN_MODEL_CONFIDENCE:
        return "low_model_confidence"


def check_link(row, res):
    if row.link_confidence is not None and row.link_confidence < MIN_LINK_CONFIDENCE:
        return "weak_company_link"


def check_length(row, res):
    if len(row.body or "") < MIN_BODY_CHARS:
        return "article_too_short"


def check_label_score_agree(row, res):
    if (res.label == "positive" and res.score < 0) or (res.label == "negative" and res.score > 0):
        return "label_score_contradiction"


CHECKS = [check_confidence, check_link, check_length, check_label_score_agree]


def run_guardrails(row, res) -> GuardrailResult:
    reasons = [r for r in (chk(row, res) for chk in CHECKS) if r]
    return GuardrailResult(passed=not reasons, reasons=reasons)
