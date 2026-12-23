"""
Evaluation & Guardrail Layer (EGX Insight architecture, Figure 3).

Direct-only PoC quality gate between NLP Level 1 (Laya sentiment + financial event extraction) and NLP Level 2
(company-date feature engineering). For every Prediction Packet it runs guardrails G1-G8,
builds a Guardrail Evaluation Report and gives exactly one decision: PASS, REVIEW or REJECT.

Out of scope here (excluded by the task): the Feedback Layer, Loop 1 corrections and
Loop 2 system improvement. REVIEW is therefore terminal: such records are stored for
people to look at and do not enter Level 2.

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

LAYER_VERSION = "0.7.0"
