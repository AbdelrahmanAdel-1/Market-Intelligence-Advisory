"""Immediate Correction path (v1.3): tickets for NLP Level 1, its responses, and the re-evaluation through G1-G8.

Every REVIEW article has exactly one ticket (Schema 03). A ticket carries the full article text, so it lives in its own
store (JSON Lines, next to the correction queue, outside Git); the Feedback Repository keeps the same record without the
text. Sending a ticket starts nothing: NLP Level 1 decides how to resolve it and says so in its response.

A response is accepted only when it belongs to the open ticket, names the originating model for any inference, and gives
evidence for recovered data. The WHOLE article is then evaluated again: that is one completed correction attempt, whoever
corrected (the model, or an upstream component without inference). One counter per lineage, shared with Loop 1, at most
decision.max_correction_attempts (2). Article PASS: released, ticket RESOLVED, no further attempt. Still open after the
last attempt: article REJECT, ticket CLOSED_REJECTED with every unresolved finding. An answer that brings no correction
(FAILED, UNRESOLVED, nothing changed) or that was already given is not an attempt: the ticket stays PENDING. A record an
upstream owner produced again (Laya, dates, candidates) and delivered with the next input file is an attempt too
(_delivered_correction). Nothing leaves REVIEW without passing G1-G8, and no state waits for a person.
"""
from __future__ import annotations

import copy
import json
import threading
from datetime import datetime
from pathlib import Path
from typing import Any

from . import unified_feedback as uf
from . import unified_schemas as us
from .adapters import parse_llm_output
from .correction import CorrectionResponse
from .error_analysis import _uid, analyze_article, unit_key
from .feedback import lineage_id
from .feedback_repository import FeedbackStorageError, _parse
from .loop1 import (
    INTEGRITY,
    NO_PROGRESS,
    PARTIAL,
    REGRESSION,
    RESOLVED,
    Loop1Orchestrator,
    compare_evaluations,
    input_fingerprint,
)
from .routing import route_article

# Generation metadata NLP Level 1 may supply. Anything else in updated_generation_metadata is refused.
METADATA_KEYS = ("generation_status", "run_error", "done_reason", "eval_count", "num_predict", "pipeline_completeness",
                 "model_version", "prompt_version", "codebook_version", "architecture_id", "architecture_version")
RUN_KEYS = ("generation_status", "run_error", "done_reason", "eval_count", "num_predict")    # describe ONE model run
LEGACY_HUMAN = {"HUMAN_VERIFICATION_REQUESTED", "requested_human_verification", "recorded_human_verification"}
MOCK_KINDS = ("mock", "synthetic", "simulated", "test")


class ResponseRefused(ValueError):
    """The response is not usable. ``code`` is stable; the ticket is unchanged and no attempt is counted."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


class TicketStore:
    """Tickets by id. With a path: append-only JSON Lines, re-read when another process appended to it."""

    def __init__(self, path: str | Path | None = None):
        self.path = Path(path) if path else None
        self.load_errors: list[dict] = []
        self._entries: dict[str, dict] = {}
        self._offset = self._line = 0
        self._lock = threading.RLock()
        self._refresh()

    def _apply(self, row: dict) -> None:
        if row.get("type") == "ticket":
            self._entries[row["ticket"]["ticket_id"]] = {"ticket": row["ticket"], "context": row["context"]}
        elif row.get("ticket_id") in self._entries:
            e = self._entries[row["ticket_id"]]
            e["ticket"] = {**e["ticket"], **(row.get("ticket_changes") or {})}
            e["context"] = {**e["context"], **(row.get("context_changes") or {})}
        else:
            raise ValueError("change of an unknown ticket")

    def _refresh(self) -> None:
        if self.path is None or not self.path.exists() or self.path.stat().st_size <= self._offset:
            return
        with self.path.open("rb") as fh:
            fh.seek(self._offset)
            data = fh.read()
        done = data.rfind(b"\n") + 1
        for line in data[:done].split(b"\n")[:-1]:
            self._line += 1
            if line.strip():
                row, err = _parse(line)
                try:
                    if err is None:
                        self._apply(row)
                except (KeyError, TypeError, ValueError) as exc:
                    err = f"not a ticket record: {exc}"
                if err:
                    self.load_errors.append({"line": self._line, "error": err})
        self._offset += done

    def _write(self, row: dict) -> None:
        row = json.loads(json.dumps(row, ensure_ascii=False, default=str))       # memory holds what the file holds
        if self.path is not None:
            line = json.dumps(row, ensure_ascii=False).encode("utf-8") + b"\n"
            try:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                size = self.path.stat().st_size if self.path.exists() else 0
                with self.path.open("ab") as fh:         # close an interrupted line: it must not swallow this one
                    fh.write(line if size == self._offset else b"\n" + line)
            except OSError as exc:
                raise FeedbackStorageError(f"ticket store {self.path} is not writable: {exc}") from exc
            if size == self._offset:
                self._offset += len(line)
                self._line += 1
            else:
                self._refresh()
                return
        self._apply(row)

    def open(self, ticket: dict, context: dict) -> None:
        with self._lock:
            self._refresh()
            if ticket["ticket_id"] in self._entries:
                raise ValueError(f"ticket {ticket['ticket_id']} already exists")
            self._write({"type": "ticket", "ticket": ticket, "context": context})

    def change(self, tid: str, ticket_changes: dict, context_changes: dict | None = None) -> dict:
        with self._lock:
            e = self.get(tid)
            changes = {**ticket_changes, "revision": e["ticket"]["revision"] + 1}
            self._write({"type": "change", "ticket_id": tid, "ticket_changes": changes,
                         "context_changes": context_changes or {}})
            return self.get(tid)

    def get(self, tid: str) -> dict:
        with self._lock:
            self._refresh()
            return copy.deepcopy(self._entries[tid])

    def has(self, tid: str) -> bool:
        with self._lock:
            self._refresh()
            return tid in self._entries

    def tickets(self, status: str | None = None, article_id: str | None = None, lineage: str | None = None) -> list[dict]:
        """Ticket headers' source, oldest first (read-only references: do not modify)."""
        with self._lock:
            self._refresh()
            return [e["ticket"] for e in self._entries.values()
                    if (status is None or e["ticket"]["processing_status"] == status)
                    and (article_id is None or e["ticket"]["article_id"] == str(article_id))
                    and (lineage is None or e["ticket"]["lineage_id"] == lineage)]


def response_id(resp: dict) -> str:
    """Identity of an answer: the same content sent twice is the same response (an omitted field equals null)."""
    return "rs-" + _uid(json.dumps({k: v for k, v in resp.items() if k not in ("timestamp", "attempt_history")
                                    and v not in (None, [])},
                                   sort_keys=True, ensure_ascii=False, default=str))


def _attempt(number: int, kind: str, step: dict) -> dict:
    """One line of the ticket's attempt history: what the last correction solved, left open or broke."""
    c = step.get("comparison") or {}
    return {"attempt_number": number, "kind": kind, "outcome": step.get("outcome"), "accepted": bool(step.get("accepted")),
            **{k: c.get(k) or [] for k in ("blocking_resolved", "blocking_remaining", "blocking_introduced",
                                           "changed_fields")}}


def without_text(ticket: dict) -> dict:
    return {**{k: v for k, v in ticket.items() if k not in ("article_text", "allowed_output_schema")},
            "article_text_chars": len(ticket["article_text"])}


def _owned_input(component: str, article: dict, laya: Any) -> str | None:
    """The part of an article's input that a component without a response channel delivers (None: it has a channel)."""
    part = {uf.LAYA: laya, uf.DATA: [article.get(k) for k in ("published_at", "effective_trade_date")],
            uf.ENTITY: article.get("company_ids") or article.get("candidate_company_ids")}
    return json.dumps(part[component], sort_keys=True, ensure_ascii=False, default=str) if component in part else None


class ImmediateCorrection:
    """Opens, updates and closes tickets. ``orchestrator``: laya -> Loop1Orchestrator of the service (same G1-G8, same
    configuration, same reference data, same finalisation rules as every other evaluation)."""

    def __init__(self, cfg: dict, repository: Any, store: TicketStore, orchestrator: Any):
        self.cfg, self.repo, self.store, self._orch = cfg, repository, store, orchestrator
        self.max_attempts = int(cfg["decision"]["max_correction_attempts"])

    # ------------------------------------------------------------------ records
    def _rec(self, kind: str, payload: dict, ctx: dict, synthetic: bool = False) -> dict:
        return self.repo.append(kind, {"input_fingerprint": ctx["fingerprint"], **payload},
                                lineage_id=ctx["lineage_id"], article_id=ctx["article_id"], synthetic=synthetic)

    def _stored(self, kind: str, lineage: str, fp: str) -> list[dict]:
        return [r["payload"] for r in self.repo.records(kind, lineage) if r["payload"].get("input_fingerprint") == fp]

    # ------------------------------------------------------------------ Schemas 01-04 of a first evaluation
    def open(self, article: dict, envelope: dict, laya: dict | None, reports: list[dict],
             now: datetime | None = None) -> dict:
        """Record Schema 01 for the article and, only for a REVIEW article, Schemas 02, 03 and 04. Idempotent."""
        aid, lin = str(article.get("article_id")), lineage_id(str(article.get("article_id")), envelope.get("model_name"))
        fp = input_fingerprint(article, envelope, reports, self.cfg)
        ctx = {"article_id": aid, "lineage_id": lin, "fingerprint": fp}
        tid, eid = uf.ticket_id(lin, fp), uf.article_evaluation_id(aid, fp)
        release = reports[0].get("article_release") or {}
        if self._stored("guardrail_result", lin, fp):           # known input: nothing is recorded or ticketed twice
            if self.store.has(tid):
                self._supersede_others(ctx, tid)
                self._reopen(ctx, tid)
                return {**ctx, "evaluation_id": eid, "ticket_id": tid}
            if release.get("article_decision") != "REVIEW":
                return {**ctx, "evaluation_id": eid, "ticket_id": None}
        guards = [o for r in reports for o in uf.guardrail_outputs(r, self.cfg, eid)]
        out, _ = parse_llm_output(copy.deepcopy(envelope.get("output")))
        analysis = analyze_article(reports, output=out, envelope=envelope, cfg=self.cfg)
        fb = uf.build_evaluation_feedback(article_id=aid, lineage=lin, evaluation_id=eid, output=envelope.get("output"),
                                          model_name=envelope.get("model_name"), reports=reports, analysis=analysis,
                                          release=release, guardrails=guards, now=now)
        self._delivered_correction(ctx, tid, article, laya, release)
        self._supersede_others(ctx, tid)
        if fb is not None:
            t = uf.build_ticket(fb, article=article, envelope=envelope, cfg=self.cfg, fingerprint=fp,
                                attempts_used=self.repo.attempts_used(lin), now=now)
            if not self._stored("long_term_feedback", lin, fp):
                self._rec("evaluation_feedback", {"feedback": fb, "routing": uf.feedback_paths(fb)}, ctx)
                self._rec("long_term_feedback", uf.build_long_term(fb, t, reports, self.cfg, now), ctx)
                self._rec("correction_ticket", without_text(t), ctx)
            self.store.open(t, {**ctx, "envelope": envelope, "article": {
                k: v for k, v in article.items() if k not in ("article_text", "clean_body")},
                "laya": laya, "config_hash": self.cfg.get("_config_hash"), "initial_decisions": {unit_key(r["packet_id"]): r["decision"] for r in reports}})
        self._audit_rejects(reports, ctx, eid)
        # last: its presence means that everything above was recorded
        if not self._stored("guardrail_result", lin, fp):
            self._rec("guardrail_result", {"evaluation_id": eid, "results": guards}, ctx)
        return {**ctx, "evaluation_id": eid, "ticket_id": tid if fb is not None else None}

    def record_without_lineage(self, report: dict) -> None:
        """A repeated occurrence of an article: Schema 01 and, for REJECT, the audit record; never a ticket."""
        eid = "ev-" + _uid(report.get("article_id"), report.get("evaluation_id"))
        ctx = {"fingerprint": None, "lineage_id": None, "article_id": report.get("article_id")}
        self._rec("guardrail_result", {"evaluation_id": eid, "results": uf.guardrail_outputs(report, self.cfg, eid)}, ctx)
        self._audit_rejects([report], ctx, eid)

    def _audit_rejects(self, reports: list[dict], ctx: dict, eid: str, final: list[dict] | None = None,
                       synthetic: bool = False) -> None:
        """REJECT branch: output blocked, reasons and evidence kept. Terminal, no feedback path."""
        end = {u["unit_key"]: (u["final_decision"], u["final_reason"]) for u in final or []}
        rows = [(r, why) for r in reports for dec, why in [end.get(unit_key(r["packet_id"]), (
            r["decision"], r["decision_reason"]))] if dec == "REJECT"]
        if rows and not (ctx["lineage_id"] and any(p["evaluation_id"] == eid for p in self._stored(
                "reject_audit", ctx["lineage_id"], ctx["fingerprint"]))):
            self._rec("reject_audit", {"evaluation_id": eid, "output_blocked": True, "terminal": True, "units": [
                {"evaluation_unit_id": unit_key(r["packet_id"]), "reason": why, "errors": [
                    {k: e.get(k) for k in ("code", "guardrail", "field", "message", "evidence")}
                    for e in r.get("errors") or []]} for r, why in rows]}, ctx, synthetic)

    def _delivered_correction(self, ctx: dict, tid: str, article: dict, laya: dict | None, release: dict) -> None:
        """Laya, the data component and the Entity Layer can answer by delivering their record again with the next input.
        The first evaluation of the article with a changed record of a component that has an open finding is therefore
        one completed attempt. A new extraction is a new prediction, not an answer: the extraction model answers its
        ticket. A changed configuration is no correction either."""
        for t in list(self.store.tickets(lineage=ctx["lineage_id"])):
            if t["ticket_id"] == tid or t["processing_status"] not in us.OPEN_STATUSES:
                continue
            old = self.store.get(t["ticket_id"])["context"]
            asked = {f.get("responsible_component") for f in t["findings"]}
            by = sorted(c for c in asked if c and _owned_input(c, article, laya) != _owned_input(c, old["article"], old["laya"]))
            if not by or not old.get("config_hash") or old["config_hash"] != self.cfg.get("_config_hash"):
                continue
            n = self.repo.attempts_used(ctx["lineage_id"]) + 1
            step = {"request_id": f"dl-{_uid(t['ticket_id'], tid)}", "ticket_id": t["ticket_id"], "next_ticket_id": tid,
                    "attempt_number": n, "attempt_consumed": True, "kind": "delivered_input", "components": by, "outcome":
                    "resolved" if release.get("article_decision") == "PASS" else "delivered",
                    "accepted": True, "corrected_output": None}
            self._rec("upstream_resolution", step, ctx)
            self._long_term(old, history={"response_id": step["request_id"], "kind": "upstream_resolution",
                                          "attempt_number": n, "outcome": step["outcome"], "accepted": True,
                                          "actions_performed": ["delivered_input"], "timestamp": uf.now_iso()})
            return

    def _supersede_others(self, ctx: dict, tid: str) -> None:
        """One open ticket per lineage: a new prediction or configuration replaces the ticket of the old one."""
        for t in list(self.store.tickets(lineage=ctx["lineage_id"])):
            if t["ticket_id"] != tid and t["processing_status"] in us.OPEN_STATUSES:
                old = self.store.get(t["ticket_id"])
                self.store.change(t["ticket_id"], {"processing_status": us.SUPERSEDED})
                self._long_term(old["context"], resolution_status=us.SUPERSEDED)

    def _reopen(self, ctx: dict, tid: str) -> None:
        t = self.store.get(tid)["ticket"]
        if t["processing_status"] == us.SUPERSEDED:
            self.store.change(tid, {"processing_status": us.PENDING,
                                    "attempt_count": self.repo.attempts_used(ctx["lineage_id"])})
            self._long_term(ctx, resolution_status=us.PENDING)

    def _long_term(self, ctx: dict, synthetic: bool = False, history: dict | None = None, **changes) -> dict:
        """Append the next revision of Schema 04; earlier revisions stay."""
        last = {k: v for k, v in self._stored("long_term_feedback", ctx["lineage_id"], ctx["fingerprint"])[-1].items()
                if k != "input_fingerprint"}
        new = {**last, **changes, "revision": last["revision"] + 1, "timestamp": uf.now_iso()}
        if history:
            new["correction_history"] = [*last["correction_history"], history]
        self._rec("long_term_feedback", us.check(new, "04_long_term_improvement_feedback"), ctx, synthetic)
        return new

    # ------------------------------------------------------------------ after Loop 1 (recorded queue responses)
    def sync_loop1(self, opened: dict, outcome: dict) -> None:
        """Bring the ticket up to date with attempts Loop 1 replayed from the external correction queue."""
        tid = opened["ticket_id"]
        if tid is None or outcome.get("ticket_id"):
            return
        entry = self.store.get(tid)
        t, ctx = entry["ticket"], entry["context"]
        same = outcome["attempts_used"] == t["attempt_count"] and outcome["article_release"]["article_decision"] == "REVIEW"
        if same or t["processing_status"] not in us.OPEN_STATUSES:
            return
        syn = bool(outcome.get("synthetic"))
        done = [a for a in self._stored("correction_attempt", ctx["lineage_id"], ctx["fingerprint"])
                if a.get("attempt_consumed")]
        good = [a for a in done if a.get("accepted")]
        evals = {p["attempt"]: p["reports"] for p in self._stored("re_evaluation", ctx["lineage_id"], ctx["fingerprint"])}
        env = ctx["envelope"]
        if good:
            env = {**{k: v for k, v in env.items() if k != "run_error"}, "output": good[-1]["corrected_output"],
                   "generation_status": "success", "correction_attempt": good[-1]["attempt_number"]}
        known = {h.get("response_id") for h in self._stored("long_term_feedback", ctx["lineage_id"],
                                                            ctx["fingerprint"])[-1]["correction_history"]}
        for a in done:
            if a["request_id"] not in known:
                self._long_term(ctx, syn, {"response_id": a["request_id"], "kind": "model_inference",
                                           "attempt_number": a["attempt_number"], "outcome": a.get("outcome") or
                                           a["provider_status"], "accepted": bool(a.get("accepted")),
                                           "actions_performed": ["same_model_inference"]})
        base = evals.get(good[-1]["attempt_number"]) if good else None
        self._close_or_update(entry, base, outcome["article_release"], outcome["attempts_used"], env, None,
                              good[-1]["corrected_output"] if good else None, syn, extra={"attempt_history": [
                                  _attempt(a["attempt_number"], "model_inference", a) for a in done]})

    def _close_or_update(self, entry: dict, reports: list[dict] | None, release: dict, used: int, env: dict,
                         candidates: list | None, corrected: Any, synthetic: bool,
                         evaluation_id: str | None = None, extra: dict | None = None, history: dict | None = None) -> dict:
        """Ticket and long-term record after an evaluation or a counted attempt. ``reports``: the accepted state, None
        when the previous one stays."""
        t, ctx = entry["ticket"], entry["context"]
        decision = release["article_decision"]
        changes: dict[str, Any] = {"attempt_count": used, **(extra or {})}
        lt: dict[str, Any] = {"final_decision": decision}
        if decision != "PASS":                    # still open, or rejected: every unresolved finding is kept
            if reports is not None:
                out, _ = parse_llm_output(copy.deepcopy(env.get("output")))
                an = analyze_article(reports, output=out, envelope=env, cfg=self.cfg)
                rel = {**release, "article_decision": "REVIEW"}
                fnd = uf._article_findings(ctx["article_id"], an, rel, reports) or t["findings"]
                changes.update({**uf.aggregate(fnd), "findings": fnd, "action_types": sorted({f["action_type"] for f in fnd}),
                                "current_prediction": env.get("output")})
        elif reports is not None:
            changes["current_prediction"] = env.get("output")
        status = {"PASS": us.RESOLVED, "REVIEW": us.PENDING}.get(decision, us.CLOSED_REJECTED)
        changes["processing_status"] = status
        cc = {"envelope": env} if reports is not None else {}
        if reports is not None:
            versions = {k: env.get(k) for k in ("model_version", "prompt_version")}
            changes.update(versions)
            lt.update(versions)
        if candidates is not None:
            changes["entity_candidates"] = candidates
            cc["article"] = {**ctx["article"], "company_ids": candidates}
        lt["resolution_status"] = status
        if corrected is not None:
            lt["corrected_prediction"] = corrected
        if reports is not None:
            lt["reevaluation_results"] = {"evaluation_id": evaluation_id, "article_decision": decision,
                                          "units": uf.evaluation_summary(reports)}
        self._long_term(ctx, synthetic, history, **lt)
        ticket = self.store.change(t["ticket_id"], changes, cc)["ticket"]
        self._rec("correction_ticket", without_text(ticket), ctx, synthetic)      # the updated feedback request
        return ticket

    # ------------------------------------------------------------------ responses of NLP Level 1
    def _check(self, resp: Any) -> tuple[dict, bool]:
        problems = us.validate(resp, us.NLP_RESPONSE)
        if problems:
            raise ResponseRefused("invalid_response", "; ".join(problems[:8]))
        try:
            entry = self.store.get(resp["ticket_id"])
        except KeyError as exc:
            raise ResponseRefused("unknown_ticket", f"no ticket {resp['ticket_id']}") from exc
        t, ctx = entry["ticket"], entry["context"]
        for k in ("feedback_id", "article_id", "lineage_id"):
            if resp[k] != t[k]:
                raise ResponseRefused("identity_mismatch", f"{k} {resp[k]!r} does not belong to ticket {t['ticket_id']}")
        kind = str((resp.get("provenance") or {}).get("kind") or "").lower()
        mock = kind in MOCK_KINDS
        if mock and not self.repo.allow_synthetic:
            raise ResponseRefused("mock_response", "a mock response is accepted by an isolated test repository only")
        if t["processing_status"] not in us.OPEN_STATUSES:
            raise ResponseRefused("ticket_closed", f"ticket is {t['processing_status']}")
        acts, infer = set(resp["actions_performed"]), resp["inference_performed"]
        if resp.get("human_verification") or ({resp["processing_status"]} | acts) & LEGACY_HUMAN:
            raise ResponseRefused("human_review_removed", "no human verdict is part of the workflow: the responsible "
                                                          "component returns a correction, or UNRESOLVED")
        if infer != ("same_model_inference" in acts):
            raise ResponseRefused("inconsistent_response", "inference_performed and actions_performed disagree")
        meta = resp.get("updated_generation_metadata") or {}
        unknown = sorted(set(meta) - set(METADATA_KEYS))
        if unknown:
            raise ResponseRefused("unknown_metadata", f"updated_generation_metadata: unknown fields {unknown}")
        if self.repo.attempts_used(ctx["lineage_id"]) >= self.max_attempts:
            raise ResponseRefused("attempts_exhausted", f"{self.max_attempts} correction attempts are already used")
        if infer and not resp.get("model_name"):
            raise ResponseRefused("missing_model", "a response with inference must name the model that ran")
        new_pred = resp.get("updated_prediction")
        changed = new_pred is not None and new_pred != ctx["envelope"].get("output")
        if not infer and changed and not acts & {"recovered_events", "deterministic_correction"}:
            raise ResponseRefused("unexplained_change", "a changed prediction without inference needs the action "
                                                        "recovered_events or deterministic_correction")
        supplied = bool(meta) or resp.get("updated_entity_candidates") is not None or (changed and not infer)
        if supplied and not resp["resolution_evidence"]:
            raise ResponseRefused("missing_evidence", "recovered data needs resolution_evidence: which log, record or "
                                                      "owner it comes from")
        if infer:
            why = self._orch(None)._integrity(CorrectionResponse(
                "ok", model_name=resp["model_name"], metadata={"context_max_published_at": resp.get(
                    "context_max_published_at")}), ctx["envelope"].get("model_name"), ctx["article_id"], ctx["article"])
            if why:
                raise ResponseRefused("integrity_violation", "; ".join(why))
        return entry, mock

    def submit(self, resp: Any, evaluate: bool = True) -> dict:
        """Record a response and evaluate the article again. The same answer sent twice returns the stored result."""
        seen: list[dict] = []
        if isinstance(resp, dict) and isinstance(resp.get("lineage_id"), str):
            rid = response_id(resp)
            seen = [r["payload"] for r in self.repo.records("nlp_response", resp["lineage_id"])
                    if r["payload"].get("response_id") == rid]
            if seen and (seen[-1]["evaluated"] or not evaluate):
                return {**{k: v for k, v in seen[-1].items() if k not in ("response", "input_fingerprint")},
                        "duplicate": True}
        entry, mock = self._check(resp)
        rid = response_id(resp)
        if not seen:
            self._rec("nlp_response", {"response_id": rid, "ticket_id": resp["ticket_id"], "evaluated": False,
                                       "response": resp}, entry["context"], mock)
        if not evaluate:
            return {"response_id": rid, "ticket_id": resp["ticket_id"], "evaluated": False, "duplicate": False,
                    "processing_status": entry["ticket"]["processing_status"]}
        return {**self._process(entry, resp, rid, mock), "duplicate": False}

    def re_evaluate(self, tid: str) -> dict:
        """Evaluate the newest recorded response of a ticket that was not evaluated yet."""
        lin = self.store.get(tid)["ticket"]["lineage_id"]
        rows = [r["payload"] for r in self.repo.records("nlp_response", lin) if r["payload"]["ticket_id"] == tid]
        done = {p["response_id"] for p in rows if p["evaluated"]}
        todo = [p["response"] for p in rows if not p["evaluated"] and p["response_id"] not in done]
        if not todo:
            raise ResponseRefused("nothing_to_evaluate", "the ticket has no response waiting for evaluation; an unchanged "
                                                         "prediction is not evaluated again")
        return self.submit(todo[-1])

    @staticmethod
    def _updated_envelope(env: dict, resp: dict) -> dict:
        new, meta = copy.deepcopy(env), resp.get("updated_generation_metadata") or {}
        if resp["inference_performed"]:
            # The old run's status does not describe the new run and success is never assumed: only what the response
            # states counts. Events lost in the original run stay reported until new completeness metadata replaces it.
            for k in (*RUN_KEYS, "correction_attempt"):
                new.pop(k, None)
            new.update({k: resp[k] for k in ("model_version", "prompt_version") if resp.get(k)})
        new.update(copy.deepcopy(meta))
        if resp.get("updated_prediction") is not None:
            new["output"] = copy.deepcopy(resp["updated_prediction"])
        return new

    def _process(self, entry: dict, resp: dict, rid: str, mock: bool) -> dict:
        t, ctx = entry["ticket"], entry["context"]
        infer, lin = resp["inference_performed"], ctx["lineage_id"]
        article = {**ctx["article"], "article_text": t["article_text"]}
        env, laya = ctx["envelope"], ctx["laya"]
        orch: Loop1Orchestrator = self._orch(laya)
        before = self.repo.attempts_used(lin)
        new_env = self._updated_envelope(env, resp)
        cands = resp.get("updated_entity_candidates")
        if cands is not None and [*cands] == t["entity_candidates"]:
            cands = None
        failed = infer and (resp["processing_status"] == "FAILED" or resp.get("updated_prediction") is None)
        nothing_new = not infer and new_env == env and cands is None
        # a completed attempt = a correction came back; it is always followed by an evaluation of the whole article
        consumed = not failed and not nothing_new and (infer or resp["processing_status"] in (us.RESOLVED,
                                                                                             "PARTIALLY_RESOLVED"))
        used = before + int(consumed)
        prev = orch.evaluate(article, copy.deepcopy(env.get("output")), env, laya, before)
        prev_out, _ = parse_llm_output(copy.deepcopy(env.get("output")))
        reports, cmp, accepted, eid = prev, None, False, None
        if failed or nothing_new:
            outcome = "provider_failure" if failed else "no_change"
        else:
            art2 = article if cands is None else {**article, "company_ids": list(cands)}
            new = orch.evaluate(art2, copy.deepcopy(new_env.get("output")), new_env, laya, used)
            eid = uf.article_evaluation_id(ctx["article_id"], ctx["fingerprint"], rid)
            cmp = self._compare(t, prev, new, prev_out, new_env, infer)
            outcome = cmp["outcome"]
            # recovered facts that settle nothing yet (e.g. only the prompt version) are still kept
            accepted = outcome in (RESOLVED, PARTIAL) or (
                not infer and outcome == NO_PROGRESS and new_env.get("output") == env.get("output"))
            self._rec("guardrail_result", {"evaluation_id": eid, "response_id": rid, "results": [
                o for r in new for o in uf.guardrail_outputs(r, self.cfg, eid)]}, ctx, mock)
            if accepted:
                reports, article = new, art2
        cur_env = new_env if accepted else env
        # ---- routes, stop reason and final decisions: the rules of Loop 1
        out, _ = parse_llm_output(copy.deepcopy(cur_env.get("output")))
        analysis = analyze_article(reports, output=out, envelope=cur_env, cfg=self.cfg)
        routes = route_article(analysis, cfg=self.cfg, attempts_used=used, evidence_available=bool(t["article_text"]))
        passed = all(r["decision"] == "PASS" for r in reports)
        stop = "passed" if passed else "integrity_violation" if outcome == INTEGRITY else \
            "budget_exhausted" if used >= self.max_attempts else "awaiting_response"
        final, release = orch._finalize(reports, stop, used, routes)
        if release["rejected_after_corrections"] and stop == "passed":     # every unit passed, lost events did not return
            stop = "budget_exhausted"
        upstream = t["upstream_resolution_count"] + int(not infer)
        self._record_step(ctx, resp, rid, mock, infer, consumed, used, outcome, accepted, cmp, reports, analysis, routes, final,
                          release, stop, t["ticket_id"], orch)
        history = {"response_id": rid, "kind": "model_inference" if infer else "upstream_resolution",
                   "attempt_number": used if consumed else None, "outcome": outcome, "accepted": accepted,
                   "actions_performed": resp["actions_performed"], "nlp_status": resp["processing_status"],
                   "resolution_evidence": resp["resolution_evidence"], "timestamp": uf.now_iso()}
        ticket = self._close_or_update(
            entry, reports if accepted else None, release, used, cur_env, cands if accepted else None,
            cur_env.get("output") if accepted and cur_env.get("output") != env.get("output") else None, mock, eid,
            {"upstream_resolution_count": upstream, **({"attempt_history": [
                *(t.get("attempt_history") or []), _attempt(used, history["kind"], {"outcome": outcome, "accepted": accepted,
                                                                                    "comparison": cmp})]}
                if consumed else {})}, history)
        self._audit_rejects(reports, ctx, eid or t["evaluation_id"], final, mock)
        result = {"response_id": rid, "ticket_id": t["ticket_id"], "evaluated": True, "outcome": outcome,
                  "accepted": accepted, "inference_performed": infer, "attempt_consumed": consumed, "attempt_count": used,
                  "upstream_resolution_count": upstream, "evaluation_id": eid, "re_evaluated": eid is not None,
                  "unit_decisions": {u["unit_key"]: u["final_decision"] for u in final},
                  "article_release": release, "level2_units": [u["unit_key"] for u in final if u["level2_eligible"]],
                  "processing_status": ticket["processing_status"],
                  "remaining_findings": [] if ticket["processing_status"] == us.RESOLVED else
                  [{k: f[k] for k in ("finding_id", "error_code", "action_type", "responsible_component") if k in f} for f in ticket["findings"]]}
        self._rec("nlp_response", result, ctx, mock)
        return result

    def _compare(self, t: dict, prev: list, new: list, prev_out: Any, new_env: dict, infer: bool) -> dict:
        """Loop 1's comparison. Recovered data are facts about the original run, and an article without any event has
        nothing to protect: new findings there update the ticket instead of being a regression."""
        new_out, errs = parse_llm_output(copy.deepcopy(new_env.get("output")))
        review = {unit_key(r["packet_id"]) for r in prev if r["decision"] == "REVIEW"}
        ev = {r["event_index"] for r in prev if r["decision"] == "REVIEW"}
        wide = None in ev or "low_confidence" in t["error_codes"] or "event_extraction_loss" in t["error_codes"]
        cmp = compare_evaluations(prev, new, prev_out, new_out, self.cfg, targets=review,
                                  scope={"events": "all" if wide else sorted(ev)}, contract_valid=not errs, integrity=[])
        fresh = not infer or not ((prev_out or {}).get("events") if isinstance(prev_out, dict) else None)
        if cmp["outcome"] == REGRESSION and fresh and not (cmp["previously_passing_units_lost"] or cmp[
                "untargeted_units_removed"] or cmp["unrelated_fields_modified"]):
            cmp["outcome"] = PARTIAL if any(r["decision"] != "PASS" for r in new) else RESOLVED
        if cmp["outcome"] == INTEGRITY and not infer:
            cmp["outcome"] = REGRESSION
        # findings of the article itself (events lost in extraction) belong to no unit: compared here
        rel = lambda reps: (reps[0].get("article_release") or {}) if reps else {}
        old, now = ({f["code"] for f in rel(x).get("article_findings") or []} for x in (prev, new))
        cmp.update(article_findings_resolved=sorted(old - now), article_findings_remaining=sorted(now))
        if cmp["outcome"] in (NO_PROGRESS, PARTIAL, RESOLVED) and (old != now or now):
            cmp["outcome"] = RESOLVED if rel(new).get("article_decision") == "PASS" else \
                PARTIAL if old != now or cmp["outcome"] != NO_PROGRESS else NO_PROGRESS
        return cmp

    def _record_step(self, ctx, resp, rid, mock, infer, consumed, used, outcome, accepted, cmp, reports, analysis, routes, final,
                     release, stop, tid, orch) -> None:
        lin, aid, fp = ctx["lineage_id"], ctx["article_id"], ctx["fingerprint"]
        step = {"request_id": rid, "ticket_id": tid, "attempt_number": used if consumed else None,
                "attempt_consumed": consumed,
                "provider_status": "provider_failure" if outcome == "provider_failure" else "ok", "outcome": outcome,
                "accepted": accepted, "comparison": cmp, "corrected_output": resp.get("updated_prediction"),
                "actions_performed": resp["actions_performed"], "targets": sorted(ctx["initial_decisions"])}
        self._rec("correction_attempt" if infer else "upstream_resolution", step, ctx, mock)
        self._rec("error_analysis", analysis, ctx, mock)
        self._rec("routing", {"attempts_used": used, "routes": routes}, ctx, mock)
        self._rec("re_evaluation", {"attempt": used, "response_id": rid, "ticket_state": True, "reports": reports}, ctx,
                  mock)
        last = (self._stored("lineage_outcome", lin, fp) or [{}])[-1]
        codes = {f["error_code"] for f in self.store.get(tid)["ticket"]["findings"]}
        good = accepted or bool(last.get("ticket_correction_accepted"))
        self._rec("lineage_outcome", {
            **{k: v for k, v in last.items() if k != "input_fingerprint"}, "lineage_id": lin, "article_id": aid,
            "ticket_id": tid, "ticket_response_id": rid if accepted else last.get("ticket_response_id"),
            "ticket_correction_accepted": good, "stop_reason": stop, "attempts_used": used,
            "max_attempts": self.max_attempts, "initial_decisions": ctx["initial_decisions"], "final_units": final,
            "targeted_codes": sorted(codes) if infer else last.get("targeted_codes") or [],
            "final_decisions": {u["unit_key"]: u["final_decision"] for u in final},
            "level2_units": [u["unit_key"] for u in final if u["level2_eligible"]], "article_release": release}, ctx, mock)
        self._rec("article_release", release, ctx, mock)
        already = {p["unit_key"] for p in self._stored("level2_release", lin, fp)}
        for u in final:
            if u["level2_eligible"] and u["unit_key"] not in already:
                self._rec("level2_release", {"unit_key": u["unit_key"], "packet_id": u["packet_id"], "evaluation_id":
                                             u["evaluation_id"], "source_attempt": u["source_attempt"],
                                             "response_id": rid, "isolated_test_release": mock}, ctx, mock)

    # ------------------------------------------------------------------ Level 2 and history
    def delivered_units(self, outcome: dict, original: list[dict]) -> list[dict]:
        """Units a ticket made available to Level 2, in the form Loop 1 uses (run.corrected_level2_records). A unit that
        had passed but was held is delivered with its ORIGINAL prediction."""
        rows = [p for p in self._stored("re_evaluation", outcome["lineage_id"], outcome["input_fingerprint"])
                if p.get("ticket_state")]
        now = {unit_key(r["packet_id"]): r for r in rows[-1]["reports"]} if rows else {}
        first = {unit_key(r["packet_id"]): r for r in original}
        out, rid = [], outcome.get("ticket_response_id")
        for u in outcome["final_units"]:
            k = u["unit_key"]
            if not u["level2_eligible"]:
                continue
            if outcome["initial_decisions"].get(k) == "PASS":
                if k in first and not first[k]["enters_level2"]:
                    out.append({"unit_key": k, "report": first[k], "attempt": 0, "request_id": rid, "held_original": True})
            elif k in now:
                out.append({"unit_key": k, "report": now[k], "attempt": u["source_attempt"], "request_id": rid})
        return out

    def history(self, tid: str) -> dict:
        e = self.store.get(tid)
        t, ctx = e["ticket"], e["context"]
        rows = [r["payload"] for r in self.repo.records("nlp_response", ctx["lineage_id"])
                if r["payload"]["ticket_id"] == tid]
        given = {p["response_id"]: p["response"] for p in rows if "response" in p}
        res = {p["response_id"]: p for p in rows if p["evaluated"]}
        return {"ticket_id": tid, "article_id": t["article_id"], "processing_status": t["processing_status"],
                "attempt_count": t["attempt_count"], "max_attempts": t["max_attempts"],
                "upstream_resolution_count": t["upstream_resolution_count"], "original_prediction": t["original_prediction"],
                "current_prediction": t["current_prediction"], "responses": [
                    {"response_id": k, "response": v, "result": {a: b for a, b in (res.get(k) or {}).items()
                                                                if a != "input_fingerprint"} or None}
                    for k, v in given.items()]}
