"""Evaluation & Feedback service: the single implementation behind the HTTP API (api.py) and the batch run
(run.evaluate_files with a feedback repository). It only composes existing components (adapters, G1-G8, B, D,
packet, Loop 1, repository, Loop 2, G, H); no evaluation or routing logic is duplicated here.

Safety: no request triggers model inference or training. Loop 1 corrections go to the external queue
(pending_external) unless a genuine response recorded by the model owner exists for the request.
"""
from __future__ import annotations

import copy
import os
import threading
from pathlib import Path

from . import retrieval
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
from .loop1 import Loop1Orchestrator
from .loop2 import analyze_patterns
from .prompt_optimization import build_proposal, register_candidate
from .release import VersionRegistry
from .routing import route_article

ENV_VARS = {"repository": "EGX_FEEDBACK_REPOSITORY", "queue": "EGX_CORRECTION_QUEUE",
            "responses": "EGX_CORRECTION_RESPONSES", "aliases": "EGX_ALIAS_REFERENCE",
            "prompt_registry": "EGX_PROMPT_REGISTRY"}
# Reference data of the batch run (same files, same loader: run.build_context) -> same decisions over HTTP.
REFERENCE_ENV = {"company_master_path": "EGX_COMPANY_MASTER", "trading_calendar_path": "EGX_TRADING_CALENDAR",
                 "official_holidays_path": "EGX_OFFICIAL_HOLIDAYS", "decision_cutoff": "EGX_DECISION_CUTOFF"}
RESOLVER_ENV = ("EGX_RESOLVER_ALIASES", "EGX_RESOLVER_COMPANIES")


class FeedbackService:
    def __init__(self, cfg: dict | None = None, *, repository_path: str | Path | None = None,
                 queue_path: str | Path | None = None, responses_path: str | Path | None = None,
                 aliases_path: str | Path | list | None = None, prompt_registry_path: str | Path | None = None,
                 context: dict | None = None, references: dict | None = None):
        self.cfg = cfg or load_config()
        self.repository = JsonlFeedbackRepository(repository_path) if repository_path else InMemoryFeedbackRepository()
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
                   prompt_registry_path=g("prompt_registry"), references=refs)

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
        with self._lock:
            return self.orchestrator(providers, laya).process_article(article, envelope, laya,
                                                                     initial_reports=initial_reports)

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
        for p in res["patterns"]:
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
    from collections import Counter
    return {"articles": len(outcomes), "stop_reasons": dict(Counter(o["stop_reason"] for o in outcomes)),
            "queued_requests": sum(o["stop_reason"] == "pending_external" for o in outcomes),
            "final_decisions": dict(Counter(d for o in outcomes for d in o["final_decisions"].values())),
            "resumed_articles": sum(bool(o.get("resumed")) for o in outcomes),
            "corrected_level2_records": len(level2), "reports_without_lineage": len(rest),
            "storage": service.storage(), "level2_records": level2, "article_releases": releases}
