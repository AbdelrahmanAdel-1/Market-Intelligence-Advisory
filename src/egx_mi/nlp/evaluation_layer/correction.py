"""
Loop 1 correction interface: the corrective prompt goes back to the SAME model that made the prediction (architecture
Figure 3: Laya to Laya, LLM to LLM; no cross-model correction, no correction adapter, no fallback model).

The Decision Engine never calls a model directly. It calls a CorrectionProvider registered for the originating
model; the provider declares the model it executes, and both the registration and every response are checked
against the originating model (same_model()). Model execution itself lives outside this package:

* ExternalQueueCorrectionProvider - genuine JAIS execution runs on the extraction owner's GPU environment (Kaggle).
  The provider writes each correction request to a queue file and returns status 'pending_external'; when the owner
  returns the genuine responses (one JSON line per request_id), the same provider replays them.
* UnsupportedCorrectionProvider   - a model without a corrective interface (Laya is a fixed classifier: passing a
  feedback prompt to it is not a supported operation).
Test doubles (deterministic scripted providers) live in the tests and the research harness, never here.
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Protocol

from egx_mi.nlp.evaluation_layer.error_analysis import _uid
from egx_mi.nlp.evaluation_layer.feedback_repository import FeedbackStorageError, read_jsonl

OK, FAILED, TIMEOUT, UNSUPPORTED, PENDING = "ok", "provider_failure", "timeout", "unsupported", "pending_external"


@dataclass
class CorrectionRequest:
    request_id: str
    lineage_id: str
    article_id: str
    originating_model: dict[str, Any]
    attempt_number: int
    feedback_packet: dict[str, Any]
    original_output: Any
    article_text: str                      # delivered to the model; stored only as a hash in the repository
    timeout_s: float = 600.0

    def to_dict(self, include_text: bool = False) -> dict[str, Any]:
        d = asdict(self)
        if not include_text:
            d["article_text"] = f"[omitted {len(self.article_text)} chars]"
        return d


@dataclass
class CorrectionResponse:
    status: str                            # ok | provider_failure | timeout | unsupported | pending_external
    output: Any = None                     # the corrected model output (raw string or object), unchanged
    model_name: str | None = None       # model that actually produced it (must equal the originating model)
    model_version: str | None = None
    latency_s: float | None = None
    cost: float | None = None
    error: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)   # e.g. article_id, context_max_published_at

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class CorrectionProvider(Protocol):
    model_name: str
    capability: str

    def correct(self, request: CorrectionRequest) -> CorrectionResponse: ...


def same_model(originating: str | None, other: str | None) -> bool:
    return bool(originating) and originating == other


class CrossModelCorrection(ValueError):
    """A provider for another model was registered or used for this prediction."""


class ProviderRegistry:
    def __init__(self, providers: dict[str, CorrectionProvider] | None = None):
        self._p: dict[str, CorrectionProvider] = {}
        for name, prov in (providers or {}).items():
            self.register(name, prov)

    def register(self, model_name: str, provider: CorrectionProvider) -> None:
        if not same_model(model_name, getattr(provider, "model_name", None)):
            raise CrossModelCorrection(f"provider for {getattr(provider, 'model_name', None)!r} cannot be registered "
                                       f"for {model_name!r}: correction is same-model only")
        self._p[model_name] = provider

    def get(self, model_name: str | None) -> CorrectionProvider | None:
        return self._p.get(model_name) if model_name else None


class UnsupportedCorrectionProvider:
    capability = "none"

    def __init__(self, model_name: str, reason: str):
        self.model_name, self.reason = model_name, reason

    def correct(self, request: CorrectionRequest) -> CorrectionResponse:
        return CorrectionResponse(UNSUPPORTED, model_name=self.model_name, error=self.reason)


class ExternalQueueCorrectionProvider:
    """Hand-off to the genuine model environment. correct() never fabricates an output: without a recorded genuine
    response it queues the request (JSON Lines, article text included for the model) and returns pending_external."""
    capability = "structured_corrective_prompt (external execution)"

    def __init__(self, model_name: str, queue_path: str | Path, responses_path: str | Path | None = None):
        self.model_name = model_name
        self.queue_path = Path(queue_path)
        rows, self.response_errors = read_jsonl(responses_path)      # malformed lines: reported, request stays pending
        self.responses: dict[str, dict] = {str(r["request_id"]): r for r in rows if r.get("request_id")}

    def has_response(self, request_id: str) -> bool:
        return request_id in self.responses

    def usable_response(self, request_id: str) -> bool:
        """True only for an answer with an output: a recorded failure or timeout leaves the request pending."""
        return request_id in self.responses and self.responses[request_id].get("status", OK) == OK

    def _queued(self, request_id: str) -> dict | None:
        return next((q for q in read_jsonl(self.queue_path)[0] if q.get("request_id") == request_id), None)

    def queued_prediction(self, request_id: str) -> str | None:
        """original_prediction_id the queued request was made for (a response is valid for that prediction only)."""
        return ((self._queued(request_id) or {}).get("feedback_packet") or {}).get("original_prediction_id")

    def correct(self, request: CorrectionRequest) -> CorrectionResponse:
        r = self.responses.get(request.request_id)
        if r is not None:
            status = r.get("status", OK)                          # response file format: ok | failed | timeout
            status = FAILED if status == "failed" else status
            error = r.get("error")
            if status not in (OK, FAILED, TIMEOUT):
                status, error = FAILED, f"unknown response status {r.get('status')!r}"
            meta = r.get("metadata")
            return CorrectionResponse(status, output=r.get("output"), model_name=r.get("model_name"),
                                      model_version=r.get("model_version"), latency_s=r.get("latency_s"),
                                      cost=r.get("cost"), error=error, metadata=meta if isinstance(meta, dict) else {})
        try:
            if self._queued(request.request_id) is None:                        # one queue entry per request
                self.queue_path.parent.mkdir(parents=True, exist_ok=True)
                raw = self.queue_path.read_bytes() if self.queue_path.exists() else b""
                line = json.dumps(request.to_dict(include_text=True), ensure_ascii=False, default=str) + "\n"
                with self.queue_path.open("ab") as fh:
                    fh.write((b"\n" if raw and not raw.endswith(b"\n") else b"") + line.encode("utf-8"))
        except OSError as exc:              # a storage failure is not a model attempt: never consumes the budget
            raise FeedbackStorageError(f"correction queue {self.queue_path} is not writable: {exc}") from exc
        return CorrectionResponse(PENDING, model_name=self.model_name,
                                  error="queued for genuine execution in the model owner's environment")


def request_id(lineage: str, attempt: int, feedback_id: str) -> str:
    return _uid("req", lineage, attempt, feedback_id)
