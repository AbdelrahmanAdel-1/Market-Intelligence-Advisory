"""Direct-only evaluation pipeline: duplicates -> G1-G8 -> decision -> report + audit."""
from __future__ import annotations

import re
import time as _time
from collections import Counter, defaultdict
from datetime import datetime, timezone
from typing import Iterable, Optional

from egx_mi.nlp.evaluation_layer.article_release import article_release
from egx_mi.nlp.evaluation_layer.audit import AuditLogger
from egx_mi.nlp.evaluation_layer.contracts import (
    GuardrailEvaluationReport,
    PredictionPacket,
)
from egx_mi.nlp.evaluation_layer.contracts import GuardrailStatus as S
from egx_mi.nlp.evaluation_layer.decision import (
    UNRESOLVED_PREDICTION,
    blocking_errors,
    decide,
    enters_level2,
    max_severity,
)
from egx_mi.nlp.evaluation_layer.error_analysis import unit_key
from egx_mi.nlp.evaluation_layer.evidence import normalize_orthographic
from egx_mi.nlp.evaluation_layer.guardrails import (
    COMPANY,
    build_vector_9d,
    mention_matcher,
    parse_date,
    run_guardrails,
)

SKIPPED = (S.NOT_APPLICABLE, S.NOT_EVALUATED, S.DISABLED)
POLARITIES = ("positive", "negative", "neutral")


def _article_signature(art: dict) -> tuple:
    return (art.get("article_text"), art.get("title"), art.get("published_at"), art.get("url"),
            art.get("effective_trade_date"))


def find_article_duplicates(packets: list[PredictionPacket]) -> dict:
    """
    Repeated article occurrences in one evaluation run (one downstream decision context). Record Integration
    builds the packets of one article occurrence from one shared article record, so a later occurrence of the
    same (article_id, attempt) is a different record object. Every unit of a later occurrence is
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
        key = (str(p.article_id), p.attempt_count)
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


def find_duplicates(packets: list[PredictionPacket]) -> tuple[dict, dict]:
    """
    duplicate_of : index of a repeated integrated record (same packet_id: article, event, company, attempt)
                   within ONE article occurrence -> packet_id of the first one (duplicate event-company record).
                   Only repeats are marked; the first is evaluated. (Article occurrences: find_article_duplicates;
                   repeated identical events: Record Integration, duplicate_event.)
    cross_article: index -> earlier packet with the same story at another article_id (same normalised
                   evidence + company + event type, or same content_hash). Flag only.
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
            keys.append(("ev", normalize_orthographic(ev["evidence_text"]), str(p.company_id),
                         str(ev.get("event_type"))))
        if p.article.get("content_hash"):
            keys.append(("hash", p.article["content_hash"], str(p.company_id), str(p.event_index)))
        for k in keys:
            first = cross_seen.get(k)
            if first is None:
                cross_seen[k] = p
            elif str(first.article_id) != str(p.article_id):
                cross[i] = first.packet_id
    return dup, cross


def article_polarities(packets: list[PredictionPacket]) -> dict:
    """article_id -> set of LLM company polarities, used by G4 to decide comparability."""
    out = defaultdict(set)
    for p in packets:
        if p.record_kind == COMPANY and isinstance(p.company, dict):
            pol = p.company.get("sentiment_polarity")
            if pol in POLARITIES:          # an invalid polarity (reported by G1) does not make an article mixed
                out[str(p.article_id)].add(pol)
    return dict(out)


def article_targets(packets: list[PredictionPacket]) -> dict:
    """article_id -> number of event-company targets (G4: one target = article-level sentiment is comparable)."""
    return dict(Counter(str(p.article_id) for p in packets if p.record_kind == COMPANY))


def article_sentiment_targets(packets: list[PredictionPacket], polarities: dict, cfg: dict, ctx: dict) -> dict:
    """article_id -> the grounded targets of a mixed article, used by G4 to explain a difference from Laya. A target
    that is itself invalid, or fails G2 / G3, explains nothing."""
    out = defaultdict(list)
    for p in packets:
        aid = str(p.article_id)
        if len(polarities.get(aid) or ()) < 2 or p.record_kind != COMPANY or p.input_errors \
                or (p.company or {}).get("sentiment_polarity") not in POLARITIES:
            continue
        if any(r.errors for r in run_guardrails(p, cfg, ctx, only=("G2", "G3"))):
            continue
        out[aid].append({"packet_id": p.packet_id, "company_id": p.company_id,
                         "polarity": p.company["sentiment_polarity"],
                         "evidence": normalize_orthographic(str((p.event or {}).get("evidence_text") or ""))})
    return dict(out)


_NUMBER = re.compile(r"\d+(?:[.,]\d+)*")


def _distinctive_numbers(text: str) -> set[str]:
    """Numbers with three or more digits, without years: they identify a transaction."""
    found = {n.replace(",", "") for n in _NUMBER.findall(normalize_orthographic(text))}
    return {n for n in found if len(n.replace(".", "")) >= 3 and not re.fullmatch(r"(?:19|20)\d\d", n)}


def sentiment_conflicts(packets: list[PredictionPacket], days: int = 3) -> tuple[dict, dict]:
    """The extraction model against itself (Laya plays no part). packet_id -> the conflicting packet_ids.
    same passage    one company, two polarities, and one quote is contained in the other (same article)
    cross article   one company and event type, positive in one article and negative in another, effective dates at most
                    `days` apart, and both quotes share a distinctive number (the size of the transaction)"""
    rows = []
    for p in packets:
        pol, text = (p.company or {}).get("sentiment_polarity"), (p.event or {}).get("evidence_text")
        if p.record_kind == COMPANY and pol in POLARITIES and isinstance(text, str) and text.strip():
            rows.append((p, pol, normalize_orthographic(text), parse_date(p.article.get("effective_trade_date")),
                         _distinctive_numbers(text)))
    by_company = defaultdict(list)
    for r in rows:
        by_company[str(r[0].company_id)].append(r)
    same, cross = defaultdict(list), defaultdict(list)
    for group in by_company.values():
        for i, (p, pol, text, day, nums) in enumerate(group):
            for q, pol2, text2, day2, nums2 in group[i + 1:]:
                if pol == pol2 or p.packet_id == q.packet_id:
                    continue
                if str(p.article_id) == str(q.article_id):
                    out = same if text in text2 or text2 in text else None
                else:
                    out = cross if ({pol, pol2} == {"positive", "negative"} and nums & nums2 and day and day2
                                    and abs((day - day2).days) <= days
                                    and p.event.get("event_type") == q.event.get("event_type")) else None
                if out is not None:
                    out[p.packet_id].append(q.packet_id)
                    out[q.packet_id].append(p.packet_id)
    return dict(same), dict(cross)


def apply_article_release(packets: list[PredictionPacket], reports: list[GuardrailEvaluationReport], cfg: dict,
                          audit: AuditLogger) -> None:
    """Article-level release protection: unit decisions stay as they are, enters_level2 is withdrawn from PASS units of
    an article with an unresolved unit or finding. One article occurrence = one shared article record."""
    groups: dict[tuple, list] = {}
    for p, r in zip(packets, reports):
        groups.setdefault((id(p.article), str(p.article_id), p.attempt_count), []).append((p, r))
    for members in groups.values():
        rel = article_release([{"unit_key": unit_key(r.packet_id), "decision": r.decision.value,
                                "codes": sorted({e.code for e in r.errors}), "reason": r.decision_reason,
                                "unresolved": r.reason_type == UNRESOLVED_PREDICTION}
                               for _, r in members], members[0][0].generation, cfg, members[0][0].attempt_count)
        for _, r in members:
            r.article_release = rel
            if unit_key(r.packet_id) in rel["held_units"]:
                r.enters_level2 = False
        if rel["held_units"]:
            audit.log("article_release_held", article_id=members[0][0].article_id, **rel)


def evaluate_packets(packets: Iterable[PredictionPacket], cfg: dict, context: Optional[dict] = None,
                     audit: Optional[AuditLogger] = None) -> list[GuardrailEvaluationReport]:
    packets = list(packets)
    context = dict(context or {})
    if context.get("company_aliases") is not None:
        context["company_aliases"] = mention_matcher(context, cfg)       # built once per run
    audit = audit or AuditLogger()
    dup, cross = find_duplicates(packets)
    art_dup = find_article_duplicates(packets)
    conflicting_ids = {str(packets[i].article_id) for i, d in art_dup.items() if d["content_conflict"]}
    context["article_polarities"] = article_polarities(
        [p for i, p in enumerate(packets) if i not in art_dup])     # later occurrences never shape G4 context
    context["article_targets"] = article_targets([p for i, p in enumerate(packets) if i not in art_dup])
    context["article_sentiment_targets"] = article_sentiment_targets(
        [p for i, p in enumerate(packets) if i not in art_dup], context["article_polarities"], cfg, context)
    context["same_passage_conflict"], context["cross_article_conflict"] = sentiment_conflicts(
        [p for i, p in enumerate(packets) if i not in art_dup])
    g5 = cfg["guardrails"]["G5_financial_logic"]
    audit.log("run_start", n_packets=len(packets), config_version=cfg["config_version"],
              config_hash=cfg.get("_config_hash"), schema_profile=cfg["active_schema_profile"],
              g5_financial_logic={"enabled": g5["enabled"], "status": g5.get("status"),
                                  "executed": bool(g5["enabled"])},
              g6_calibration={"calibration": cfg["guardrails"]["G6_confidence"].get("calibration"),
                              "status": "deferred (P08)", "threshold_provisional": True})
    reports = []
    seen: dict[str, int] = {}
    for i, p in enumerate(packets):
        t0 = _time.perf_counter()
        seen[p.packet_id] = seen.get(p.packet_id, 0) + 1
        ctx = dict(context)
        ctx["duplicate_of"] = {p.packet_id: dup[i]} if i in dup and i not in art_dup else {}
        ctx["duplicate_article"] = art_dup.get(i)
        ctx["article_id_reused_with_different_content"] = (i not in art_dup and str(p.article_id) in conflicting_ids)
        ctx["cross_article_duplicates"] = {p.packet_id: cross[i]} if i in cross else {}
        ctx["audit_log_path"] = str(audit.path) if audit.path else None
        results = run_guardrails(p, cfg, ctx)
        decision, reason, reason_type = decide(results, p.attempt_count, cfg)
        all_errors = [e for r in results for e in r.errors]
        blocking = blocking_errors(results, cfg)
        by = {r.guardrail: r for r in results}
        g6, g2, g3, g4 = by.get("G6"), by.get("G2"), by.get("G3"), by.get("G4")
        raw_conf = g6.details.get("raw_confidence") if g6 else None
        evidence = []
        if p.event and isinstance(p.event.get("evidence_text"), str):
            evidence.append(p.event["evidence_text"])
        ev_summary = None
        if p.event:
            ev_summary = {k: p.event.get(k) for k in ("event_type", "event_status", "time_horizon")}
            ev_summary["impact_scope"] = (p.normalized_event or {}).get("impact_scope")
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
            event=ev_summary, diagnostics=diagnostics, guardrail_status={r.guardrail: r.status.value for r in results},
            skipped_checks=skipped, processing_ms=round((_time.perf_counter() - t0) * 1000, 3),
            evaluation_id=f"{audit.run_id}-{i + 1:06d}", packet_occurrence=seen[p.packet_id],
            confidence_scope=(p.article_confidence or {}).get("scope") if p.event is not None else None,
            confidence_source=(p.article_confidence or {}).get("source") if p.event is not None else None,
            intensity_transform=p.intensity_transform,
        )
        reports.append(rep)
        audit.log("packet_evaluated", evaluation_id=rep.evaluation_id, packet_id=p.packet_id,
                  packet_occurrence=rep.packet_occurrence, article_id=p.article_id,
                  record_kind=p.record_kind, company_id=p.company_id,
                  canonical_company_id=rep.canonical_company_id, event_index=p.event_index,
                  event_type=(p.event or {}).get("event_type") if isinstance(p.event, dict) else None,
                  input_provenance=p.versions.get("input_provenance"), attempt_count=p.attempt_count,
                  raw_event=p.event, raw_company=p.raw_company if p.raw_company is not None else p.company,
                  normalized_company=p.company, normalized_event=p.normalized_event,
                  article_confidence=p.article_confidence, intensity_transform=p.intensity_transform,
                  integration_flags=p.article.get("integration_flags") or [],
                  guardrails={r.guardrail: {"status": r.status.value, "mandatory": r.mandatory,
                                            "flags": r.flags, "details": r.details} for r in results},
                  skipped_checks=skipped,
                  errors=[{"code": e.code, "class": e.error_class, "guardrail": e.guardrail, "field": e.field,
                           "correctable": e.correctable} for e in all_errors],
                  flags=rep.conflict_flags, decision=decision.value, reason=reason, reason_type=reason_type,
                  versions=rep.versions, processing_ms=rep.processing_ms)
    apply_article_release(packets, reports, cfg, audit)
    audit.log("run_end", n_reports=len(reports),
              decisions={d: sum(r.decision.value == d for r in reports) for d in ("PASS", "REVIEW", "REJECT")})
    return reports
