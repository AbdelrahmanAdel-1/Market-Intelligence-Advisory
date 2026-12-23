"""One shared pipeline for Direct and Indirect news: duplicates -> G1-G8 -> decision -> report + audit."""
from __future__ import annotations

import time as _time
from collections import defaultdict
from datetime import datetime, timezone
from typing import Iterable, Optional

from egx_mi.nlp.evaluation_layer.audit import AuditLogger
from egx_mi.nlp.evaluation_layer.contracts import (GuardrailEvaluationReport, GuardrailStatus as S,
                                                   PredictionPacket)
from egx_mi.nlp.evaluation_layer.decision import blocking_errors, decide, enters_level2, max_severity
from egx_mi.nlp.evaluation_layer.evidence import normalize_orthographic
from egx_mi.nlp.evaluation_layer.guardrails import COMPANY, SCOPE, build_vector_9d, run_guardrails

SKIPPED = (S.NOT_APPLICABLE, S.NOT_EVALUATED, S.DISABLED)


def _target(p: PredictionPacket) -> str:
    if p.record_kind == SCOPE:
        return f"scope:{(p.upstream or {}).get('scope')}"
    return str(p.company_id)


def _article_signature(art: dict) -> tuple:
    return (art.get("article_text"), art.get("title"), art.get("published_at"), art.get("url"),
            art.get("effective_trade_date"))


def find_article_duplicates(packets: list[PredictionPacket]) -> dict:
    """
    Repeated article occurrences in one evaluation run (one downstream decision context). Record Integration
    builds the packets of one article occurrence from one shared article record, so a later occurrence of the
    same (article_id, news_origin, attempt) is a different record object. Every unit of a later occurrence is
    marked (the first occurrence is evaluated normally); content_conflict says whether its article content
    differs from the first occurrence. Events, companies and units of ONE occurrence are never duplicates of
    each other here, and separate runs never share this context.
    index -> {"occurrence": n (2, 3, ...), "first_packet_id", "content_conflict"}
    """
    first: dict[tuple, tuple] = {}
    occ_of: dict[tuple, dict] = {}
    out = {}
    for i, p in enumerate(packets):
        if not isinstance(p.article, dict) or str(p.article_id) in ("", "<missing>", "None"):
            continue
        key = (str(p.article_id), p.news_origin, p.attempt_count)
        if key not in first:
            first[key] = (id(p.article), p.packet_id, _article_signature(p.article))
            occ_of[key] = {id(p.article): 1}
            continue
        oid, fpid, sig = first[key]
        if id(p.article) == oid:
            continue
        n = occ_of[key].setdefault(id(p.article), len(occ_of[key]) + 1)
        out[i] = {"occurrence": n, "first_packet_id": fpid,
                  "content_conflict": _article_signature(p.article) != sig}
    return out


def find_duplicates(packets: list[PredictionPacket]) -> tuple[dict, dict, dict]:
    """
    duplicate_of : index of a repeated integrated record (same packet_id: article, origin, event, target,
                   attempt) within ONE article occurrence -> packet_id of the first one. Only repeats are
                   marked; the first is evaluated. (Repeated article occurrences: find_article_duplicates.)
    cross_article: index -> earlier packet with the same story at another article_id (same normalised
                   evidence + target + event type, or same content_hash). Flag only.
    both_origins : index -> origins of an article processed through BOTH the Direct and Indirect paths.
                   Flag only: distinct events of one article are never merged or removed.
    Company-independent (scope-level) events use the scope as target, so no Company ID is needed.
    """
    seen, dup, cross_seen, cross = {}, {}, {}, {}
    origins = defaultdict(set)
    for p in packets:
        if p.news_origin:
            origins[str(p.article_id)].add(p.news_origin)
    for i, p in enumerate(packets):
        if p.packet_id in seen:
            dup[i] = p.packet_id
        else:
            seen[p.packet_id] = i
        ev = p.event or {}
        keys = []
        if isinstance(ev.get("evidence_text"), str) and ev["evidence_text"].strip():
            keys.append(("ev", normalize_orthographic(ev["evidence_text"]), _target(p), str(ev.get("event_type"))))
        if p.article.get("content_hash"):
            keys.append(("hash", p.article["content_hash"], _target(p), str(p.event_index)))
        for k in keys:
            first = cross_seen.get(k)
            if first is None:
                cross_seen[k] = p
            elif str(first.article_id) != str(p.article_id):
                cross[i] = first.packet_id
    both = {i: sorted(origins[str(p.article_id)]) for i, p in enumerate(packets)
            if len(origins[str(p.article_id)]) > 1}
    return dup, cross, both


def article_polarities(packets: list[PredictionPacket]) -> dict:
    """(article_id, origin) -> set of LLM company polarities, used by G4 to decide comparability."""
    out = defaultdict(set)
    for p in packets:
        if p.record_kind == COMPANY and isinstance(p.company, dict):
            pol = p.company.get("sentiment_polarity")
            if isinstance(pol, str):
                out[(str(p.article_id), p.news_origin)].add(pol)
    return dict(out)


def evaluate_packets(packets: Iterable[PredictionPacket], cfg: dict, context: Optional[dict] = None,
                     audit: Optional[AuditLogger] = None) -> list[GuardrailEvaluationReport]:
    packets = list(packets)
    context = dict(context or {})
    audit = audit or AuditLogger()
    dup, cross, both = find_duplicates(packets)
    art_dup = find_article_duplicates(packets)
    conflicting_ids = {str(packets[i].article_id) for i, d in art_dup.items() if d["content_conflict"]}
    context["article_polarities"] = article_polarities(
        [p for i, p in enumerate(packets) if i not in art_dup])     # later occurrences never shape G4 context
    g5 = cfg["guardrails"]["G5_financial_logic"]
    audit.log("run_start", n_packets=len(packets), config_version=cfg["config_version"],
              config_hash=cfg.get("_config_hash"), schema_profile=cfg["active_schema_profile"],
              g5_financial_logic={"enabled": g5["enabled"], "status": g5.get("status"),
                                  "executed": bool(g5["enabled"])},
              g6_calibration={"calibration": cfg["guardrails"]["G6_confidence"].get("calibration"),
                              "status": "deferred (P08)", "threshold_provisional": True})
    reports = []
    for i, p in enumerate(packets):
        t0 = _time.perf_counter()
        ctx = dict(context)
        ctx["duplicate_of"] = {p.packet_id: dup[i]} if i in dup and i not in art_dup else {}
        ctx["duplicate_article"] = art_dup.get(i)
        ctx["article_id_reused_with_different_content"] = (i not in art_dup and str(p.article_id) in conflicting_ids)
        ctx["cross_article_duplicates"] = {p.packet_id: cross[i]} if i in cross else {}
        ctx["audit_log_path"] = str(audit.path) if audit.path else None
        results = run_guardrails(p, cfg, ctx)
        if i in both:
            g7 = next(r for r in results if r.guardrail == "G7")
            if g7.status not in SKIPPED:
                g7.flags.append("processed_in_both_origins")
                g7.details["origins_of_article"] = both[i]
                if g7.status == S.PASS:
                    g7.status = S.FLAG
        decision, reason, reason_type = decide(results, p.attempt_count, cfg)
        all_errors = [e for r in results for e in r.errors]
        blocking = blocking_errors(results, cfg)
        by = {r.guardrail: r for r in results}
        g6, g2, g3, g4 = by.get("G6"), by.get("G2"), by.get("G3"), by.get("G4")
        raw_conf = g6.details.get("raw_confidence") if g6 else None
        evidence = []
        if p.event and isinstance(p.event.get("evidence_text"), str):
            evidence.append(p.event["evidence_text"])
        target_type = {COMPANY: "company", SCOPE: "scope"}.get(p.record_kind)
        scope = (p.upstream or {}).get("scope") if p.news_origin == "indirect" else (
            "firm_level" if p.record_kind == COMPANY else None)
        ev_summary = None
        if p.event:
            ev_summary = {k: p.event.get(k) for k in ("event_type", "event_status", "time_horizon")}
            ev_summary["evidence_match_level"] = g3.details.get("match_level") if g3 else None
        diagnostics = {
            "llm_confidence": g6.details.get("llm_confidence") if g6 else None,
            "laya": (g4.details.get("laya") if g4 else None),
            "llm_laya_comparison": g4.details.get("llm_laya_comparison") if g4 else None,
        }
        skipped = [{"guardrail": r.guardrail, "status": r.status.value,
                    "reason": r.details.get("reason") or r.details.get("status")}
                   for r in results if r.status in SKIPPED]
        if g2 is not None and isinstance(g2.details.get("checks"), dict):
            for name, st in g2.details["checks"].items():
                if isinstance(st, str) and (st.startswith("not_applicable") or st.startswith("not_evaluated")):
                    skipped.append({"guardrail": "G2", "check": name, "status": st.split(":")[0], "reason": st})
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
            news_origin=p.news_origin, target_type=target_type, financial_scope=scope, upstream=p.upstream,
            event=ev_summary, diagnostics=diagnostics, guardrail_status={r.guardrail: r.status.value for r in results},
            skipped_checks=skipped, processing_ms=round((_time.perf_counter() - t0) * 1000, 3),
        )
        reports.append(rep)
        audit.log("packet_evaluated", packet_id=p.packet_id, article_id=p.article_id, news_origin=p.news_origin,
                  record_kind=p.record_kind, target_type=target_type, company_id=p.company_id,
                  canonical_company_id=rep.canonical_company_id, financial_scope=scope, event_index=p.event_index,
                  upstream=p.upstream, attempt_count=p.attempt_count,
                  raw_event=p.event, raw_company=p.company, normalized_event=p.normalized_event,
                  integration_flags=p.article.get("integration_flags") or [],
                  guardrails={r.guardrail: {"status": r.status.value, "mandatory": r.mandatory,
                                            "flags": r.flags, "details": r.details} for r in results},
                  skipped_checks=skipped,
                  errors=[{"code": e.code, "class": e.error_class, "guardrail": e.guardrail, "field": e.field,
                           "correctable": e.correctable} for e in all_errors],
                  flags=rep.conflict_flags, decision=decision.value, reason=reason, reason_type=reason_type,
                  versions=rep.versions, processing_ms=rep.processing_ms)
    audit.log("run_end", n_reports=len(reports),
              decisions={d: sum(r.decision.value == d for r in reports) for d in ("PASS", "REVIEW", "REJECT")})
    return reports
