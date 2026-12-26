"""HTTP API of the Evaluation & Feedback Layer (FastAPI; Swagger UI at /docs, OpenAPI at /openapi.json).

Local service only (binds 127.0.0.1). Thin layer over service.FeedbackService: no evaluation, routing or correction
logic lives here. No endpoint runs model inference or training: a REVIEW article becomes a ticket that NLP Level 1
resolves outside this service, and Component H only prepares and validates datasets.

REVIEW articles have exactly two feedback paths, shown as two groups in Swagger: "1 Immediate Correction" and
"2 Long-term Improvement". The v1.2 endpoints still work and are marked deprecated where a v1.3 endpoint replaces them.
Article text is never echoed back, with two deliberate exceptions for NLP Level 1: GET /v1/feedback/immediate/packets (the
official external packets) and GET /v1/feedback/immediate/tickets/{ticket_id} (the internal ticket).

Start (repository root):  python -m uvicorn egx_mi.nlp.evaluation_layer.api:app --app-dir src --host 127.0.0.1 --port 8000
then open http://127.0.0.1:8000/docs
Paths come from EGX_FEEDBACK_REPOSITORY, EGX_CORRECTION_TICKETS, EGX_CORRECTION_QUEUE, EGX_CORRECTION_RESPONSES, EGX_ALIAS_REFERENCE,
EGX_PROMPT_REGISTRY; guardrail reference data from EGX_TRADING_CALENDAR, EGX_OFFICIAL_HOLIDAYS, EGX_COMPANY_MASTER,
EGX_RESOLVER_ALIASES, EGX_RESOLVER_COMPANIES, EGX_DECISION_CUTOFF (give the batch run's files for equal decisions).
Without EGX_FEEDBACK_REPOSITORY the service is an in-memory DEMO: records are lost when it stops (GET /health).
"""
from __future__ import annotations

from collections import Counter
from typing import Annotated, Any, Literal

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from . import LAYER_VERSION
from . import unified_schemas as us
from .config import poc_company_reference
from .feedback_export import correction_config, feedback_packet
from .prompt_optimization import NotEligible
from .run import corrected_level2_records
from .service import FeedbackService
from .tickets import ResponseRefused, without_text

MAX_TEXT = 200_000
T_EVAL, T_IMMEDIATE, T_LONG, T_REPO, T_COMPAT = ("evaluation", "1 Immediate Correction", "2 Long-term Improvement",
                                                "feedback repository", "v1.2 compatibility")


class Article(BaseModel):
    # the saved JAIS / PoC files carry integer article ids: accepted and handled as strings
    model_config = ConfigDict(extra="allow", coerce_numbers_to_str=True)
    article_id: str = Field(min_length=1, max_length=64)
    article_text: str = Field(max_length=MAX_TEXT)
    published_at: str = Field(description="ISO-8601 with UTC offset")
    effective_trade_date: str | None = None
    collected_at: str | None = None
    source: str | None = None
    url: str | None = None
    company_ids: list[str] = Field(default_factory=list, description="historical company tags of the source "
                             "dataset; metadata only, never a list of allowed companies")


class Extraction(BaseModel):
    model_config = ConfigDict(extra="allow", protected_namespaces=())
    model_name: str = Field(min_length=1, examples=["jais3-7b-sft"])
    model_version: str | None = None
    prompt_version: str | None = None
    output: Any = Field(default=None, description="model output object or JSON string; null when generation failed")
    run_error: str | None = None
    generation_status: str | None = Field(default=None, description="success | failed | unknown")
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
    finding_types: list[str] = Field(description="error | material_uncertainty | missing_information")
    enters_level2: bool = Field(description="PASS and not held by the article-level release protection")


class EvaluateResponse(BaseModel):
    article_id: str
    article_release: dict | None = Field(description="article decision, Level 2 status (released | held | none), held "
                                                     "units and reasons")
    units: list[UnitDecision]
    decisions: dict[str, int]
    evaluation_id: str = Field(description="one evaluation of the whole article; same input = same id")
    guardrail_results: list[dict] = Field(description="Schema 01: one object per guardrail and evaluation unit")
    reports: list[dict]


class RouteResponse(BaseModel):
    article_id: str
    attempts_used: int
    routes: list[dict] = Field(description="internal action per unit (v1.2 names, see MIGRATION_v1.3.md)")
    article_decision: str | None = None
    branch: str | None = Field(default=None, description="level_2 | feedback | blocked_and_audited")
    evaluation_feedback: dict | None = Field(default=None, description="Schema 02; null for PASS and REJECT")
    feedback_paths: list[dict] = Field(default_factory=list, description="immediate_correction and "
                                       "long_term_improvement; empty for PASS and REJECT")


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
    article_release: dict | None = None
    level2_records: list[dict] = Field(default_factory=list, description="Level 2 rows of accepted corrections")
    resumed: bool = Field(default=False, description="stored state of the same input was used")
    pending_external: bool
    queued_request_ids: list[str]
    ticket_id: str | None = Field(default=None, description="the article's ticket; null unless it is in REVIEW")
    ticket_status: str | None = None
    note: str


class ResolutionEvidence(BaseModel):
    source: str = Field(min_length=1, examples=["generation log run_2022_03.jsonl, line 118"])
    detail: str = Field(min_length=1)


class HumanVerification(BaseModel):
    verified_by: str = Field(min_length=1)
    verdict: Literal["confirmed", "rejected", "uncertain"]
    note: str = ""


class NLPResponse(BaseModel):
    """Correction response of NLP Level 1 (contract: schemas/v1.4/nlp_correction_response.schema.json)."""
    model_config = ConfigDict(extra="forbid", protected_namespaces=())
    feedback_id: str
    ticket_id: str
    article_id: str
    lineage_id: str
    processing_status: Literal["RESOLVED", "PARTIALLY_RESOLVED", "UNRESOLVED", "FAILED", "HUMAN_VERIFICATION_REQUESTED"]
    inference_performed: bool = Field(description="true only when the originating model ran again: one model attempt")
    actions_performed: list[str] = Field(min_length=1, description=", ".join(us.RESPONSE_ACTIONS))
    updated_prediction: Any = Field(default=None, description="complete output object; null when unchanged")
    updated_generation_metadata: dict | None = None
    resolved_findings: list[str] = Field(default_factory=list, description="finding_id values")
    unresolved_findings: list[str] = Field(default_factory=list)
    resolution_evidence: list[ResolutionEvidence] = Field(default_factory=list)
    attempt_history: list[dict] = Field(default_factory=list)
    model_name: str | None = Field(default=None, description="required with inference; must be the originating model")
    model_version: str | None = None
    prompt_version: str | None = None
    context_max_published_at: str | None = None
    human_verification: HumanVerification | None = None
    provenance: dict | None = Field(default=None, description="kind 'mock' is refused outside isolated tests")
    timestamp: str | None = None
    schema_version: Literal["1.4"]


class LongTermFilter(BaseModel):
    model_config = ConfigDict(protected_namespaces=())
    article_id: str | None = None
    guardrail: str | None = Field(default=None, description="G1-G8")
    error_category: str | None = Field(default=None, description="E1-E6 (E6: member of a stored pattern)")
    bucket: str | None = Field(default=None, description=", ".join(us.BUCKETS.values()))
    error_code: str | None = None
    error_origin: str | None = None
    model_name: str | None = None
    model_version: str | None = None
    prompt_version: str | None = None
    resolution_status: Literal["PENDING", "PENDING_HUMAN_VERIFICATION", "RESOLVED", "CLOSED_REJECTED",
                               "SUPERSEDED"] | None = None
    verification_status: Literal["unverified", "human_verified", "human_rejected"] | None = None
    final_decision: Literal["PASS", "REVIEW", "REJECT"] | None = None
    lineage_id: str | None = None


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


class UnitFilter(BaseModel):
    model_config = ConfigDict(protected_namespaces=())
    article_id: str | None = None
    company_id: str | None = Field(default=None, description="raw or canonical company id")
    event_id: str | None = Field(default=None, description="<article_id>|e<event index>")
    error_code: str | None = None
    error_category: str | None = Field(default=None, description="E1-E5")
    guardrail: str | None = Field(default=None, description="G1-G8")
    error_origin: str | None = None
    route: str | None = Field(default=None, description="primary or secondary route")
    decision: Literal["PASS", "REVIEW", "REJECT"] | None = None
    final_decision: Literal["PASS", "REVIEW", "REJECT", "SUPERSEDED"] | None = None
    model_name: str | None = None
    model_version: str | None = None
    prompt_version: str | None = None
    correction_status: Literal["not_needed", "corrected", "pending_external", "failed", "not_attempted"] | None = None
    finding_type: Literal["error", "material_uncertainty", "missing_information"] | None = None
    level2_status: Literal["released", "held", "not_released"] | None = None
    article_decision: Literal["PASS", "REVIEW", "REJECT"] | None = None
    verification_status: str | None = None
    lineage_id: str | None = None
    date_from: str | None = Field(default=None, description="publication date, inclusive")
    date_to: str | None = Field(default=None, description="publication date, inclusive")


def _strip_text(obj: Any) -> Any:
    if isinstance(obj, dict):
        return {k: ("<redacted>" if k in ("article_text", "clean_body") else _strip_text(v)) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_strip_text(v) for v in obj]
    return obj


def create_app(service: FeedbackService | None = None) -> FastAPI:
    svc = service or FeedbackService.from_env()
    app = FastAPI(title="EGX Insight — Evaluation & Feedback Layer", version=LAYER_VERSION,
                  description="G1–G8 evaluation with one unified guardrail output. PASS goes to Level 2, REJECT is "
                              "blocked and audited, REVIEW enters the feedback workflow with exactly two paths: "
                              "Immediate Correction (tickets for NLP Level 1) and Long-term Improvement (records, "
                              "patterns, Components G and H). No endpoint runs inference or training.")

    @app.exception_handler(OSError)
    def storage_error(_request: Request, exc: OSError) -> JSONResponse:
        return JSONResponse(status_code=503, content={"detail": f"storage unavailable, nothing was recorded: "
                                                                f"{type(exc).__name__}"})

    @app.get("/health", tags=["service"])
    def health() -> dict:
        return {"status": "ok", "layer_version": LAYER_VERSION, "config_version": svc.cfg["config_version"],
                "repository": type(svc.repository).__name__, "correction_queue_configured": svc.queue_path is not None,
                "alias_reference_loaded": "company_aliases" in svc.ctx,
                "reference_data_loaded": sorted(k for k in svc.ctx if k not in ("now", "laya_supplied")),
                "storage": svc.storage()}

    @app.post("/v1/evaluation/evaluate", response_model=EvaluateResponse, tags=[T_EVAL])
    def evaluate(req: UnitRequest) -> dict:
        art, env, laya = req.parts()
        reps = svc.evaluate(art, env, laya)
        units = [{"packet_id": r["packet_id"], "record_kind": r.get("record_kind"), "company_id": r.get("company_id"),
                  "decision": r["decision"], "error_codes": [e["code"] for e in r.get("errors") or []],
                  "flags": r.get("conflict_flags") or [],
                  "finding_types": sorted({e["finding_type"] for e in r.get("errors") or []}), "enters_level2": bool(r.get("enters_level2"))} for r in reps]
        return {"article_id": art["article_id"], "article_release": reps[0].get("article_release") if reps else None,
                "units": units, "decisions": dict(Counter(u["decision"] for u in units)),
                **dict(zip(("evaluation_id", "guardrail_results"), svc.unified_results(art, env, reps))),
                "reports": _strip_text(reps)}

    @app.post("/v1/evaluation/analyze", tags=[T_EVAL])
    def analyze(req: UnitRequest) -> dict:
        art, env, laya = req.parts()
        return _strip_text(svc.analyze(art, env, laya))

    @app.post("/v1/evaluation/route", response_model=RouteResponse, tags=[T_EVAL])
    def route(req: UnitRequest) -> dict:
        art, env, laya = req.parts()
        r = svc.route(art, env, laya)
        return {"article_id": art["article_id"], "attempts_used": r["attempts_used"], "routes": r["routes"],
                **svc.feedback_preview(art, env, laya)}

    @app.post("/v1/feedback/packet", response_model=PacketResponse, tags=[T_COMPAT], deprecated=True)
    def packet(req: UnitRequest) -> dict:
        """v1.2 same-model packet. Replaced by the ticket (GET /v1/feedback/immediate/tickets/{ticket_id})."""
        art, env, laya = req.parts()
        return svc.build_packet(art, env, laya)

    @app.post("/v1/feedback/loop1", response_model=Loop1Response, tags=[T_IMMEDIATE])
    def loop1(req: UnitRequest) -> dict:
        """Evaluate an article and record the result. A REVIEW article gets its feedback, one ticket and one long-term
        record; the same input again changes nothing."""
        art, env, laya = req.parts()
        reps = svc.evaluate(art, env, laya)
        o = svc.loop1(art, env, laya, initial_reports=reps)
        state = {r["payload"]["request_id"]: r["payload"].get("provider_status")          # last state per request
                 for r in svc.repository.records("correction_attempt", o["lineage_id"])}
        waiting = o["stop_reason"] == "pending_external"
        qids = [k for k, v in state.items() if waiting and v == "pending_external"]
        pending = o["stop_reason"] == "pending_external"
        note = ("correction request queued for genuine execution by the model owner; no output was generated here"
                if pending else "no correction was queued" if not o["attempts_used"] else "evaluated recorded responses")
        return {**{k: o[k] for k in ("article_id", "lineage_id", "stop_reason", "attempts_used", "max_attempts",
                                     "final_decisions", "level2_units")},
                "article_release": o.get("article_release"),
                "level2_records": corrected_level2_records(o, "api", reps), "resumed": bool(o.get("resumed")),
                "pending_external": pending, "queued_request_ids": qids, "note": note,
                "ticket_id": o["feedback_ids"]["ticket_id"], "ticket_status": o["ticket_status"]}

    @app.get("/v1/feedback/loop1/{request_id}", tags=[T_COMPAT], deprecated=True)
    def loop1_status(request_id: str) -> dict:
        s = svc.loop1_status(request_id)
        if s["status"] == "unknown":
            raise HTTPException(404, f"unknown correction request {request_id}")
        return s

    # ------------------------------------------------------------------ path 1: Immediate Correction
    @app.get("/v1/feedback/immediate/tickets", tags=[T_IMMEDIATE])
    def tickets(status: Literal["PENDING", "PENDING_HUMAN_VERIFICATION", "RESOLVED", "CLOSED_REJECTED", "SUPERSEDED",
                                "ALL"] = "PENDING", article_id: str | None = None,
                limit: int = Query(100, ge=1, le=1000), offset: int = Query(0, ge=0)) -> dict:
        """Tickets by status, oldest first, without the article text."""
        rows = svc.tickets.tickets(None if status == "ALL" else status, article_id)
        return {"total": len(rows), "offset": offset, "tickets": [
            {k: t[k] for k in ("ticket_id", "feedback_id", "article_id", "lineage_id", "processing_status", "action_types",
                               "feedback_buckets", "error_codes", "attempt_count", "max_attempts",
                               "upstream_resolution_count", "revision", "timestamp")} for t in rows[offset:offset + limit]]}

    @app.get("/v1/feedback/immediate/packets", tags=[T_IMMEDIATE])
    def packets(article_id: str | None = None, limit: int = Query(100, ge=1, le=1000),
                offset: int = Query(0, ge=0)) -> dict:
        """Official external feedback for NLP Level 1 (schemas/external/v1.0/nlp_level1_feedback.schema.json): one packet per
        open REVIEW article, article text included, without internal ids."""
        rows = svc.tickets.tickets("PENDING", article_id)
        names = poc_company_reference(svc.cfg)
        return {"total": len(rows), "offset": offset, "packets": [
            feedback_packet(svc.tickets.get(t["ticket_id"]), names) for t in rows[offset:offset + limit]]}

    @app.get("/v1/feedback/immediate/correction-config", tags=[T_IMMEDIATE])
    def shared_correction_config() -> dict:
        """What holds for every packet: company universe, allowed prediction schema and correction constraints."""
        return correction_config(svc.cfg)

    @app.get("/v1/feedback/immediate/tickets/{ticket_id}", tags=[T_IMMEDIATE])
    def ticket(ticket_id: str, include_text: bool = True) -> dict:
        """The complete Immediate Correction Feedback (Schema 03) for NLP Level 1, full article text included."""
        if not svc.tickets.has(ticket_id):
            raise HTTPException(404, f"unknown ticket {ticket_id}")
        t = svc.tickets.get(ticket_id)["ticket"]
        return t if include_text else without_text(t)

    @app.get("/v1/feedback/immediate/tickets/{ticket_id}/history", tags=[T_IMMEDIATE])
    def ticket_history(ticket_id: str) -> dict:
        """Every response of NLP Level 1 to the ticket and what its re-evaluation gave."""
        if not svc.tickets.has(ticket_id):
            raise HTTPException(404, f"unknown ticket {ticket_id}")
        return _strip_text(svc.immediate.history(ticket_id))

    def _answer(fn, *args) -> dict:
        try:
            return fn(*args)
        except ResponseRefused as e:
            code = {"unknown_ticket": 404, "invalid_response": 422}.get(e.code, 409)
            raise HTTPException(code, {"code": e.code, "message": str(e)}) from e

    @app.post("/v1/feedback/immediate/responses", tags=[T_IMMEDIATE])
    def submit_response(resp: NLPResponse, evaluate: bool = True) -> dict:
        """Submit the correction response of NLP Level 1. The whole article is evaluated again by G1-G8, unless
        ``evaluate`` is false (then: POST .../re-evaluate). The same response sent twice is processed once."""
        body = {k: v for k, v in resp.model_dump().items() if k != "timestamp" or v is not None}
        return _answer(svc.submit_response, body, evaluate)

    @app.post("/v1/feedback/immediate/tickets/{ticket_id}/re-evaluate", tags=[T_IMMEDIATE])
    def re_evaluate(ticket_id: str) -> dict:
        """Evaluate the recorded response of a ticket that was not evaluated yet."""
        if not svc.tickets.has(ticket_id):
            raise HTTPException(404, f"unknown ticket {ticket_id}")
        return _answer(svc.re_evaluate, ticket_id)

    # ------------------------------------------------------------------ path 2: Long-term Improvement
    @app.get("/v1/feedback/long-term/records", tags=[T_LONG])
    def long_term_records(f: Annotated[LongTermFilter, Query()], limit: int = Query(100, ge=1, le=1000),
                          offset: int = Query(0, ge=0)) -> dict:
        """Long-term Improvement Feedback (Schema 04), newest revision per article evaluation; filters: AND."""
        rows = svc.long_term_records(**f.model_dump())
        return {"total": len(rows), "offset": offset, "records": _strip_text(rows[offset:offset + limit])}

    @app.get("/v1/feedback/long-term/patterns", tags=[T_LONG])
    def long_term_patterns() -> dict:
        """Recurring categories, codes, guardrails, versions, root causes and correction results over Schema 04."""
        return svc.long_term_patterns()

    @app.get("/v1/evaluation/guardrail-results/{article_id}", tags=[T_REPO])
    def guardrail_results(article_id: str, guardrail: str | None = None,
                          status: Literal["PASSED", "FAILED", "WARNING", "SKIPPED", "NOT_APPLICABLE",
                                          "ERROR"] | None = None) -> dict:
        """Stored Unified Guardrail Output (Schema 01) of every evaluation of an article."""
        rows = svc.guardrail_results(article_id, guardrail, status)
        if not rows:
            raise HTTPException(404, f"no stored evaluation of article {article_id}")
        return {"article_id": article_id, "evaluations": rows}

    @app.get("/v1/feedback/records", tags=[T_REPO])
    def records(kind: str | None = None, lineage_id: str | None = None, article_id: str | None = None,
                limit: int = Query(100, ge=1, le=1000), offset: int = Query(0, ge=0)) -> dict:
        """Raw stored records, the newest ``limit`` ones (oldest first); ``offset`` skips the newest records."""
        try:
            recs = svc.records(kind, lineage_id, len(svc.repository.records()) or 1)
        except ValueError as e:
            raise HTTPException(400, str(e)) from e
        recs = [r for r in recs if article_id is None or r["article_id"] == article_id]
        page = recs[max(len(recs) - offset - limit, 0):max(len(recs) - offset, 0)]
        return {"count": len(page), "total": len(recs), "records": _strip_text(page)}

    @app.get("/v1/feedback/records/{record_id}", tags=[T_REPO])
    def record(record_id: str) -> dict:
        rec = next((r for r in svc.repository.records() if r["record_id"] == record_id), None)
        if rec is None:
            raise HTTPException(404, f"unknown record {record_id}")
        return _strip_text(rec)

    @app.get("/v1/feedback/units", tags=[T_REPO])
    def units(f: Annotated[UnitFilter, Query()], limit: int = Query(100, ge=1, le=1000),
              offset: int = Query(0, ge=0)) -> dict:
        """Search stored evaluation units (filters are combined with AND)."""
        try:
            rows = svc.search(**f.model_dump())
        except ValueError as e:
            raise HTTPException(400, str(e)) from e
        return {"total": len(rows), "offset": offset, "units": rows[offset:offset + limit]}

    @app.get("/v1/feedback/statistics", tags=[T_REPO])
    def statistics(f: Annotated[UnitFilter, Query()]) -> dict:
        """Error frequencies, distinct articles, rates with denominators, versions, months, correction results."""
        try:
            return svc.statistics(**f.model_dump())
        except ValueError as e:
            raise HTTPException(400, str(e)) from e

    @app.get("/v1/feedback/articles/{article_id}/history", tags=[T_REPO])
    def history(article_id: str) -> dict:
        """Original prediction, every correction attempt and the final outcome of an article."""
        h = svc.history(article_id)
        if not h:
            raise HTTPException(404, f"no stored evaluation of article {article_id}")
        return {"article_id": article_id, "evaluations": _strip_text(h)}

    @app.post("/v1/feedback/loop2/analyze", tags=[T_LONG])
    def loop2_analyze(req: Loop2Request) -> dict:
        return svc.loop2_analyze(req.verifications, {"rejected_g_patterns": set(req.rejected_g_patterns),
                                                     "eligible_training_examples": req.eligible_training_examples})

    @app.get("/v1/feedback/loop2/patterns", tags=[T_LONG])
    def loop2_patterns() -> dict:
        """Patterns stored by earlier analyses (latest version of each)."""
        p = {r["payload"].get("pattern_id"): r["payload"] for r in svc.repository.records("pattern_candidate")}
        return {"count": len(p), "patterns": list(p.values())}

    @app.get("/v1/feedback/loop2/candidates", tags=[T_LONG])
    def loop2_candidates() -> dict:
        c = svc.loop2_candidates()
        return {"count": len(c), "candidates": c}

    @app.post("/v1/feedback/loop2/prompt-proposal", tags=[T_LONG])
    def prompt_proposal(req: ProposalRequest) -> dict:
        try:
            return svc.prompt_proposal(req.pattern_id, req.current_prompt_version, req.register_candidate)
        except KeyError as e:
            raise HTTPException(404, f"unknown pattern {req.pattern_id}") from e
        except NotEligible as e:
            raise HTTPException(409, str(e)) from e

    @app.post("/v1/feedback/loop2/training-dataset", tags=[T_LONG])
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
