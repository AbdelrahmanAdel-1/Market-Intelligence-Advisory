"""Evaluation & Feedback service: the single implementation behind the HTTP API (api.py) and the batch run
(run.evaluate_files with a feedback repository). It only composes existing components (adapters, G1-G8, B, D,
packet, Loop 1, repository, Loop 2, G, H); no evaluation or routing logic is duplicated here.

Safety: no request triggers model inference or training. Every REVIEW article gets one ticket for NLP Level 1
(tickets.py) and one long-term record; the v1.2 correction queue stays as an internal, compatible delivery of
same-model requests (pending_external until the model owner records a genuine response). Both share one attempt budget.
"""
from __future__ import annotations

import copy
import os
import threading
from collections import Counter
from pathlib import Path

from . import long_term, retrieval
from . import unified_feedback as uf
from .config import load_config
from .correction import (
    ExternalQueueCorrectionProvider,
    ProviderRegistry,
    UnsupportedCorrectionProvider,
)
from .error_analysis import analyze_article
from .feedback import build_feedback_packet, lineage_id, validate_feedback_packet
from .feedback_repository import (
    InMemoryFeedbackRepository,
    JsonlFeedbackRepository,
    read_jsonl,
)
from .fine_tuning import prepare_dataset
from .loop1 import Loop1Orchestrator, input_fingerprint
from .loop2 import analyze_patterns
from .prompt_optimization import build_proposal, register_candidate
from .release import VersionRegistry
from .routing import route_article
from .tickets import ImmediateCorrection, TicketStore

ENV_VARS = {"repository": "EGX_FEEDBACK_REPOSITORY", "queue": "EGX_CORRECTION_QUEUE",
            "responses": "EGX_CORRECTION_RESPONSES", "aliases": "EGX_ALIAS_REFERENCE",
            "prompt_registry": "EGX_PROMPT_REGISTRY", "tickets": "EGX_CORRECTION_TICKETS"}
# Reference data of the batch run (same files, same loader: run.build_context) -> same decisions over HTTP.
REFERENCE_ENV = {"company_master_path": "EGX_COMPANY_MASTER", "trading_calendar_path": "EGX_TRADING_CALENDAR",
                 "official_holidays_path": "EGX_OFFICIAL_HOLIDAYS", "decision_cutoff": "EGX_DECISION_CUTOFF"}
RESOLVER_ENV = ("EGX_RESOLVER_ALIASES", "EGX_RESOLVER_COMPANIES")


class FeedbackService:
    def __init__(self, cfg: dict | None = None, *, repository_path: str | Path | None = None,
                 queue_path: str | Path | None = None, responses_path: str | Path | None = None,
                 aliases_path: str | Path | list | None = None, prompt_registry_path: str | Path | None = None,
                 context: dict | None = None, references: dict | None = None,
                 tickets_path: str | Path | None = None, repository: InMemoryFeedbackRepository | None = None):
        self.cfg = cfg or load_config()
        self.repository = repository if repository is not None else JsonlFeedbackRepository(repository_path) \
            if repository_path else InMemoryFeedbackRepository()
        # tickets carry article text: their own file, by default next to the repository (never inside it)
        if tickets_path is None and repository_path:
            tickets_path = Path(repository_path).with_suffix(".tickets.jsonl")
        self.tickets = TicketStore(tickets_path)
        self.immediate = ImmediateCorrection(self.cfg, self.repository, self.tickets,
                                             lambda laya: self.orchestrator(ProviderRegistry(), laya))
        self.queue_path = Path(queue_path) if queue_path else None
        self.responses_path = Path(responses_path) if responses_path else None
        self.ctx = dict(context or {})
        if aliases_path or references:
            from .run import build_context           # the batch run's own loader (no duplicate implementation)
            paths = aliases_path if isinstance(aliases_path, list) or not aliases_path else [aliases_path]
            self.ctx = {**build_context(self.cfg, aliases_path=paths, **(references or {})), **self.ctx}
        self._lock = threading.RLock()               # one Loop 1 lineage update at a time (API worker threads)
        self.prompts = VersionRegistry("prompt", prompt_registry_path)
        self.last_loop2: dict | None = None
        self._loop2_args: tuple = (None, None)
        self._loop2_seen = -1

    @classmethod
    def from_env(cls) -> FeedbackService:
        g = lambda k: os.environ.get(ENV_VARS[k]) or None
        refs = {k: os.environ[v] for k, v in REFERENCE_ENV.items() if os.environ.get(v)}
        if os.environ.get(RESOLVER_ENV[0]):
            from .company_identifiers import CompanyResolver
            refs["resolver"] = CompanyResolver.from_csv(os.environ[RESOLVER_ENV[0]], os.environ.get(RESOLVER_ENV[1]))
        aliases = g("aliases")
        return cls(repository_path=g("repository"), queue_path=g("queue"), responses_path=g("responses"),
                   aliases_path=aliases.split(os.pathsep) if aliases else None,
                   prompt_registry_path=g("prompt_registry"), references=refs, tickets_path=g("tickets"))

    # ------------------------------------------------------------------ providers
    def providers(self) -> ProviderRegistry:
        reg = ProviderRegistry()
        for model, cap in ((self.cfg.get("feedback_layer") or {}).get("correction_capabilities") or {}).items():
            if cap.get("supports_correction") and self.queue_path is not None:
                reg.register(model, ExternalQueueCorrectionProvider(model, self.queue_path, self.responses_path))
            elif not cap.get("supports_correction"):
                reg.register(model, UnsupportedCorrectionProvider(model, cap.get("reason") or "no correction capability"))
        return reg

    def orchestrator(self, providers: ProviderRegistry | None = None, laya: dict | None = None) -> Loop1Orchestrator:
        cut = self.ctx.get("decision_cutoff")
        return Loop1Orchestrator(self.cfg, {"laya_supplied": bool(laya), **self.ctx}, self.repository,
                                 self.providers() if providers is None else providers,
                                 decision_cutoff=cut.isoformat() if hasattr(cut, "isoformat") else cut)

    # ------------------------------------------------------------------ evaluation, B, D
    def evaluate(self, article: dict, envelope: dict | None, laya: dict | None = None) -> list[dict]:
        env = envelope or {}
        return self.orchestrator(ProviderRegistry(), laya).evaluate(article, copy.deepcopy(env.get("output")), env, laya,
                                                              int(env.get("attempt_count") or 0))

    def analyze(self, article: dict, envelope: dict | None, laya: dict | None = None,
                reports: list[dict] | None = None) -> dict:
        env = envelope or {}
        reps = reports or self.evaluate(article, env, laya)
        out = env.get("output") if isinstance(env.get("output"), dict) else None
        return analyze_article(reps, output=out, envelope=env, cfg=self.cfg)

    def attempts_used(self, article_id: str, model_name: str | None) -> int:
        return self.repository.attempts_used(lineage_id(str(article_id), model_name))

    def route(self, article: dict, envelope: dict | None, laya: dict | None = None) -> dict:
        env = envelope or {}
        aa = self.analyze(article, env, laya)
        used = self.attempts_used(article.get("article_id"), env.get("model_name"))
        return {"analysis": aa, "routes": route_article(aa, cfg=self.cfg, attempts_used=used,
                                                        evidence_available=bool(article.get("article_text"))),
                "attempts_used": used}

    def build_packet(self, article: dict, envelope: dict | None, laya: dict | None = None) -> dict:
        env = envelope or {}
        reps = self.evaluate(article, env, laya)
        aa = analyze_article(reps, output=env.get("output") if isinstance(env.get("output"), dict) else None,
                             envelope=env, cfg=self.cfg)
        used = self.attempts_used(article.get("article_id"), env.get("model_name"))
        routes = route_article(aa, cfg=self.cfg, attempts_used=used, evidence_available=bool(article.get("article_text")))
        if not any(r["primary_route"] == "loop1_correction" for r in routes):
            return {"eligible": False, "routes": routes, "packet": None, "validation_errors": []}
        out = env.get("output") if isinstance(env.get("output"), dict) else None
        pk = build_feedback_packet(article=article, output=out, envelope=env, analyses=aa["units"], routes=routes,
                                   cfg=self.cfg, attempt_number=used + 1, history=[])
        return {"eligible": True, "routes": routes, "packet": pk, "validation_errors": validate_feedback_packet(pk)}

    # ------------------------------------------------------------------ Loop 1
    def loop1(self, article: dict, envelope: dict | None, laya: dict | None = None,
              initial_reports: list[dict] | None = None, providers: ProviderRegistry | None = None) -> dict:
        """Feedback step of one evaluated article: Schema 01 is recorded; a REVIEW article gets its Evaluation Feedback,
        ticket and long-term record BEFORE any correction; then recorded same-model responses are replayed."""
        with self._lock:
            env, orch = envelope or {}, self.orchestrator(providers, laya)
            reps = [r if isinstance(r, dict) else r.to_dict() for r in initial_reports or []] or \
                orch.evaluate(article, copy.deepcopy(env.get("output")), env, laya, 0)
            opened = self.immediate.open(article, env, laya, reps)
            # once NLP Level 1 answered the ticket, the ticket owns the state of this input
            last = next((r["payload"] for r in reversed(self.repository.records("lineage_outcome", opened["lineage_id"]))
                         if r["payload"].get("input_fingerprint") == opened["fingerprint"]), None)
            if last and last.get("ticket_id"):
                out = {**last, "resumed": True, "corrected_units": self.immediate.delivered_units(last, reps)}
            else:
                out = orch.process_article(article, envelope, laya, initial_reports=reps)
                self.immediate.sync_loop1(opened, out)
            ticket = self.tickets.get(opened["ticket_id"])["ticket"] if opened["ticket_id"] else None
            return {**out, "feedback_ids": {k: opened[k] for k in ("evaluation_id", "ticket_id")},
                    "ticket_status": ticket and ticket["processing_status"]}

    # ------------------------------------------------------------------ v1.3 unified schemas and the two paths
    def unified_results(self, article: dict, envelope: dict | None, reports: list[dict]) -> tuple[str, list[dict]]:
        """Schema 01 of an evaluated article (nothing is stored)."""
        eid = uf.article_evaluation_id(str(article.get("article_id")), input_fingerprint(
            article, envelope or {}, reports, self.cfg))
        return eid, [o for r in reports for o in uf.guardrail_outputs(r, self.cfg, eid)]

    def feedback_preview(self, article: dict, envelope: dict | None, laya: dict | None = None) -> dict:
        """Schema 02 and the two paths of one article, without storing anything ({} feedback for PASS and REJECT)."""
        env = envelope or {}
        reps = self.evaluate(article, env, laya)
        eid, guards = self.unified_results(article, env, reps)
        rel = reps[0].get("article_release") or {} if reps else {}
        fb = uf.build_evaluation_feedback(
            article_id=str(article.get("article_id")), lineage=lineage_id(str(article.get("article_id")),
                                                                         env.get("model_name")),
            evaluation_id=eid, output=env.get("output"), model_name=env.get("model_name"), reports=reps,
            analysis=self.analyze(article, env, laya, reps), release=rel, guardrails=guards)
        branch = {"PASS": "level_2", "REJECT": "blocked_and_audited", "REVIEW": "feedback"}
        return {"article_decision": rel.get("article_decision"), "branch": branch.get(rel.get("article_decision")),
                "evaluation_feedback": fb, "feedback_paths": uf.feedback_paths(fb)}

    def submit_response(self, response: dict, evaluate: bool = True) -> dict:
        with self._lock:
            return self.immediate.submit(response, evaluate)

    def re_evaluate(self, ticket_id: str) -> dict:
        with self._lock:
            return self.immediate.re_evaluate(ticket_id)

    def long_term_records(self, **filters) -> list[dict]:
        return long_term.search(self.repository.records(), **filters)

    def long_term_patterns(self) -> dict:
        return long_term.pattern_summary(self.repository.records())

    def guardrail_results(self, article_id: str, guardrail: str | None = None, status: str | None = None) -> list[dict]:
        return [{"recorded_at": r["ts"], "evaluation_id": r["payload"]["evaluation_id"], "results": [
            o for o in r["payload"]["results"] if (guardrail is None or o["guardrail_id"] == guardrail)
            and (status is None or o["status"] == status)]}
            for r in self.repository.records("guardrail_result") if r["article_id"] == str(article_id)]

    def loop1_status(self, request_id: str) -> dict:
        queued = None
        for q in read_jsonl(self.queue_path)[0]:
            if q.get("request_id") == request_id:
                queued = {k: q.get(k) for k in ("request_id", "lineage_id", "article_id", "attempt_number")}
        response = None
        for r in read_jsonl(self.responses_path)[0]:
            if r.get("request_id") == request_id:
                response = {k: r.get(k) for k in ("status", "model_name", "model_version")}
        attempts = [r for r in self.repository.records("correction_attempt")
                    if (r["payload"] or {}).get("request_id") == request_id]
        last = attempts[-1]["payload"] if attempts else None
        if queued is None and last is None:
            return {"request_id": request_id, "status": "unknown"}
        status = ("evaluated" if last and last.get("provider_status") == "ok" else
                  last["provider_status"] if last and last.get("attempt_consumed") else      # provider_failure | timeout
                  "response_recorded_not_yet_replayed" if response else "pending_external")
        return {"request_id": request_id, "status": status, "queued": queued, "response": response,
                "outcome": (last or {}).get("outcome"), "accepted": (last or {}).get("accepted")}

    def records(self, kind: str | None = None, lineage: str | None = None, limit: int = 100) -> list[dict]:
        from .feedback_repository import KINDS
        if kind is not None and kind not in KINDS:
            raise ValueError(f"unknown record kind {kind!r}; one of {list(KINDS)}")
        return self.repository.records(kind, lineage)[-limit:]

    def search(self, **filters) -> list[dict]:
        return retrieval.search_units(retrieval.unit_rows(self.repository.records()), **filters)

    def statistics(self, **filters) -> dict:
        return retrieval.statistics(self.search(**filters))

    def history(self, article_id: str) -> list[dict]:
        return retrieval.article_history(self.repository.records(), article_id)

    def storage(self) -> dict:
        """Where the data lives and whether every stored line is readable (no paths of credentials, no secrets)."""
        n = len(self.repository.records())
        return {"mode": "persistent_jsonl" if self.repository.persistent else "in_memory_demo",
                "repository_path": str(getattr(self.repository, "path", "")) or None, "records": n,
                "malformed_repository_lines": self.repository.load_errors,
                "correction_queue_path": str(self.queue_path) if self.queue_path else None,
                "correction_responses_path": str(self.responses_path) if self.responses_path else None,
                "ticket_store_path": str(self.tickets.path) if self.tickets.path else None,
                "tickets": dict(Counter(t["processing_status"] for t in self.tickets.tickets())),
                "malformed_ticket_lines": self.tickets.load_errors,
                "malformed_queue_lines": read_jsonl(self.queue_path)[1],
                "malformed_response_lines": read_jsonl(self.responses_path)[1]}

    # ------------------------------------------------------------------ Loop 2, G, H
    def loop2_analyze(self, verifications: list[dict] | None = None, context: dict | None = None) -> dict:
        """Analyse the stored records (nothing is re-evaluated) and store new or changed patterns."""
        stored = {r["payload"]["pattern_id"]: r["payload"] for r in self.repository.records("pattern_candidate")
                  if r["payload"].get("pattern_id")}
        # human pattern verifications given earlier are read back from the store (they survive a restart)
        verifications = [p["verification"] for p in stored.values() if p.get("verification")] + list(verifications or [])
        self._loop2_args = (verifications, context)
        recs = self.repository.records()
        res = analyze_patterns(recs, self.cfg, verifications=verifications, context=context)
        for p in res["patterns"]:                 # standard input of Components G and H: the Schema 04 records behind it
            p["long_term_input"] = long_term.improvement_input(p, recs)
            old = stored.get(p["pattern_id"]) or {}
            if any(old.get(k) != p.get(k) for k in ("supporting_article_ids", "applicable_denominator", "status",
                                                    "improvement")):
                self.repository.append("pattern_candidate", p)
        self.last_loop2, self._loop2_seen = res, len(self.repository.records())
        return res

    def _loop2_current(self) -> dict:
        """The last analysis, recomputed when records were added since."""
        if self.last_loop2 is None or self._loop2_seen != len(self.repository.records()):
            return self.loop2_analyze(*self._loop2_args)
        return self.last_loop2

    def loop2_candidates(self) -> list[dict]:
        res = self._loop2_current()
        return [p for p in res["patterns"] if p["improvement"]["target"].startswith("component_")]

    def prompt_proposal(self, pattern_id: str, current_prompt_version: str, register: bool = False) -> dict:
        res = self._loop2_current()
        pat = next((p for p in res["patterns"] if p["pattern_id"] == pattern_id), None)
        if pat is None:
            raise KeyError(pattern_id)
        prop = build_proposal(pat, current_prompt_version=current_prompt_version, registry=self.prompts)
        if register:
            if self.prompts.stable is None:
                self.prompts.register(current_prompt_version, status="stable", metadata={"source": "baseline"})
            register_candidate(self.prompts, prop)
        return prop

    def training_dataset(self, records: list[dict], validation_start: str, test_start: str) -> dict:
        ds = prepare_dataset(records, self.cfg, validation_start=validation_start, test_start=test_start)
        return {"manifest": ds["manifest"], "rejected": ds["rejected"]}


def run_loop1_batch(service: FeedbackService, articles: list[dict], extractions: dict, laya: dict,
                    reports: list[dict], run_id: str = "") -> dict:
    """Feedback Layer step of a batch run: every evaluated article goes through B, D and Loop 1, reusing the reports
    already computed. ``level2_records`` are the Level 2 rows of accepted corrections. Reports that belong to no
    lineage (a repeated occurrence of an article, a record without article_id) are stored without one: no evaluation
    record is lost, and they never shape the lineage of the first occurrence."""
    from .run import corrected_level2_records
    by_art: dict[str, list] = {}
    rest = []
    for r in reports:
        dup = any(e.get("code") == "duplicate_article" for e in r.get("errors") or [])
        rest.append(r) if dup else by_art.setdefault(str(r["article_id"]), []).append(r)
    providers = service.providers()
    outcomes, level2, releases = [], [], {}
    for art in articles:
        reps = by_art.pop(str(art.get("article_id")), None)        # first occurrence only
        if reps:
            aid = str(art["article_id"])
            o = service.loop1(art, extractions.get(aid), laya.get(aid), initial_reports=reps, providers=providers)
            outcomes.append(o)
            level2 += corrected_level2_records(o, run_id, reps)
            releases[aid] = o.get("article_release")
    rest += [r for v in by_art.values() for r in v]
    key = lambda r: (r["packet_id"], r.get("packet_occurrence"), r["decision"], r.get("config_hash"))
    known = {key(r) for rec in service.repository.records("evaluation") if rec["lineage_id"] is None
             for r in rec["payload"].get("reports") or []}
    for r in rest:
        if key(r) not in known:
            service.repository.append("evaluation", {"attempt": 0, "without_lineage": True, "reports": [r]},
                                      article_id=r["article_id"])
            service.immediate.record_without_lineage(r)
    return {"articles": len(outcomes), "stop_reasons": dict(Counter(o["stop_reason"] for o in outcomes)),
            "queued_requests": sum(o["stop_reason"] == "pending_external" for o in outcomes),
            "final_decisions": dict(Counter(d for o in outcomes for d in o["final_decisions"].values())),
            "resumed_articles": sum(bool(o.get("resumed")) for o in outcomes),
            "corrected_level2_records": len(level2), "reports_without_lineage": len(rest),
            "tickets": service.storage()["tickets"], "storage": service.storage(), "level2_records": level2, "article_releases": releases}
