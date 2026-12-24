"""Evaluation & Feedback service: the single implementation behind the HTTP API (api.py) and the batch run
(run.evaluate_files with a feedback repository). It only composes existing components (adapters, G1-G8, B, D,
packet, Loop 1, repository, Loop 2, G, H); no evaluation or routing logic is duplicated here.

Safety: no request triggers model inference or training. Loop 1 corrections go to the external queue
(pending_external) unless a genuine response recorded by the model owner exists for the request.
"""
from __future__ import annotations

import copy
import json
import os
from pathlib import Path

from .config import load_config
from .correction import (
    ExternalQueueCorrectionProvider,
    ProviderRegistry,
    UnsupportedCorrectionProvider,
)
from .error_analysis import analyze_article
from .feedback import build_feedback_packet, lineage_id, validate_feedback_packet
from .feedback_repository import InMemoryFeedbackRepository, JsonlFeedbackRepository
from .fine_tuning import prepare_dataset
from .loop1 import Loop1Orchestrator
from .loop2 import analyze_patterns
from .prompt_optimization import build_proposal, register_candidate
from .release import VersionRegistry
from .routing import route_article

ENV_VARS = {"repository": "EGX_FEEDBACK_REPOSITORY", "queue": "EGX_CORRECTION_QUEUE",
            "responses": "EGX_CORRECTION_RESPONSES", "aliases": "EGX_ALIAS_REFERENCE",
            "prompt_registry": "EGX_PROMPT_REGISTRY"}


class FeedbackService:
    def __init__(self, cfg: dict | None = None, *, repository_path: str | Path | None = None,
                 queue_path: str | Path | None = None, responses_path: str | Path | None = None,
                 aliases_path: str | Path | list | None = None, prompt_registry_path: str | Path | None = None,
                 context: dict | None = None):
        self.cfg = cfg or load_config()
        self.repository = JsonlFeedbackRepository(repository_path) if repository_path else InMemoryFeedbackRepository()
        self.queue_path = Path(queue_path) if queue_path else None
        self.responses_path = Path(responses_path) if responses_path else None
        self.ctx = dict(context or {})
        if aliases_path and "company_aliases" not in self.ctx:
            from .run import (
                load_aliases,  # the run's own alias loader (no duplicate implementation)
            )
            self.ctx["company_aliases"] = load_aliases(aliases_path if isinstance(aliases_path, list) else [aliases_path],
                                                       self.cfg)
        self.prompts = VersionRegistry("prompt", prompt_registry_path)
        self.last_loop2: dict | None = None

    @classmethod
    def from_env(cls) -> FeedbackService:
        g = lambda k: os.environ.get(ENV_VARS[k]) or None
        return cls(repository_path=g("repository"), queue_path=g("queue"), responses_path=g("responses"),
                   aliases_path=g("aliases"), prompt_registry_path=g("prompt_registry"))

    # ------------------------------------------------------------------ providers
    def providers(self) -> ProviderRegistry:
        reg = ProviderRegistry()
        for model, cap in ((self.cfg.get("feedback_layer") or {}).get("correction_capabilities") or {}).items():
            if cap.get("supports_correction") and self.queue_path is not None:
                reg.register(model, ExternalQueueCorrectionProvider(model, self.queue_path, self.responses_path))
            elif not cap.get("supports_correction"):
                reg.register(model, UnsupportedCorrectionProvider(model, cap.get("reason") or "no correction capability"))
        return reg

    def orchestrator(self, providers: ProviderRegistry | None = None) -> Loop1Orchestrator:
        return Loop1Orchestrator(self.cfg, self.ctx, self.repository, providers or self.providers())

    # ------------------------------------------------------------------ evaluation, B, D
    def evaluate(self, article: dict, envelope: dict | None, laya: dict | None = None) -> list[dict]:
        env = envelope or {}
        return self.orchestrator(ProviderRegistry()).evaluate(article, copy.deepcopy(env.get("output")), env, laya,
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
              initial_reports: list[dict] | None = None) -> dict:
        return self.orchestrator().process_article(article, envelope, laya, initial_reports=initial_reports)

    def loop1_status(self, request_id: str) -> dict:
        queued = None
        if self.queue_path and self.queue_path.exists():
            for line in self.queue_path.read_text(encoding="utf-8").splitlines():
                if line.strip() and json.loads(line).get("request_id") == request_id:
                    q = json.loads(line)
                    queued = {k: q.get(k) for k in ("request_id", "lineage_id", "article_id", "attempt_number")}
        response = None
        if self.responses_path and self.responses_path.exists():
            for line in self.responses_path.read_text(encoding="utf-8").splitlines():
                if line.strip() and json.loads(line).get("request_id") == request_id:
                    response = {k: json.loads(line).get(k) for k in ("status", "model_name", "model_version")}
        attempts = [r for r in self.repository.records("correction_attempt")
                    if (r["payload"] or {}).get("request_id") == request_id]
        last = attempts[-1]["payload"] if attempts else None
        if queued is None and last is None:
            return {"request_id": request_id, "status": "unknown"}
        status = ("evaluated" if last and last.get("provider_status") == "ok" else
                  "response_recorded_not_yet_replayed" if response else "pending_external")
        return {"request_id": request_id, "status": status, "queued": queued, "response": response,
                "outcome": (last or {}).get("outcome"), "accepted": (last or {}).get("accepted")}

    def records(self, kind: str | None = None, lineage: str | None = None, limit: int = 100) -> list[dict]:
        from .feedback_repository import KINDS
        if kind is not None and kind not in KINDS:
            raise ValueError(f"unknown record kind {kind!r}; one of {list(KINDS)}")
        return self.repository.records(kind, lineage)[-limit:]

    # ------------------------------------------------------------------ Loop 2, G, H
    def loop2_analyze(self, verifications: list[dict] | None = None, context: dict | None = None) -> dict:
        self.last_loop2 = analyze_patterns(self.repository.records(), self.cfg, verifications=verifications,
                                           context=context)
        return self.last_loop2

    def loop2_candidates(self) -> list[dict]:
        res = self.last_loop2 or self.loop2_analyze()
        return [p for p in res["patterns"] if p["improvement"]["target"].startswith("component_")]

    def prompt_proposal(self, pattern_id: str, current_prompt_version: str, register: bool = False) -> dict:
        res = self.last_loop2 or self.loop2_analyze()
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
                    reports: list[dict]) -> dict:
    """Feedback Layer step of a batch run: every article with an extraction goes through B, D and Loop 1, reusing
    the reports already computed. Never changes the Level 2 file of the run (corrections are pending externally)."""
    by_art: dict[str, list] = {}
    for r in reports:
        by_art.setdefault(str(r["article_id"]), []).append(r)
    outcomes = []
    for art in articles:
        aid = str(art.get("article_id"))
        if aid in by_art and aid in extractions:
            outcomes.append(service.loop1(art, extractions[aid], laya.get(aid), initial_reports=by_art[aid]))
    from collections import Counter
    return {"articles": len(outcomes), "stop_reasons": dict(Counter(o["stop_reason"] for o in outcomes)),
            "queued_requests": sum(o["stop_reason"] == "pending_external" for o in outcomes),
            "final_decisions": dict(Counter(d for o in outcomes for d in o["final_decisions"].values()))}
