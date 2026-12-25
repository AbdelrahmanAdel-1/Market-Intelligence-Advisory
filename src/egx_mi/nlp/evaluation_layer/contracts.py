"""
Data contracts of the Evaluation & Guardrail Layer.

Direct-only PoC: Direct Financial News -> Entity Layer (company IDs, candidates) -> NLP L1
(financial event LLM + Laya sentiment) -> Record Integration -> Evaluation G1-G8 -> decision -> Level 2.
Indirect News is outside the PoC: such records are rejected by G1 (unsupported_news_scope).

Input  : PredictionPacket  - the evaluation unit, built by adapters.py (Record Integration):
             event_company     one (article, event, affected company) target
             article_sentiment Laya-only record (the LLM found no event): audited, no company signal
Output : GuardrailEvaluationReport - per packet: guardrail results, errors, severity,
                             affected fields, evidence, confidence, correctable flag, attempt
                             count, recommended status and the final decision.

JSON Schemas of both: docs/nlp/evaluation_layer/schemas/.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any, Optional

SCHEMA_VERSION = "evaluation-layer-contract-v1.2.0"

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
# What a finding establishes (v1.2). All three prevent PASS; only an "error" can become a REJECT after failed corrections.
UNCERTAIN, MISSING_INFORMATION = "material_uncertainty", "missing_information"
FINDING_TYPES = ("error", UNCERTAIN, MISSING_INFORMATION)
# Placeholder event type of the removed Indirect testing schema: refused in config, rejected in input.
LEGACY_INDIRECT_EVENT_TYPES = ("indirect_event_1",)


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
    finding_type: str = "error"

    def __post_init__(self):
        if self.finding_type not in FINDING_TYPES:
            raise ValueError(f"unknown finding type {self.finding_type}")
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
    record_kind: str                         # "event_company" | "article_sentiment"
    article_id: Any
    company_id: Any = None
    event_index: Optional[int] = None
    article: dict[str, Any] = field(default_factory=dict)   # text, timestamps, candidates, source
    event: Optional[dict[str, Any]] = None                  # raw event object from Qwen/LLM
    company: Optional[dict[str, Any]] = None                # raw affected-company object
    laya: Optional[dict[str, Any]] = None                   # Laya article-level record
    versions: dict[str, Any] = field(default_factory=dict)
    attempt_count: int = 0
    input_errors: list[ErrorItem] = field(default_factory=list)
    normalized_event: Optional[dict[str, Any]] = None        # event after Python normalization (audit)
    # v0.8: one confidence per article (value, scope, source, inputs), shared by every packet of the article
    article_confidence: dict[str, Any] | None = None
    raw_company: dict[str, Any] | None = None             # affected company as received (before normalization)
    intensity_transform: dict[str, Any] | None = None     # original / normalized intensity and convention
    generation: dict[str, Any] | None = None              # v1.2 generation_status.generation_state (None: Laya-only run)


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
    # invalid_data | unresolved_prediction | recoverable_error | material_uncertainty | missing_information |
    # incomplete_evaluation
    reason_type: Optional[str]
    enters_level2: bool                      # PASS and not held by the article-level release protection
    conflict_flags: list[str]
    vector_9d: Optional[dict[str, Any]]
    versions: dict[str, Any]
    config_version: str
    config_hash: str
    schema_version: str = SCHEMA_VERSION
    evaluated_at: Optional[str] = None
    canonical_company_id: Optional[str] = None   # from G2 when a resolver is supplied; never guessed
    event: Optional[dict[str, Any]] = None       # event_type, event_status, time_horizon, impact_scope, evidence level
    diagnostics: Optional[dict[str, Any]] = None  # reliability diagnostics (informational, uncalibrated)
    guardrail_status: Optional[dict[str, str]] = None  # G1..G8 -> status
    skipped_checks: list[dict[str, Any]] = field(default_factory=list)  # not_applicable/not_evaluated/disabled
    processing_ms: Optional[float] = None
    # v0.7: unique id of this evaluation record within the run ("<run_id>-<seq>"), and the 1-based occurrence of
    # its packet_id in the run. packet_id keeps its meaning (article|event|target|attempt), so a repeated article
    # or packet shares the packet_id with its first occurrence; evaluation_id tells the records apart.
    evaluation_id: Optional[str] = None
    packet_occurrence: int = 1
    # v0.8: confidence is article-level (scope "article", source article_field | event_mean | None) and the
    # sentiment intensity transformation of Record Integration (original signed value, normalized unsigned value)
    confidence_scope: str | None = None
    confidence_source: str | None = None
    intensity_transform: dict[str, Any] | None = None
    # v1.2 article-level release (article_release.py): article decision, level2_status, held units and reasons
    article_release: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["recommended_status"] = self.recommended_status.value
        d["decision"] = self.decision.value
        for r in d["results"]:
            r["status"] = r["status"].value if isinstance(r["status"], Enum) else r["status"]
        return d
