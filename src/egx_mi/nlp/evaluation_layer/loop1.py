"""
Feedback Loop 1 - immediate evidence-guided correction (architecture Figure 3, B + D).

    prediction -> G1-G8 -> PASS: Level 2
                        -> REVIEW: Error Analysis (B) -> routing (D) -> loop1_correction?
                               -> Structured Feedback Packet -> SAME model (CorrectionProvider)
                               -> corrected output: contract check -> G1-G8 again (never bypassed)
                               -> compare with the previous evaluation -> stop or try again (max 2 attempts)
                        -> REJECT: Feedback Repository

An attempt is COMPLETED when a corrected output came back and the whole article was evaluated again. No answer, a
timeout, a provider failure and a repeated answer are not attempts: the article stays pending. The counter belongs to
the lineage (article output of one model), is shared with the ticket path and is never reset.

Stopping conditions: the article PASSES (at any attempt: no further correction, no voting); two completed attempts
(decision.max_correction_attempts) and something is still open: the ARTICLE is REJECT with every unresolved finding
recorded; a fatal integrity violation (other model, other article, information after the article): REJECT at once; no
Loop-1 route left (another component corrects first) or no answer yet: the article stays REVIEW, pending. The original
prediction is never modified; every version, evaluation, packet and comparison is recorded in the repository.
Loop 1 works at inference time only and never changes model weights.
"""
from __future__ import annotations

import copy
import hashlib
import json
import time
from datetime import datetime
from typing import Any

from egx_mi.nlp.evaluation_layer import taxonomy as tx
from egx_mi.nlp.evaluation_layer.adapters import build_packets, parse_llm_output
from egx_mi.nlp.evaluation_layer.article_release import article_release
from egx_mi.nlp.evaluation_layer.audit import AuditLogger
from egx_mi.nlp.evaluation_layer.config import active_profile
from egx_mi.nlp.evaluation_layer.correction import (
    FAILED,
    OK,
    PENDING,
    TIMEOUT,
    UNSUPPORTED,
    CorrectionRequest,
    CorrectionResponse,
    ProviderRegistry,
    request_id,
    same_model,
)
from egx_mi.nlp.evaluation_layer.decision import UNRESOLVED_PREDICTION
from egx_mi.nlp.evaluation_layer.error_analysis import (
    analyze_article,
    analyze_report,
    unit_key,
)
from egx_mi.nlp.evaluation_layer.feedback import (
    build_feedback_packet,
    lineage_id,
    prediction_id,
    sha256_text,
    validate_feedback_packet,
)
from egx_mi.nlp.evaluation_layer.feedback_repository import (
    UNIFIED_KINDS,
    FeedbackRepository,
    FeedbackStorageError,
)
from egx_mi.nlp.evaluation_layer.guardrails import parse_timestamp
from egx_mi.nlp.evaluation_layer.pipeline import evaluate_packets
from egx_mi.nlp.evaluation_layer.routing import route_article

LOOP1_VERSION = "loop1-v1.3.0"
VERSION_KEYS = ("model_name", "model_version", "prompt_version", "codebook_version", "architecture_id",
                "architecture_version")
# attempt outcome classes
RESOLVED, PARTIAL, NO_PROGRESS, REGRESSION, INVALID, INTEGRITY = (
    "resolved", "partial", "no_progress", "regression", "invalid_response", "integrity_violation")
UNRESOLVED_STOPS = ("budget_exhausted", "integrity_violation")
RETRY_STOPS = ("provider_failure", "timeout")        # no attempt was completed: a later run asks again


def input_fingerprint(article: dict, env: dict, reports: list[dict], cfg: dict) -> str:
    """Identity of one evaluated input: same article, same prediction, same metadata, same configuration and same
    initial decisions. Stored with every record of the lineage so that a later run resumes instead of repeating."""
    return hashlib.sha256(json.dumps([
        sha256_text(article.get("article_text")), article.get("published_at"), article.get("effective_trade_date"),
        list(article.get("company_ids") or article.get("candidate_company_ids") or []),
        env.get("output"), env.get("run_error"), env.get("pipeline_completeness"), env.get("generation_status"),
        [env.get(k) for k in VERSION_KEYS], cfg.get("_config_hash"),
        sorted([unit_key(r["packet_id"]), r["decision"], sorted(e["code"] for e in r.get("errors") or [])]
               for r in reports)], sort_keys=True, ensure_ascii=False, default=str).encode("utf-8")).hexdigest()[:16]


def _paths(a: Any, b: Any) -> list[str]:
    """Changed paths between two parsed outputs (events by index, companies by company_id)."""
    a = a if isinstance(a, dict) else {}
    b = b if isinstance(b, dict) else {}
    out = [k for k in sorted(set(a) | set(b)) if k != "events" and a.get(k) != b.get(k)]
    ea = a.get("events") if isinstance(a.get("events"), list) else []
    eb = b.get("events") if isinstance(b.get("events"), list) else []
    for i in range(max(len(ea), len(eb))):
        x = ea[i] if i < len(ea) else None
        y = eb[i] if i < len(eb) else None
        if not (isinstance(x, dict) and isinstance(y, dict)):
            if x != y:
                out.append(f"events[{i}]")
            continue
        for k in sorted(set(x) | set(y)):
            if k == "affected_companies":
                ca = {str(c.get("company_id")): c for c in x.get(k) or [] if isinstance(c, dict)}
                cb = {str(c.get("company_id")): c for c in y.get(k) or [] if isinstance(c, dict)}
                for cid in sorted(set(ca) | set(cb)):
                    if cid not in ca or cid not in cb:
                        out.append(f"events[{i}].affected_companies[{cid}]")
                    else:
                        out += [f"events[{i}].affected_companies[{cid}].{f}" for f in sorted(set(ca[cid]) |
                                set(cb[cid])) if ca[cid].get(f) != cb[cid].get(f)]
                if (not isinstance(x.get(k), list) or not isinstance(y.get(k), list)) and x.get(k) != y.get(k):
                    out.append(f"events[{i}].{k}")
            elif x.get(k) != y.get(k):
                out.append(f"events[{i}].{k}")
    return out


def _in_scope(path: str, scope: dict) -> bool:
    if path == "confidence" or scope.get("events") == "all":
        return True
    return any(path == f"events[{i}]" or path.startswith(f"events[{i}].") for i in scope.get("events") or [])


def _blocking(reports: list[dict], cfg: dict) -> dict[str, set]:
    out = {}
    for r in reports:
        a = analyze_report(r, cfg=cfg)
        # one blocking error = code + affected field (two invalid_category errors on two fields are two errors)
        out[a["unit_key"]] = {f"{e['error_code']}@{e['affected_field']}" for e in a["errors"]
                              if e["blocking"] or e["terminal"]}
    return out


def compare_evaluations(prev: list[dict], new: list[dict], prev_out: Any, new_out: Any, cfg: dict, *,
                        targets: set, scope: dict, contract_valid: bool, integrity: list[str]) -> dict[str, Any]:
    pb, nb = _blocking(prev, cfg), _blocking(new, cfg)
    pdec = {unit_key(r["packet_id"]): r["decision"] for r in prev}
    ndec = {unit_key(r["packet_id"]): r["decision"] for r in new}
    resolved = sorted(f"{u}:{c}" for u, cs in pb.items() for c in cs if c not in nb.get(u, set()))
    remaining = sorted(f"{u}:{c}" for u, cs in nb.items() for c in cs if c in pb.get(u, set()))
    introduced = sorted(f"{u}:{c}" for u, cs in nb.items() for c in cs if c not in pb.get(u, set()))
    lost_pass = sorted(u for u, d in pdec.items() if d == "PASS" and ndec.get(u, "PASS") != "PASS"
                       and u in ndec)
    vanished = sorted(u for u in pdec if u not in ndec and u not in targets)
    changed = _paths(prev_out, new_out)
    unrelated = [p for p in changed if not _in_scope(p, scope)]
    conf_prev = prev_out.get("confidence") if isinstance(prev_out, dict) else None
    conf_new = new_out.get("confidence") if isinstance(new_out, dict) else None
    new_terminal = sorted(f"{u}:{c}" for u in nb for c in nb[u] - pb.get(u, set())
                          if tx.lookup(c.split("@")[0])["blocking"] == "terminal")
    all_pass = bool(ndec) and all(d == "PASS" for d in ndec.values())
    # An INVALID confidence value (contract error on the confidence field, e.g. 1.7) corrected to a valid one is a
    # genuine fix; raising a valid but low confidence (low_confidence) alone is never progress.
    confidence_contract_fixed = any(c.endswith("@confidence") and c.split(":", 1)[1].split("@")[0] != "low_confidence"
                                    for c in resolved)
    if integrity or new_terminal:
        outcome = INTEGRITY
    elif not contract_valid:
        outcome = INVALID
    elif introduced or lost_pass or unrelated or vanished:
        outcome = REGRESSION
    elif changed and set(changed) <= {"confidence"} and not confidence_contract_fixed:
        outcome = NO_PROGRESS            # a higher (or lower) confidence alone never resolves an error
    elif all_pass and resolved:
        outcome = RESOLVED
    elif resolved:
        outcome = PARTIAL
    else:
        outcome = NO_PROGRESS
    return {"outcome": outcome, "blocking_resolved": resolved, "blocking_remaining": remaining,
            "blocking_introduced": introduced, "terminal_introduced": new_terminal, "integrity_violations": integrity,
            "previously_passing_units_lost": lost_pass, "untargeted_units_removed": vanished,
            "changed_fields": changed, "unrelated_fields_modified": unrelated,
            "dependent_fields_modified": [p for p in changed if p not in unrelated and p != "confidence"],
            "confidence_before": conf_prev, "confidence_after": conf_new,
            "confidence_only_change": bool(changed) and set(changed) <= {"confidence"},
            "decision_transitions": {u: f"{pdec.get(u, '-')}->{ndec.get(u, '-')}"
                                     for u in sorted(set(pdec) | set(ndec))}}


class Loop1Orchestrator:
    def __init__(self, cfg: dict, context: dict, repository: FeedbackRepository, providers: ProviderRegistry,
                 *, decision_cutoff: str | None = None, audit: AuditLogger | None = None,
                 synthetic: bool = False, now: datetime | None = None):
        self.cfg, self.ctx, self.repo, self.providers = cfg, dict(context), repository, providers
        self.decision_cutoff, self.audit, self.synthetic, self.now = decision_cutoff, audit, synthetic, now
        self.max_attempts = int(cfg["decision"]["max_correction_attempts"])
        self.convention = active_profile(cfg).get("input_intensity_convention", "signed")

    # ------------------------------------------------------------------ helpers
    def _rec(self, kind: str, payload: dict, lineage: str, aid: str) -> dict:
        # every record names the exact input it belongs to: a late response stays with ITS prediction and version
        return self.repo.append(kind, {"input_fingerprint": self._fp, **payload}, lineage_id=lineage, article_id=aid,
                                synthetic=self.synthetic)

    def _stored(self, lineage: str, fp: str) -> dict[str, list[dict]]:
        """Payloads already recorded for this lineage and exactly this input, by kind."""
        out: dict[str, list[dict]] = {}
        for r in self.repo.records(None, lineage):
            if r["kind"] not in UNIFIED_KINDS and (r["payload"] or {}).get("input_fingerprint") == fp:
                out.setdefault(r["kind"], []).append(r["payload"])
        return out

    def _finished(self, stored: dict, provider: Any) -> dict | None:
        """The recorded outcome when a new run could not add anything: completed, or still waiting for the same
        external response / provider. None = process (first run, new response, or budget left after a failure)."""
        last = (stored.get("lineage_outcome") or [None])[-1]
        n_done = sum(bool(a.get("attempt_consumed")) for a in stored.get("correction_attempt") or [])
        if last is None or n_done > sum(bool(a.get("attempt_consumed")) for a in last.get("attempts_all") or []):
            return None                                      # interrupted before the outcome was recorded
        stop = last.get("stop_reason")
        if stop == "pending_external":
            rid = stored["correction_attempt"][-1].get("request_id")
            has = getattr(provider, "has_response", None)
            return None if provider is not None and (has is None or has(rid)) else last
        if stop == "provider_unavailable":
            return None if provider is not None else last
        if stop in RETRY_STOPS and provider is not None:
            usable = getattr(provider, "usable_response", None)     # the same recorded failure is not read again
            return None if usable is None or usable(stored["correction_attempt"][-1].get("request_id")) else last
        return last

    def _request_id(self, lineage: str, attempt: int, fb: dict, provider: Any) -> str:
        """Deterministic; bound to the prediction: a request id already used for ANOTHER prediction of this article
        gets the prediction id added, so an old response can never correct a new prediction."""
        rid, pid = request_id(lineage, attempt, fb["feedback_id"]), fb["original_prediction_id"]
        seen = {((r["payload"].get("request") or {}).get("feedback_packet") or {}).get("original_prediction_id")
                for r in self.repo.records("correction_attempt", lineage) if r["payload"].get("request_id") == rid}
        queued = getattr(provider, "queued_prediction", None)
        seen.add(queued(rid) if queued else None)
        return rid if not seen - {None, pid} else request_id(lineage, attempt, f"{fb['feedback_id']}|{pid}")

    @staticmethod
    def _released(final: list[dict], reports: list[dict], initial: dict, attempts: list[dict],
                  original: list[dict]) -> list[dict]:
        """Units Loop 1 makes available to Level 2: those that became PASS through an accepted correction, and those
        that had passed but were held by the article-level protection until the article was resolved. The latter keep
        their ORIGINAL prediction (never replaced, never released twice)."""
        late = {unit_key(r["packet_id"]): r for r in original if r["decision"] == "PASS" and not r["enters_level2"]}
        last = next((a["request_id"] for a in reversed(attempts) if a.get("accepted")), None)
        rep = {unit_key(r["packet_id"]): r for r in reports}
        by_n = {a["attempt_number"]: a for a in attempts if a.get("accepted")}
        return [{"unit_key": u["unit_key"], "report": rep[u["unit_key"]], "attempt": u["source_attempt"],
                 "request_id": by_n[u["source_attempt"]]["request_id"]}
                for u in final if u["level2_eligible"] and u["source_attempt"] in by_n
                and initial.get(u["unit_key"]) != "PASS"] + \
               [{"unit_key": u["unit_key"], "report": late[u["unit_key"]], "attempt": 0, "request_id": last,
                 "held_original": True} for u in final if u["level2_eligible"] and u["unit_key"] in late]

    def evaluate(self, article: dict, output: Any, envelope: dict, laya: dict | None, attempt: int) -> list[dict]:
        versions = {k: envelope.get(k) for k in VERSION_KEYS if envelope.get(k) is not None}
        if isinstance(envelope.get("provenance"), dict):
            versions["input_provenance"] = envelope["provenance"]
        gen = {k: envelope.get(k) for k in ("done_reason", "eval_count", "num_predict") if k in envelope}
        packets = build_packets(article, output, laya, versions, attempt, generation=gen,
                                envelope={k: v for k, v in envelope.items() if k != "output"},
                                intensity_convention=self.convention)
        return [r.to_dict() for r in evaluate_packets(packets, self.cfg, self.ctx, self.audit)]

    def _integrity(self, resp: CorrectionResponse, model: str, aid: str, article: dict) -> list[str]:
        out = []
        if not same_model(model, resp.model_name):
            out.append(f"cross_model_response: produced by {resp.model_name!r}, originating model {model!r}")
        meta = resp.metadata or {}
        if meta.get("article_id") not in (None, "") and str(meta["article_id"]) != aid:
            out.append(f"article_id_mismatch: response for {meta['article_id']!r}")
        used = meta.get("context_max_published_at")
        if used:
            tz = self.cfg["guardrails"]["G7_temporal_and_duplicates"]["assume_timezone_if_missing"]
            u, pub = parse_timestamp(used, tz), parse_timestamp(article.get("published_at"), tz)
            if u is None or pub is None or u > pub:
                out.append(f"correction_lookahead: used information published at {used}, after the article "
                           f"({article.get('published_at')})")
        return out

    # ------------------------------------------------------------------ main loop
    def process_article(self, article: dict, envelope: dict | None, laya: dict | None = None,
                        initial_reports: list | None = None) -> dict[str, Any]:
        env = dict(envelope or {})
        aid = str(article.get("article_id"))
        model = env.get("model_name")
        lineage = lineage_id(aid, model)
        original_output = copy.deepcopy(env.get("output"))
        out0, _ = parse_llm_output(copy.deepcopy(original_output))
        t0 = time.perf_counter()
        reports = [r if isinstance(r, dict) else r.to_dict() for r in initial_reports] if initial_reports \
            else self.evaluate(article, copy.deepcopy(original_output), env, laya, 0)
        eval_ms = [round((time.perf_counter() - t0) * 1000, 3)]
        fp = input_fingerprint(article, env, reports, self.cfg)
        self._fp = fp
        stored = self._stored(lineage, fp)
        done = [a for a in stored.get("correction_attempt") or [] if a.get("attempt_consumed")]
        good = [a for a in done if a.get("accepted")]
        resumed = next((e["reports"] for e in reversed(stored.get("re_evaluation") or [])
                        if good and e["attempt"] == good[-1]["attempt_number"]), None)
        last = self._finished(stored, self.providers.get(model))
        if last is not None:
            return {**{k: v for k, v in last.items() if k != "attempts_all"}, "resumed": True, "corrected_units":
                    self._released(last["final_units"], resumed or reports, last["initial_decisions"], good, reports)}
        if not stored.get("evaluation"):
            self._rec("evaluation", {"attempt": 0, "prediction_id": prediction_id(aid, model, original_output),
                                     "original_prediction": original_output, "reports": reports,
                                     "envelope": {k: v for k, v in env.items() if k != "output"},
                                     "article_meta": {k: article.get(k) for k in (
                                         "published_at", "effective_trade_date", "source", "company_ids")}},
                      lineage, aid)
        initial = {unit_key(r["packet_id"]): r["decision"] for r in reports}
        base_reports, base_out, base_raw = reports, out0, original_output
        used = self.repo.attempts_used(lineage)
        attempts, history, targeted, stop, routes_last, routes_first = [], [], set(), None, [], None
        targeted_codes: set = set()
        for a in done:                          # resume: earlier attempts on this same prediction, from the repository
            attempts.append(a)
            targeted |= set(a.get("targets") or [])
            if a.get("comparison"):
                history.append({"attempt_number": a["attempt_number"], "outcome": a["outcome"],
                                **{k: a["comparison"][k] for k in ("blocking_resolved", "blocking_remaining",
                                                                   "blocking_introduced")}})
            targeted_codes |= set(((a.get("request") or {}).get("feedback_packet") or {}).get("error_codes") or [])
        if resumed:
            base_reports, base_raw = resumed, copy.deepcopy(good[-1]["corrected_output"])
            base_out, _ = parse_llm_output(copy.deepcopy(base_raw))
        evidence_ok = bool(article.get("article_text")) and original_output is not None
        while True:
            aa = analyze_article(base_reports, output=base_out, envelope=env, cfg=self.cfg)
            routes = route_article(aa, cfg=self.cfg, attempts_used=used, evidence_available=evidence_ok)
            routes_last = routes
            routes_first = routes if routes_first is None else routes_first
            self._rec("error_analysis", aa, lineage, aid)
            self._rec("routing", {"attempts_used": used, "routes": routes}, lineage, aid)
            loop1 = [r for r in routes if r["primary_route"] == tx.LOOP1]
            if not loop1:
                if all(r["decision"] == "PASS" for r in routes):
                    stop = "passed"
                elif any(r["priority_rule"] == "P1" and "budget" in r["reason"] for r in routes):
                    stop = "budget_exhausted"
                elif any(r["primary_route"] == tx.TERMINAL for r in routes) and not attempts:
                    stop = "terminal_error"
                else:
                    stop = "no_loop1_route"
                break
            provider = self.providers.get(model)
            if provider is None:
                stop = "provider_unavailable"
                break
            attempt = used + 1
            fb = build_feedback_packet(article=article, output=base_out, envelope=env, analyses=aa["units"],
                                       routes=routes, cfg=self.cfg, attempt_number=attempt,
                                       history=history, decision_cutoff=self.decision_cutoff, now=self.now)
            problems = validate_feedback_packet(fb)
            self._rec("feedback_packet", {"packet": fb, "validation_errors": problems}, lineage, aid)
            if problems:
                stop = "invalid_feedback_packet"
                break
            targeted |= {r["unit_key"] for r in loop1}
            targeted_codes |= {c for r in loop1 for c in r["correction_targets"]}
            req = CorrectionRequest(self._request_id(lineage, attempt, fb, provider), lineage, aid,
                                    fb["originating_model"], attempt, fb, copy.deepcopy(base_raw),
                                    article.get("article_text") or "",
                                    float((self.cfg.get("feedback_layer") or {}).get("correction_timeout_s", 600)))
            t1 = time.perf_counter()
            try:
                resp = provider.correct(req)
            except FeedbackStorageError:
                raise                        # storage, not the model: no attempt is consumed
            except TimeoutError as exc:
                resp = CorrectionResponse(TIMEOUT, model_name=getattr(provider, "model_name", None), error=str(exc))
            except Exception as exc:  # noqa: BLE001  provider errors never crash the evaluation
                resp = CorrectionResponse(FAILED, model_name=getattr(provider, "model_name", None),
                                          error=f"{type(exc).__name__}: {exc}")
            call_ms = round((time.perf_counter() - t1) * 1000, 3)
            consumed = resp.status == OK       # only a returned output is a completed attempt
            att = {"attempt_number": attempt, "request_id": req.request_id, "feedback_id": fb["feedback_id"],
                   "provider_status": resp.status, "provider_model": resp.model_name, "attempt_consumed": consumed,
                   "provider_latency_ms": call_ms, "model_latency_s": resp.latency_s, "cost": resp.cost,
                   "error": resp.error, "request": req.to_dict(), "response": resp.to_dict(),
                   "targets": sorted(r["unit_key"] for r in loop1)}
            if resp.status != OK:
                self._rec("correction_attempt", att, lineage, aid)
                attempts.append(att)
                stop = {UNSUPPORTED: "unsupported_capability", PENDING: "pending_external",
                        TIMEOUT: "timeout"}.get(resp.status, "provider_failure")
                break
            used += 1
            integrity = self._integrity(resp, model, aid, article)
            new_out, perrs = parse_llm_output(copy.deepcopy(resp.output))
            contract_valid = not perrs
            prov = (resp.metadata or {}).get("provenance")       # a mock response declared as such is refused by G1
            # an OK response is a successful generation; events lost in the ORIGINAL extraction stay lost
            new_env = {**{k: v for k, v in env.items() if k not in ("output", "run_error")},
                       "generation_status": "success", "correction_attempt": attempt,
                       **({"provenance": prov} if isinstance(prov, dict) else {}),
                       "model_version": resp.model_version or env.get("model_version"),
                       "attempt_count": attempt}
            t2 = time.perf_counter()
            new_reports = self.evaluate(article, copy.deepcopy(resp.output), new_env, laya, attempt)
            eval_ms.append(round((time.perf_counter() - t2) * 1000, 3))
            scope = fb["constraints"]["allowed_change_scope"]
            cmp = compare_evaluations(base_reports, new_reports, base_out, new_out, self.cfg,
                                      targets={r["unit_key"] for r in loop1}, scope=scope,
                                      contract_valid=contract_valid, integrity=integrity)
            att.update(outcome=cmp["outcome"], comparison=cmp, contract_errors=[e.code for e in perrs],
                       corrected_output=resp.output, accepted=cmp["outcome"] in (RESOLVED, PARTIAL))
            self._rec("re_evaluation", {"attempt": attempt, "reports": new_reports}, lineage, aid)
            self._rec("correction_attempt", att, lineage, aid)
            self._rec("comparison", cmp, lineage, aid)
            attempts.append(att)
            history.append({"attempt_number": attempt, "outcome": cmp["outcome"],
                            "blocking_resolved": cmp["blocking_resolved"],
                            "blocking_remaining": cmp["blocking_remaining"],
                            "blocking_introduced": cmp["blocking_introduced"]})
            if cmp["outcome"] in (RESOLVED, PARTIAL):
                base_reports, base_out, base_raw = new_reports, new_out, resp.output
            if cmp["outcome"] == INTEGRITY:
                stop = "integrity_violation"
                break
        final, release = self._finalize(base_reports, stop, used, routes_last)
        if release["rejected_after_corrections"]:
            stop = "integrity_violation" if stop == "integrity_violation" else "budget_exhausted"
        outcome = {"loop1_version": LOOP1_VERSION, "input_fingerprint": fp, "lineage_id": lineage, "article_id": aid,
                   "originating_model": model, "synthetic": self.synthetic, "stop_reason": stop,
                   "attempts_used": used, "max_attempts": self.max_attempts, "attempts": [
                       {k: a.get(k) for k in ("attempt_number", "provider_status", "outcome", "accepted",
                                              "attempt_consumed", "provider_latency_ms", "error")} for a in attempts],
                   "initial_decisions": initial, "final_units": final, "targeted_codes": sorted(targeted_codes),
                   "final_decisions": {u["unit_key"]: u["final_decision"] for u in final},
                   "level2_units": [u["unit_key"] for u in final if u["level2_eligible"]], "article_release": release,
                   "original_prediction_unchanged": json.dumps(original_output, sort_keys=True, default=str)
                   == json.dumps(env.get("output"), sort_keys=True, default=str),
                   "evaluation_ms": eval_ms,
                   "initial_routes": {r["unit_key"]: {"primary": r["primary_route"], "rule": r["priority_rule"],
                                      "secondary": sorted({s["route"] for s in r["secondary_routes"]})}
                                      for r in routes_first or []},
                   "final_routes": {r["unit_key"]: r["primary_route"] for r in routes_last}}
        self._rec("lineage_outcome", {**outcome, "attempts_all": [
            {k: a.get(k) for k in ("request_id", "attempt_consumed")} for a in attempts]}, lineage, aid)
        if {**release} != {k: v for k, v in (stored.get("article_release") or [{}])[-1].items()
                           if k != "input_fingerprint"}:
            self._rec("article_release", release, lineage, aid)
        already = {p["unit_key"] for p in stored.get("level2_release") or []}
        for u in final:
            if u["level2_eligible"] and u["unit_key"] not in already:
                self._rec("level2_release", {"unit_key": u["unit_key"], "packet_id": u["packet_id"],
                                             "evaluation_id": u["evaluation_id"],
                                             "source_attempt": u["source_attempt"],
                                             "isolated_test_release": self.synthetic}, lineage, aid)
        return {**outcome, "resumed": bool(stored),
                "corrected_units": self._released(final, base_reports, initial, attempts, reports)}

    def _finalize(self, reports: list[dict], stop: str, used: int, routes: list[dict]) -> tuple[list[dict], dict]:
        """Final unit decisions, then the article decision and release recomputed from them. Something still open after
        the last allowed attempt, or a correction that broke integrity, rejects the article: none of it is released."""
        route_of = {r["unit_key"]: r for r in routes}
        out = []
        for r in reports:
            uk = unit_key(r["packet_id"])
            dec, reason = r["decision"], r["decision_reason"]
            rt = route_of.get(uk, {})
            route = rt.get("primary_route")
            unresolved = r.get("reason_type") == UNRESOLVED_PREDICTION
            if dec == "REVIEW" and (used >= self.max_attempts or stop in UNRESOLVED_STOPS):
                dec, unresolved = "REJECT", True
                reason = f"unresolved after {used} correction attempt(s): {stop}: {r['decision_reason']}"
            elif dec != "PASS" and rt.get("primary_route") == tx.TERMINAL:
                dec, reason = "REJECT", rt.get("reason") or reason
            out.append({"unit_key": uk, "packet_id": r["packet_id"], "evaluation_id": r.get("evaluation_id"),
                        "final_decision": dec, "final_reason": reason, "source_attempt": r.get("attempt_count", 0),
                        "final_route": tx.TERMINAL if dec == "REJECT" else route, "pending": dec == "REVIEW",
                        "unresolved": unresolved})
        first = (reports[0].get("article_release") or {}) if reports else {}
        codes = {unit_key(r["packet_id"]): sorted({e["code"] for e in r.get("errors") or []}) for r in reports}
        rel = article_release([{"unit_key": u["unit_key"], "decision": u["final_decision"], "codes": codes[u["unit_key"]],
                                "reason": u["final_reason"], "unresolved": u["unresolved"]} for u in out],
                              {"state": first.get("generation_state"), "findings": first.get("article_findings"),
                               "missing_metadata": first.get("missing_metadata")}, self.cfg, used)
        for u in out:
            u["level2_eligible"] = u["final_decision"] == "PASS" and u["unit_key"] not in rel["held_units"]
        return out, rel
