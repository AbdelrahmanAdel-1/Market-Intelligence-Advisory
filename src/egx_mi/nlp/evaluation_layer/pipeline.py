"""Evaluate Prediction Packets: duplicates -> guardrails G1-G8 -> decision -> report + audit."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Iterable, Optional

from egx_mi.nlp.evaluation_layer.audit import AuditLogger
from egx_mi.nlp.evaluation_layer.contracts import GuardrailEvaluationReport, PredictionPacket
from egx_mi.nlp.evaluation_layer.decision import blocking_errors, decide, enters_level2, max_severity
from egx_mi.nlp.evaluation_layer.guardrails import build_vector_9d, collapse_ws, run_guardrails


def find_duplicates(packets: list[PredictionPacket]) -> tuple[dict, dict]:
    """
    duplicate_of: packet_id of a repeated packet -> the first one (same article, event,
                  company and attempt). Only the repeats are marked, the first is evaluated.
    cross_article: packet_id -> earlier packet with the same story at another article_id
                  (same evidence + company + event type, or the same content_hash). Flag only.
    Keys are positional (index) because repeated packets share a packet_id.
    """
    seen, dup, cross_seen, cross = {}, {}, {}, {}
    for i, p in enumerate(packets):
        if p.packet_id in seen:
            dup[i] = p.packet_id
        else:
            seen[p.packet_id] = i
        ev = p.event or {}
        keys = []
        if isinstance(ev.get("evidence_text"), str) and ev["evidence_text"].strip():
            keys.append(("ev", collapse_ws(ev["evidence_text"]), str(p.company_id), str(ev.get("event_type"))))
        if p.article.get("content_hash"):
            keys.append(("hash", p.article["content_hash"], str(p.company_id), str(p.event_index)))
        for k in keys:
            first = cross_seen.get(k)
            if first is None:
                cross_seen[k] = p
            elif str(first.article_id) != str(p.article_id):
                cross[i] = first.packet_id
    return dup, cross


def evaluate_packets(packets: Iterable[PredictionPacket], cfg: dict, context: Optional[dict] = None,
                     audit: Optional[AuditLogger] = None) -> list[GuardrailEvaluationReport]:
    packets = list(packets)
    context = dict(context or {})
    audit = audit or AuditLogger()
    dup, cross = find_duplicates(packets)
    audit.log("run_start", n_packets=len(packets), config_version=cfg["config_version"],
              config_hash=cfg.get("_config_hash"), schema_profile=cfg["active_schema_profile"])
    reports = []
    for i, p in enumerate(packets):
        ctx = dict(context)
        ctx["duplicate_of"] = {p.packet_id: dup[i]} if i in dup else {}
        ctx["cross_article_duplicates"] = {p.packet_id: cross[i]} if i in cross else {}
        ctx["audit_log_path"] = str(audit.path) if audit.path else None
        results = run_guardrails(p, cfg, ctx)
        decision, reason, reason_type = decide(results, p.attempt_count, cfg)
        all_errors = [e for r in results for e in r.errors]
        blocking = blocking_errors(results, cfg)
        g6 = next((r for r in results if r.guardrail == "G6"), None)
        raw_conf = g6.details.get("raw_confidence") if g6 else None
        evidence = []
        if p.event and isinstance(p.event.get("evidence_text"), str):
            evidence.append(p.event["evidence_text"])
        g2 = next((r for r in results if r.guardrail == "G2"), None)
        track = {"event_company": "direct", "indirect_relevance": "indirect"}.get(p.record_kind, "sentiment_only")
        ind = None
        if p.indirect is not None:
            ind = {k: p.indirect.get(k) for k in ("relevance_score", "scope", "architecture_id", "p7_applied",
                                                   "review_triggered") if k in p.indirect}
        rep = GuardrailEvaluationReport(
            packet_id=p.packet_id, article_id=p.article_id, company_id=p.company_id, event_index=p.event_index,
            record_kind=p.record_kind, results=results, errors=all_errors,
            severity=max_severity(blocking or all_errors),
            affected_fields=sorted({e.field for e in all_errors if e.field}),
            evidence=evidence, raw_confidence=raw_conf,
            calibrated_confidence=g6.details.get("calibrated_confidence") if g6 else None,
            confidence_is_calibrated=bool(g6.details.get("calibrated")) if g6 else False,
            correctable=(all(e.correctable for e in blocking) if blocking else None),
            attempt_count=p.attempt_count, recommended_status=decision, decision=decision,
            decision_reason=reason, reason_type=reason_type, enters_level2=enters_level2(decision, cfg),
            conflict_flags=sorted({f for r in results for f in r.flags}),
            vector_9d=build_vector_9d(p, cfg), versions={**p.versions, "schema_profile": cfg["active_schema_profile"]},
            config_version=cfg["config_version"], config_hash=cfg.get("_config_hash", ""),
            evaluated_at=datetime.now(timezone.utc).isoformat(),
            canonical_company_id=(g2.details.get("canonical_company_id") if g2 else None),
            news_track=track, indirect_output=ind,
        )
        reports.append(rep)
        audit.log("packet_evaluated", packet_id=p.packet_id, article_id=p.article_id, company_id=p.company_id,
                  record_kind=p.record_kind, attempt_count=p.attempt_count,
                  guardrails={r.guardrail: r.status.value for r in results},
                  errors=[{"code": e.code, "class": e.error_class, "guardrail": e.guardrail,
                           "correctable": e.correctable} for e in all_errors],
                  flags=rep.conflict_flags, decision=decision.value, reason=reason, reason_type=reason_type,
                  versions=rep.versions)
    audit.log("run_end", n_reports=len(reports),
              decisions={d: sum(r.decision.value == d for r in reports) for d in ("PASS", "REVIEW", "REJECT")})
    return reports
