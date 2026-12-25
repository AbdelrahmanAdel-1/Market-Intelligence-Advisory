"""
Evaluation & Guardrail Layer (EGX Insight architecture, Figure 3).

Direct-only PoC quality gate between NLP Level 1 (Laya sentiment + financial event extraction) and NLP Level 2
(company-date feature engineering). For every Prediction Packet it runs guardrails G1-G8,
builds a Guardrail Evaluation Report and gives exactly one decision: PASS, REVIEW or REJECT.

Feedback Layer (v0.9) and Loop 1: REVIEW units are analysed (error_analysis.py, taxonomy E1-E6 in taxonomy.py),
routed (routing.py), and - when the error is model-correctable - sent back to the SAME model with a Structured
Feedback Packet (feedback.py, correction.py); the corrected output passes G1-G8 again (loop1.py) and every step is
recorded (feedback_repository.py).

Feedback Loop 2 (v1.0): recurring patterns in the repository (loop2.py) are routed to Component G (prompt / system
proposals, prompt_optimization.py), Component H (verified-data fine-tuning, fine_tuning.py) or to the responsible
upstream owner; candidates are released only through independent validation (release.py). service.py composes
everything for the batch run and the HTTP API (api.py, Swagger at /docs).

v1.3: four unified schemas (unified_schemas.py) and exactly two feedback paths for REVIEW articles. Every guardrail gives
one structure (01); a REVIEW article gets one Evaluation Feedback (02), one ticket for NLP Level 1 (03, tickets.py) and
one long-term record (04, long_term.py). PASS and REJECT are separate branches without a feedback path.

    python -m egx_mi.nlp.evaluation_layer.run --help
"""
from egx_mi.nlp.evaluation_layer.contracts import (  # noqa: F401
    Decision,
    ErrorItem,
    GuardrailEvaluationReport,
    GuardrailResult,
    PredictionPacket,
)
from egx_mi.nlp.evaluation_layer.config import load_config  # noqa: F401
from egx_mi.nlp.evaluation_layer.pipeline import evaluate_packets  # noqa: F401

LAYER_VERSION = "1.3.0"
