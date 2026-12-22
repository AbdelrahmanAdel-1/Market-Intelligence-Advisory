"""
Data contracts of the Evaluation & Guardrail Layer.

Unified architecture (Direct and Indirect news share one pipeline):
  Direct  : Entity Layer -> NLP L1 (Laya + LLM) -> Record Integration -> Evaluation -> L2
  Indirect: Qwen classification (relevance_score + scope) -> NLP L1 (Laya + LLM) -> Record
            Integration -> Evaluation -> L2
  news_origin ("direct" | "indirect") is assigned by Record Integration, never by a model.

Input  : PredictionPacket  - the evaluation unit, built by adapters.py (Record Integration):
             event_company     one (article, event, affected company) target
             event_scope       one Indirect event with no company target (market/sector/exposure)
             article_sentiment Laya-only record (the LLM found no event)
Output : GuardrailEvaluationReport - per packet: guardrail results, errors, severity,
                             affected fields, evidence, confidence, correctable flag, attempt
                             count, recommended status and the final decision.

JSON Schemas of both: docs/nlp/evaluation_layer/schemas/.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any, Optional

SCHEMA_VERSION = "evaluation-layer-contract-v0.3.0"

# Error taxonomy from the architecture (Figure 3).
ERROR_CLASSES = {
    "E1": "structural",
    "E2": "entity_and_target",
    "E3": "semantic_and_financial",
    "E4": "reliability",
    "E5": "data_and_temporal",
    "E6": "systematic",
}
SEVERITIES = ("minor", "major", "critical")


class Decision(str, Enum):
    PASS = "PASS"
    REVIEW = "REVIEW"
    REJECT = "REJECT"


class GuardrailStatus(str, Enum):
    PASS = "pass"                       # check ran and found nothing blocking
    FAIL = "fail"                       # check ran and found at least one error
    FLAG = "flag"                       # check ran; something worth recording, not an error
    NOT_APPLICABLE = "not_applicable"   # the packet kind has nothing for this check
    NOT_EVALUATED = "not_evaluated"     # needed input missing (e.g. no Laya output) - never a pass
    LOGGED = "logged"                   # G8 only
    DISABLED = "disabled"               # guardrail switched off by config (G5: deferred); never a pass


@dataclass
class ErrorItem:
    code: str
    error_class: str
    field: Optional[str]
    message: str
    severity: str = "major"
    correctable: bool = True
    evidence: Optional[str] = None
    guardrail: Optional[str] = None

    def __post_init__(self):
        if self.error_class not in ERROR_CLASSES:
            raise ValueError(f"unknown error class {self.error_class}")
        if self.severity not in SEVERITIES:
            raise ValueError(f"unknown severity {self.severity}")


@dataclass
class GuardrailResult:
    guardrail: str
    status: GuardrailStatus
    mandatory: bool
    errors: list[ErrorItem] = field(default_factory=list)
    flags: list[str] = field(default_factory=list)
    details: dict[str, Any] = field(default_factory=dict)

    @property
    def blocking(self) -> bool:
        return self.mandatory and self.status == GuardrailStatus.FAIL


@dataclass
class PredictionPacket:
    packet_id: str
    record_kind: str                         # "event_company" | "event_scope" | "article_sentiment"
    article_id: Any
    company_id: Any = None
    event_index: Optional[int] = None
    article: dict[str, Any] = field(default_factory=dict)   # text, timestamps, candidates, source
    news_type: Any = None
    event: Optional[dict[str, Any]] = None                  # raw event object from Qwen/LLM
    company: Optional[dict[str, Any]] = None                # raw affected-company object
    laya: Optional[dict[str, Any]] = None                   # Laya article-level record
    versions: dict[str, Any] = field(default_factory=dict)
    attempt_count: int = 0
    input_errors: list[ErrorItem] = field(default_factory=list)
    news_origin: Optional[str] = None                        # "direct" | "indirect" (Record Integration)
    upstream: Optional[dict[str, Any]] = None                # Indirect only: relevance_score, scope, provenance
    normalized_event: Optional[dict[str, Any]] = None        # event after Python normalization (audit)


@dataclass
class GuardrailEvaluationReport:
    packet_id: str
    article_id: Any
    company_id: Any
    event_index: Optional[int]
    record_kind: str
    results: list[GuardrailResult]
    errors: list[ErrorItem]
    severity: Optional[str]
    affected_fields: list[str]
    evidence: list[str]
    raw_confidence: Optional[float]
    calibrated_confidence: Optional[float]
    confidence_is_calibrated: bool
    correctable: Optional[bool]
    attempt_count: int
    recommended_status: Decision
    decision: Decision
    decision_reason: str
    reason_type: Optional[str]               # invalid_data | unresolved_prediction | recoverable_error
    enters_level2: bool
    conflict_flags: list[str]
    vector_9d: Optional[dict[str, Any]]
    versions: dict[str, Any]
    config_version: str
    config_hash: str
    schema_version: str = SCHEMA_VERSION
    evaluated_at: Optional[str] = None
    canonical_company_id: Optional[str] = None   # from G2 when a resolver is supplied; never guessed
    news_origin: Optional[str] = None            # direct | indirect (as assigned upstream)
    target_type: Optional[str] = None            # company | scope | None (article_sentiment)
    financial_scope: Optional[str] = None        # Indirect: upstream scope; Direct: firm_level
    upstream: Optional[dict[str, Any]] = None    # Indirect classification, unchanged
    event: Optional[dict[str, Any]] = None       # event_type, event_status, time_horizon, evidence level
    diagnostics: Optional[dict[str, Any]] = None  # reliability diagnostics (informational, uncalibrated)
    guardrail_status: Optional[dict[str, str]] = None  # G1..G8 -> status
    skipped_checks: list[dict[str, Any]] = field(default_factory=list)  # not_applicable/not_evaluated/disabled
    processing_ms: Optional[float] = None

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["recommended_status"] = self.recommended_status.value
        d["decision"] = self.decision.value
        for r in d["results"]:
            r["status"] = r["status"].value if isinstance(r["status"], Enum) else r["status"]
        return d
