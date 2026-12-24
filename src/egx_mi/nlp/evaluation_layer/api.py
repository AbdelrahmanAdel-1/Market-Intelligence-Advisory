"""HTTP API of the Evaluation & Feedback Layer (FastAPI; Swagger UI at /docs, OpenAPI at /openapi.json).

Local service only (binds 127.0.0.1). Thin layer over service.FeedbackService: no evaluation, routing or correction
logic lives here. No endpoint runs model inference or training: Loop 1 corrections are queued for the model owner
(pending_external) and Component H only prepares and validates datasets. Article text is never echoed back.

Start (repository root):  python -m uvicorn egx_mi.nlp.evaluation_layer.api:app --app-dir src --host 127.0.0.1 --port 8000
then open http://127.0.0.1:8000/docs
Paths come from EGX_FEEDBACK_REPOSITORY, EGX_CORRECTION_QUEUE, EGX_CORRECTION_RESPONSES, EGX_ALIAS_REFERENCE,
EGX_PROMPT_REGISTRY (without a repository path an in-memory repository is used).
"""
from __future__ import annotations

from collections import Counter
from typing import Any, Literal

from fastapi import FastAPI, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field

from . import LAYER_VERSION
from .prompt_optimization import NotEligible
from .service import FeedbackService

MAX_TEXT = 200_000


class Article(BaseModel):
    model_config = ConfigDict(extra="allow")
    article_id: str = Field(min_length=1, max_length=64)
    article_text: str = Field(max_length=MAX_TEXT)
    published_at: str = Field(description="ISO-8601 with UTC offset")
    effective_trade_date: str | None = None
    collected_at: str | None = None
    source: str | None = None
    url: str | None = None
    company_ids: list[str] = Field(default_factory=list, description="Entity Layer candidates")


class Extraction(BaseModel):
    model_config = ConfigDict(extra="allow", protected_namespaces=())
    model_name: str = Field(min_length=1, examples=["jais3-7b-sft"])
    model_version: str | None = None
    prompt_version: str | None = None
    output: Any = Field(default=None, description="model output object or JSON string; null when generation failed")
    run_error: str | None = None
    pipeline_completeness: dict | None = None
    provenance: dict | None = None
    attempt_count: int = Field(default=0, ge=0)


class UnitRequest(BaseModel):
    article: Article
    extraction: Extraction
    laya: dict | None = None

    def parts(self) -> tuple[dict, dict, dict | None]:
        art, env = self.article.model_dump(), self.extraction.model_dump()
        env["article_id"] = art["article_id"] if env.get("article_id") is None else env["article_id"]
        return art, env, self.laya


class UnitDecision(BaseModel):
    packet_id: str
    record_kind: str | None
    company_id: str | None
    decision: Literal["PASS", "REVIEW", "REJECT"]
    error_codes: list[str]
    flags: list[str]
    enters_level2: bool


class EvaluateResponse(BaseModel):
    article_id: str
    units: list[UnitDecision]
    decisions: dict[str, int]
    reports: list[dict]


class RouteResponse(BaseModel):
    article_id: str
    attempts_used: int
    routes: list[dict]


class PacketResponse(BaseModel):
    eligible: bool
    packet: dict | None
    validation_errors: list[str]
    routes: list[dict]


class Loop1Response(BaseModel):
    article_id: str
    lineage_id: str
    stop_reason: str
    attempts_used: int
    max_attempts: int
    final_decisions: dict[str, str]
    level2_units: list[str]
    pending_external: bool
    queued_request_ids: list[str]
    note: str


class Loop2Request(BaseModel):
    verifications: list[dict] = Field(default_factory=list, description="human pattern verifications")
    rejected_g_patterns: list[str] = Field(default_factory=list)
    eligible_training_examples: int = Field(default=0, ge=0)


class ProposalRequest(BaseModel):
    pattern_id: str
    current_prompt_version: str
    register_candidate: bool = Field(default=False, description="register as a candidate prompt version (never stable)")


class DatasetRequest(BaseModel):
    records: list[dict] = Field(max_length=100_000)
    validation_start: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    test_start: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")


def _strip_text(obj: Any) -> Any:
    if isinstance(obj, dict):
        return {k: ("<redacted>" if k in ("article_text", "clean_body") else _strip_text(v)) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_strip_text(v) for v in obj]
    return obj


def create_app(service: FeedbackService | None = None) -> FastAPI:
    svc = service or FeedbackService.from_env()
    app = FastAPI(title="EGX Insight — Evaluation & Feedback Layer", version=LAYER_VERSION,
                  description="G1–G8 evaluation, Error Analysis (B), Routing (D), Structured Feedback, Loop 1 "
                              "(same-model correction, queued externally) and Loop 2 (patterns, Component G proposals, "
                              "Component H dataset preparation). No endpoint runs inference or training.")

    @app.get("/health", tags=["service"])
    def health() -> dict:
        return {"status": "ok", "layer_version": LAYER_VERSION, "config_version": svc.cfg["config_version"],
                "repository": type(svc.repository).__name__, "correction_queue_configured": svc.queue_path is not None,
                "alias_reference_loaded": "company_aliases" in svc.ctx}

    @app.post("/v1/evaluation/evaluate", response_model=EvaluateResponse, tags=["evaluation"])
    def evaluate(req: UnitRequest) -> dict:
        art, env, laya = req.parts()
        reps = svc.evaluate(art, env, laya)
        units = [{"packet_id": r["packet_id"], "record_kind": r.get("record_kind"), "company_id": r.get("company_id"),
                  "decision": r["decision"], "error_codes": [e["code"] for e in r.get("errors") or []],
                  "flags": r.get("conflict_flags") or [], "enters_level2": bool(r.get("enters_level2"))} for r in reps]
        return {"article_id": art["article_id"], "units": units, "decisions": dict(Counter(u["decision"] for u in units)),
                "reports": _strip_text(reps)}

    @app.post("/v1/evaluation/analyze", tags=["evaluation"])
    def analyze(req: UnitRequest) -> dict:
        art, env, laya = req.parts()
        return _strip_text(svc.analyze(art, env, laya))

    @app.post("/v1/evaluation/route", response_model=RouteResponse, tags=["evaluation"])
    def route(req: UnitRequest) -> dict:
        art, env, laya = req.parts()
        r = svc.route(art, env, laya)
        return {"article_id": art["article_id"], "attempts_used": r["attempts_used"], "routes": r["routes"]}

    @app.post("/v1/feedback/packet", response_model=PacketResponse, tags=["feedback loop 1"])
    def packet(req: UnitRequest) -> dict:
        art, env, laya = req.parts()
        return svc.build_packet(art, env, laya)

    @app.post("/v1/feedback/loop1", response_model=Loop1Response, tags=["feedback loop 1"])
    def loop1(req: UnitRequest) -> dict:
        art, env, laya = req.parts()
        o = svc.loop1(art, env, laya)
        qids = [r["payload"]["request_id"] for r in svc.repository.records("correction_attempt", o["lineage_id"])
                if r["payload"].get("provider_status") == "pending_external"]
        pending = o["stop_reason"] == "pending_external"
        note = ("correction request queued for genuine execution by the model owner; no output was generated here"
                if pending else "no correction was queued" if not o["attempts_used"] else "evaluated recorded responses")
        return {**{k: o[k] for k in ("article_id", "lineage_id", "stop_reason", "attempts_used", "max_attempts",
                                     "final_decisions", "level2_units")},
                "pending_external": pending, "queued_request_ids": qids, "note": note}

    @app.get("/v1/feedback/loop1/{request_id}", tags=["feedback loop 1"])
    def loop1_status(request_id: str) -> dict:
        s = svc.loop1_status(request_id)
        if s["status"] == "unknown":
            raise HTTPException(404, f"unknown correction request {request_id}")
        return s

    @app.get("/v1/feedback/records", tags=["feedback repository"])
    def records(kind: str | None = None, lineage_id: str | None = None,
                limit: int = Query(100, ge=1, le=1000)) -> dict:
        try:
            recs = svc.records(kind, lineage_id, limit)
        except ValueError as e:
            raise HTTPException(400, str(e)) from e
        return {"count": len(recs), "records": _strip_text(recs)}

    @app.post("/v1/feedback/loop2/analyze", tags=["feedback loop 2"])
    def loop2_analyze(req: Loop2Request) -> dict:
        return svc.loop2_analyze(req.verifications, {"rejected_g_patterns": set(req.rejected_g_patterns),
                                                     "eligible_training_examples": req.eligible_training_examples})

    @app.get("/v1/feedback/loop2/candidates", tags=["feedback loop 2"])
    def loop2_candidates() -> dict:
        c = svc.loop2_candidates()
        return {"count": len(c), "candidates": c}

    @app.post("/v1/feedback/loop2/prompt-proposal", tags=["component G"])
    def prompt_proposal(req: ProposalRequest) -> dict:
        try:
            return svc.prompt_proposal(req.pattern_id, req.current_prompt_version, req.register_candidate)
        except KeyError as e:
            raise HTTPException(404, f"unknown pattern {req.pattern_id}") from e
        except NotEligible as e:
            raise HTTPException(409, str(e)) from e

    @app.post("/v1/feedback/loop2/training-dataset", tags=["component H"])
    def training_dataset(req: DatasetRequest) -> dict:
        try:
            r = svc.training_dataset(req.records, req.validation_start, req.test_start)
        except ValueError as e:
            raise HTTPException(400, str(e)) from e
        return {**r, "training_started": False,
                "note": "dataset prepared and validated only; training needs eligible verified data, a local base "
                        "checkpoint and an explicit approved run (fine_tuning train)"}

    return app


app = create_app()


def main() -> None:  # pragma: no cover
    import uvicorn
    uvicorn.run("egx_mi.nlp.evaluation_layer.api:app", host="127.0.0.1", port=8000)


if __name__ == "__main__":  # pragma: no cover
    main()
