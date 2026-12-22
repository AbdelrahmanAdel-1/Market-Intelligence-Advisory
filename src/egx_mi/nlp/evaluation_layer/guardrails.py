"""
Guardrails G1-G8 (EGX Insight architecture, Figure 3).

A - Structural & Data      G1 schema/output, G2 target grounding, G7 timestamps & duplicates
B - Semantic & Financial   G3 evidence grounding, G4 independent signals (flag only),
                           G5 financial logic
C - Reliability            G6 confidence threshold (provisional, uncalibrated)
D - Monitoring             G8 logging (not a correctness test)

Each guardrail is a pure function (packet, cfg, ctx) -> GuardrailResult. None of them
changes the prediction: there is no cross-model correction between Laya and Qwen.
A check whose input is missing returns NOT_EVALUATED, never PASS.

Record kinds: "event_company" (Direct news, 9D packet), "article_sentiment" (Laya only) and
"indirect_relevance" (Indirect news: relevance_score 0-5 + scope from the frozen Phase-4
architecture). Which guardrails apply, and whether they are mandatory, per record kind is set in
config `guardrail_applicability`; "not_applicable" there is never evaluated and never blocks.
"""
from __future__ import annotations

import math
import re
import unicodedata
from datetime import date, datetime, time, timedelta
from typing import Any, Callable, Optional
from zoneinfo import ZoneInfo

from egx_mi.nlp.entity_linking import normalize as normalize_arabic
from egx_mi.nlp.evaluation_layer.config import active_profile
from egx_mi.nlp.evaluation_layer.contracts import ErrorItem, GuardrailResult, GuardrailStatus as S
from egx_mi.nlp.evaluation_layer.financial_logic import CONTRADICTION, HARD, NOT_APPLICABLE, \
    evaluate_financial_logic

LAYA_PROB_FIELDS = ("sentiment_positive_probability", "sentiment_negative_probability",
                    "sentiment_neutral_probability")
LAYA_LABELS = ("positive", "negative", "neutral")
_ARABIC_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩٫", "0123456789.")


# ----------------------------------------------------------------------------- helpers
def is_finite_number(x: Any) -> bool:
    """True for int/float that is finite. bool is rejected (True is not 1.0 here)."""
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


def in_unit_interval(x: Any) -> bool:
    return is_finite_number(x) and 0.0 <= float(x) <= 1.0


def collapse_ws(text: str) -> str:
    return re.sub(r"\s+", " ", unicodedata.normalize("NFC", text or "")).strip()


def _gcfg(cfg: dict, key: str) -> dict:
    return cfg["guardrails"][key]


INDIRECT = "indirect_relevance"


def _result(name: str, cfg_key: str, cfg: dict, errors: list[ErrorItem], flags: Optional[list[str]] = None,
            details: Optional[dict] = None, status: Optional[S] = None) -> GuardrailResult:
    for e in errors:
        e.guardrail = e.guardrail or name
    if status is None:
        status = S.FAIL if errors else (S.FLAG if flags else S.PASS)
    return GuardrailResult(name, status, _gcfg(cfg, cfg_key)["mandatory"], errors, flags or [], details or {})


def _err(code, cls, fld, msg, sev="major", correctable=True, evidence=None) -> ErrorItem:
    return ErrorItem(code, cls, fld, msg, sev, correctable, evidence)


def laya_label(laya: dict) -> Optional[str]:
    probs = [laya.get(f) for f in LAYA_PROB_FIELDS]
    if not all(in_unit_interval(p) for p in probs):
        return None
    return LAYA_LABELS[max(range(3), key=lambda i: probs[i])]


def _check_laya(laya: dict, tol: float) -> list[ErrorItem]:
    errs = []
    probs = []
    for f in LAYA_PROB_FIELDS:
        v = laya.get(f)
        if f not in laya or v is None:
            errs.append(_err("missing_probability", "E1", f, f"{f} is missing", "critical"))
        elif not in_unit_interval(v):
            errs.append(_err("invalid_probability", "E1", f, f"{f}={v!r} is not a finite number in [0, 1]",
                             "critical"))
        else:
            probs.append(float(v))
    if len(probs) == 3 and abs(sum(probs) - 1.0) > tol:
        errs.append(_err("probabilities_do_not_sum_to_one", "E1", "sentiment_*_probability",
                         f"probabilities sum to {sum(probs):.4f}, tolerance {tol}"))
    pred = laya.get("predicted_sentiment")
    if pred is not None and pred not in LAYA_LABELS:
        errs.append(_err("invalid_label", "E1", "predicted_sentiment", f"predicted_sentiment={pred!r}"))
    elif pred is not None and len(probs) == 3 and pred != laya_label(laya):
        errs.append(_err("label_probability_mismatch", "E1", "predicted_sentiment",
                         f"predicted_sentiment={pred} but the highest probability is {laya_label(laya)}"))
    status = laya.get("processing_status")
    if status is not None and status != "success":
        errs.append(_err("laya_not_successful", "E1", "processing_status", f"processing_status={status!r}",
                         "critical"))
    return errs


def _check_indirect(rec: dict, cfg: dict) -> list[ErrorItem]:
    """Indirect-news record (Phase-4 frozen relevance + scope). Validates, never repairs."""
    ip = cfg.get("indirect_profile") or {}
    errs = []
    score, scope = rec.get("relevance_score"), rec.get("scope")
    if score is None:
        errs.append(_err("missing_required_field", "E1", "relevance_score", "relevance_score is missing", "critical"))
    elif not (isinstance(score, int) and not isinstance(score, bool)) or score not in (ip.get("relevance_scores") or range(6)):
        errs.append(_err("invalid_range", "E1", "relevance_score",
                         f"relevance_score={score!r} is not an integer in {ip.get('relevance_scores')}", "critical"))
    if scope is None:
        errs.append(_err("missing_required_field", "E1", "scope", "scope is missing", "critical"))
    elif scope not in (ip.get("scopes") or []):
        errs.append(_err("invalid_category", "E1", "scope", f"scope={scope!r}"))
    arch = rec.get("architecture_id")
    allowed = ip.get("architectures") or []
    if arch is not None and allowed and arch not in allowed:
        errs.append(_err("unknown_architecture", "E1", "architecture_id",
                         f"architecture_id={arch!r} is not one of the frozen configurations {allowed}"))
    p7 = ip.get("p7") or {}
    if rec.get("p7_applied") and isinstance(score, int) and score <= p7.get("max_score_for_none", 1) \
            and scope in (p7.get("scopes_forced_to_none") or []):
        errs.append(_err("p7_postcondition_violated", "E1", "scope",
                         f"record says P7 was applied but score {score} kept scope {scope}"))
    return errs


def build_vector_9d(packet, cfg: dict) -> Optional[dict]:
    """D1-D9 as carried by the packet. Invalid values are kept as None, never repaired."""
    if packet.record_kind == INDIRECT:
        return None
    prof = active_profile(cfg)
    ev, comp, laya = packet.event or {}, packet.company or {}, packet.laya or {}
    pol = comp.get("sentiment_polarity")
    raw_int = comp.get("sentiment_intensity")
    if prof["sentiment_intensity_kind"] == "numeric":
        d2 = float(raw_int) if in_unit_interval(raw_int) else None
    else:
        d2 = (prof.get("intensity_numeric_map") or {}).get(raw_int) if isinstance(raw_int, str) else None
    conf = ev.get("confidence")
    return {
        "D1_sentiment_polarity": pol if pol in prof["sentiment_polarities"] else None,
        "D2_sentiment_intensity": d2,
        "D2_sentiment_intensity_label": raw_int if isinstance(raw_int, str) else None,
        "D3_event_type": ev.get("event_type") if ev.get("event_type") in prof["event_types"] else None,
        "D4_impact_subject": ev.get("impact_subject") if isinstance(ev.get("impact_subject"), list) else None,
        "D5_time_horizon": ev.get("time_horizon") if ev.get("time_horizon") in prof["time_horizons"] else None,
        "D6_confidence": float(conf) if in_unit_interval(conf) else None,
        "D7_positive_probability": float(laya[LAYA_PROB_FIELDS[0]]) if in_unit_interval(laya.get(LAYA_PROB_FIELDS[0])) else None,
        "D8_negative_probability": float(laya[LAYA_PROB_FIELDS[1]]) if in_unit_interval(laya.get(LAYA_PROB_FIELDS[1])) else None,
        "D9_neutral_probability": float(laya[LAYA_PROB_FIELDS[2]]) if in_unit_interval(laya.get(LAYA_PROB_FIELDS[2])) else None,
    }


# ----------------------------------------------------------------------------- G1
def g1_schema(packet, cfg: dict, ctx: dict) -> GuardrailResult:
    prof = active_profile(cfg)
    tol = _gcfg(cfg, "G1_schema")["probability_sum_tolerance"]
    errs = [e for e in packet.input_errors if e.guardrail in (None, "G1")]
    if packet.laya is not None:
        errs += _check_laya(packet.laya, tol)
    if packet.record_kind == INDIRECT:
        return _result("G1", "G1_schema", cfg, errs + _check_indirect(packet.indirect or {}, cfg))
    if packet.record_kind == "article_sentiment":
        if packet.laya is None and not errs:
            errs.append(_err("missing_laya_record", "E1", "laya", "sentiment packet has no Laya record", "critical"))
        return _result("G1", "G1_schema", cfg, errs)
    nts = prof.get("news_types")
    if packet.news_type is not None and nts and packet.news_type not in nts:
        errs.append(_err("invalid_category", "E1", "news_type", f"news_type={packet.news_type!r}"))
    ev = packet.event
    if ev is None:
        return _result("G1", "G1_schema", cfg, errs)
    for f in prof["required_event_fields"]:
        if f not in ev or ev[f] is None:
            errs.append(_err("missing_required_field", "E1", f, f"event field '{f}' is missing", "critical"))

    def enum(fld, allowed):
        if allowed and fld in ev and ev[fld] is not None and ev[fld] not in allowed:
            errs.append(_err("invalid_category", "E1", fld, f"{fld}={ev[fld]!r} is not an allowed value"))
    enum("event_type", prof["event_types"])
    enum("event_status", prof.get("event_statuses"))
    enum("time_horizon", prof["time_horizons"])
    enum("impact_scope", prof.get("impact_scopes"))
    for fld in ("evidence_text", "event_description"):
        if fld in ev and ev[fld] is not None and (not isinstance(ev[fld], str) or not ev[fld].strip()):
            errs.append(_err("invalid_type", "E1", fld, f"{fld} must be a non-empty string"))
    if "confidence" in ev and ev["confidence"] is not None and not in_unit_interval(ev["confidence"]):
        errs.append(_err("invalid_range", "E1", "confidence",
                         f"confidence={ev['confidence']!r} is not a finite number in [0, 1]", "critical"))
    if "impact_subject" in ev and ev["impact_subject"] is not None:
        subj = ev["impact_subject"]
        allowed = prof.get("impact_subjects")
        if not isinstance(subj, list) or not all(isinstance(s, str) and re.fullmatch(r"[a-z][a-z0-9_]*", s)
                                                  for s in subj):
            errs.append(_err("invalid_type", "E1", "impact_subject", "impact_subject must be a list of snake_case codes"))
        else:
            if len(set(subj)) != len(subj):
                errs.append(_err("duplicate_values", "E1", "impact_subject", "impact_subject has repeated codes", "minor"))
            if allowed:
                bad = [s for s in subj if s not in allowed]
                if bad:
                    errs.append(_err("invalid_category", "E1", "impact_subject", f"unknown codes {bad}"))
    comps = ev.get("affected_companies")
    if isinstance(comps, list):
        ids = [c.get("company_id") for c in comps if isinstance(c, dict)]
        dup = sorted({str(i) for i in ids if ids.count(i) > 1})
        if dup and packet.company_id is not None and str(packet.company_id) in dup:
            errs.append(_err("duplicate_company_in_event", "E1", "affected_companies.company_id",
                             f"company {packet.company_id} listed more than once in the event"))
    comp = packet.company
    if comp is None:
        if ev.get("event_type") not in (prof.get("empty_companies_allowed_for") or []) \
                and "affected_companies" in ev:
            errs.append(_err("missing_affected_companies", "E1", "affected_companies",
                             "event has no affected company", "critical"))
        return _result("G1", "G1_schema", cfg, errs)
    if "_raw" in comp:
        errs.append(_err("company_not_object", "E1", "affected_companies", "affected company must be an object",
                         "critical"))
        return _result("G1", "G1_schema", cfg, errs)
    for f in prof["required_company_fields"]:
        if f not in comp or comp[f] is None:
            errs.append(_err("missing_required_field", "E1", f, f"company field '{f}' is missing", "critical"))
    if comp.get("company_id") is not None and (not isinstance(comp["company_id"], str) or not comp["company_id"].strip()):
        errs.append(_err("invalid_type", "E1", "company_id", "company_id must be a non-empty string", "critical"))
    pol = comp.get("sentiment_polarity")
    if pol is not None and pol not in prof["sentiment_polarities"]:
        errs.append(_err("invalid_category", "E1", "sentiment_polarity", f"sentiment_polarity={pol!r}"))
    rel = prof.get("relations")
    if rel and comp.get("relation") is not None and comp["relation"] not in rel:
        errs.append(_err("invalid_category", "E1", "relation", f"relation={comp['relation']!r}"))
    inten = comp.get("sentiment_intensity")
    if inten is not None:
        if prof["sentiment_intensity_kind"] == "categorical":
            if inten not in prof["sentiment_intensities"]:
                errs.append(_err("invalid_category", "E1", "sentiment_intensity", f"sentiment_intensity={inten!r}"))
            elif pol in prof["sentiment_polarities"]:
                neutral_val = prof.get("neutral_intensity")
                if (pol == "neutral") != (inten == neutral_val):
                    errs.append(_err("polarity_intensity_mismatch", "E1", "sentiment_intensity",
                                     f"polarity {pol} with intensity {inten}: neutral must pair with {neutral_val}"))
        else:
            if not in_unit_interval(inten):
                errs.append(_err("invalid_range", "E1", "sentiment_intensity",
                                 f"sentiment_intensity={inten!r} is not a finite number in [0, 1]"))
            elif pol == "neutral" and float(inten) != 0.0:
                errs.append(_err("polarity_intensity_mismatch", "E1", "sentiment_intensity",
                                 "neutral polarity requires intensity 0.0"))
            elif pol in ("positive", "negative") and float(inten) == 0.0:
                errs.append(_err("polarity_intensity_mismatch", "E1", "sentiment_intensity",
                                 "directional polarity requires intensity above 0.0"))
    return _result("G1", "G1_schema", cfg, errs)


# ----------------------------------------------------------------------------- G2
def g2_target_grounding(packet, cfg: dict, ctx: dict) -> GuardrailResult:
    if packet.record_kind != "event_company" or packet.company is None or "_raw" in (packet.company or {}):
        return _result("G2", "G2_target_grounding", cfg, [], status=S.NOT_APPLICABLE)
    cid = packet.company.get("company_id")
    if not isinstance(cid, str) or not cid.strip():
        return _result("G2", "G2_target_grounding", cfg, [], status=S.NOT_EVALUATED,
                       details={"reason": "company_id invalid; reported by G1"})
    errs, flags, details = [], [], {}
    cands = [str(c) for c in packet.article.get("candidate_company_ids") or []]
    resolver = ctx.get("company_resolver")
    canon = cid
    if resolver is not None:
        pub = parse_timestamp(packet.article.get("published_at"), "Africa/Cairo")
        as_of = pub.date() if pub else parse_date(packet.article.get("published_at"))
        res = resolver.resolve(cid, as_of)
        details["company_resolution"] = res.to_dict()
        if res.status == "resolved":
            canon = res.canonical_id
            if canon != cid:
                flags.append("company_id_not_canonical")
        else:
            canon = None
            errs.append(_err(f"company_id_{res.status}", "E2", "company_id",
                             f"{cid} could not be resolved to one canonical company ({res.status}"
                             + (f": {res.candidates}" if res.candidates else "") + ")"))
        cand_canon = []
        for c in cands:
            r = resolver.resolve(c, as_of)
            cand_canon.append(r.canonical_id if r.status == "resolved" else c)
        details["canonical_candidates"] = cand_canon
    else:
        cand_canon = cands
    # Reported only when a resolver established it; without one the raw ID is compared but not certified.
    details["canonical_company_id"] = canon if resolver is not None else None
    if cands:
        if canon is not None and canon not in cand_canon:
            errs.append(_err("company_not_in_candidates", "E2", "company_id",
                             f"{cid} is not among the supplied company_ids {cands}"))
    else:
        details["candidates"] = "none supplied"
    master = ctx.get("company_master")
    if master is not None and canon is not None and canon not in master and cid not in master:
        errs.append(_err("unknown_company_id", "E2", "company_id", f"{cid} is not in the company master"))
    aliases = ctx.get("company_aliases")
    if aliases is not None and _gcfg(cfg, "G2_target_grounding").get("require_alias_in_text"):
        names = aliases.get(cid) or (aliases.get(canon) if canon else None)
        if not names:
            details["alias_check"] = "no aliases known for this company"
        else:
            text = normalize_arabic(packet.article.get("article_text") or "")
            if not any(n and n in text for n in names):
                errs.append(_err("company_not_mentioned", "E2", "company_id",
                                 f"no known name or ticker of {cid} appears in the article"))
    if not cands and master is None and aliases is None and resolver is None:
        return _result("G2", "G2_target_grounding", cfg, [], status=S.NOT_EVALUATED,
                       details={"reason": "no candidates, company master, resolver or aliases supplied"})
    return _result("G2", "G2_target_grounding", cfg, errs, flags, details)


# ----------------------------------------------------------------------------- G3
def g3_evidence_grounding(packet, cfg: dict, ctx: dict) -> GuardrailResult:
    if packet.record_kind != "event_company" or packet.event is None:
        return _result("G3", "G3_evidence_grounding", cfg, [], status=S.NOT_APPLICABLE)
    gc = _gcfg(cfg, "G3_evidence_grounding")
    ev_text = packet.event.get("evidence_text")
    if not isinstance(ev_text, str) or not ev_text.strip():
        return _result("G3", "G3_evidence_grounding", cfg,
                       [_err("missing_evidence", "E3", "evidence_text", "no evidence text", "major")])
    art = packet.article.get("article_text") or ""
    if not art.strip():
        return _result("G3", "G3_evidence_grounding", cfg, [], status=S.NOT_EVALUATED,
                       details={"reason": "article text not supplied"})
    errs = []
    if len(ev_text.strip()) < gc["min_evidence_chars"]:
        errs.append(_err("evidence_too_short", "E3", "evidence_text",
                         f"evidence has {len(ev_text.strip())} characters (< {gc['min_evidence_chars']})",
                         "minor", evidence=ev_text))
    found = (ev_text in art) if gc["match_mode"] == "exact" else (collapse_ws(ev_text) in collapse_ws(art))
    if not found:
        errs.append(_err("evidence_not_in_article", "E3", "evidence_text",
                         "evidence text is not a verbatim passage of the article", evidence=ev_text[:300]))
    return _result("G3", "G3_evidence_grounding", cfg, errs, details={"match_mode": gc["match_mode"]})


# ----------------------------------------------------------------------------- G4
def g4_independent_signals(packet, cfg: dict, ctx: dict) -> GuardrailResult:
    """Compare Laya (article-level) and Qwen (company-level) directions. Records, never resolves."""
    gc = _gcfg(cfg, "G4_independent_signals")
    if packet.record_kind != "event_company" or packet.company is None:
        return _result("G4", "G4_independent_signals", cfg, [], status=S.NOT_APPLICABLE)
    if packet.laya is None:
        return _result("G4", "G4_independent_signals", cfg, [], status=S.NOT_EVALUATED,
                       details={"reason": "no Laya output for this article"})
    lay, qw = laya_label(packet.laya), packet.company.get("sentiment_polarity")
    if lay is None or qw not in LAYA_LABELS:
        return _result("G4", "G4_independent_signals", cfg, [], status=S.NOT_EVALUATED,
                       details={"reason": "one of the two signals is invalid; see G1"})
    flags, errs = [], []
    if {lay, qw} == {"positive", "negative"}:
        flags.append("laya_qwen_opposite_direction")
    elif lay != qw:
        flags.append("laya_qwen_neutral_vs_directional")
    if flags and gc.get("conflict_blocks_pass") and "laya_qwen_opposite_direction" in flags:
        errs.append(_err("independent_signal_conflict", "E3", "sentiment_polarity",
                         f"Laya {lay} vs Qwen {qw}"))
    return _result("G4", "G4_independent_signals", cfg, errs, flags,
                   {"laya_label": lay, "qwen_polarity": qw, "levels": "Laya article-level vs Qwen company-level"})


# ----------------------------------------------------------------------------- G5
_NUM = re.compile(r"\d+(?:[.,]\d+)?")


def _numbers(text: str) -> set[str]:
    t = (text or "").translate(_ARABIC_DIGITS)
    return {n.replace(",", "") for n in _NUM.findall(t)}


def _g5_indirect(packet, cfg: dict) -> GuardrailResult:
    """Relevance-scope consistency for Indirect news. Flags only: P7 stays upstream."""
    rec = packet.indirect or {}
    score, scope = rec.get("relevance_score"), rec.get("scope")
    if not isinstance(score, int) or isinstance(score, bool) or not isinstance(scope, str):
        return _result("G5", "G5_financial_logic", cfg, [], status=S.NOT_EVALUATED,
                       details={"reason": "score or scope invalid; see G1"})
    flags = []
    if score >= 2 and scope == "none":
        flags.append("relevant_without_scope")
    if score == 0 and scope != "none":
        flags.append("irrelevant_with_scope")
    if scope == "company":
        flags.append("company_scope_without_company_id")
    return _result("G5", "G5_financial_logic", cfg, [], flags,
                   {"check": "indirect relevance-scope consistency", "relevance_score": score, "scope": scope})


def g5_financial_logic(packet, cfg: dict, ctx: dict) -> GuardrailResult:
    """Context-aware financial logic (financial_logic.py). Validates; never rewrites the prediction."""
    if packet.record_kind == INDIRECT:
        return _g5_indirect(packet, cfg)
    if packet.record_kind != "event_company" or packet.event is None or packet.company is None:
        return _result("G5", "G5_financial_logic", cfg, [], status=S.NOT_APPLICABLE)
    gc = _gcfg(cfg, "G5_financial_logic")
    ev_text = packet.event.get("evidence_text")
    pol = packet.company.get("sentiment_polarity")
    if not isinstance(ev_text, str) or not ev_text.strip() or pol not in LAYA_LABELS:
        return _result("G5", "G5_financial_logic", cfg, [], status=S.NOT_EVALUATED,
                       details={"reason": "evidence or polarity invalid; see G1/G3"})
    cid = packet.company.get("company_id")
    aliases = (ctx.get("company_aliases") or {}).get(cid)
    exposures = (ctx.get("company_exposures") or {}).get(cid) or {}
    res = evaluate_financial_logic(ev_text, pol, event_type=packet.event.get("event_type"),
                                   relation=packet.company.get("relation"), target_aliases=aliases,
                                   exposures=exposures, lexicon=gc.get("lexicon"))
    flags, errs = list(res.flags), []
    if res.outcome == CONTRADICTION and res.severity == HARD:
        errs.append(_err("financial_direction_contradiction", "E3", "sentiment_polarity", res.explanation,
                         evidence=ev_text[:300]))
    elif res.outcome == CONTRADICTION:
        flags.append("soft_financial_contradiction")
    elif res.outcome == "AMBIGUOUS":
        flags.append("financial_logic_ambiguous")
    desc = packet.event.get("event_description")
    art = packet.article.get("article_text") or ""
    if isinstance(desc, str) and art:
        missing = sorted(n for n in _numbers(desc) if len(n.replace(".", "")) >= 2 and n not in _numbers(art))
        if missing:
            flags.append("description_numbers_not_in_article")
    details = {"logic_outcome": res.outcome, "contradiction_severity": res.severity,
               "rules_fired": res.rules_fired, "explanation": res.explanation, "signals": res.signals,
               "exposure_supplied": bool(exposures)}
    status = None
    if res.outcome == NOT_APPLICABLE and not flags:
        status = S.NOT_APPLICABLE
    return _result("G5", "G5_financial_logic", cfg, errs, sorted(set(flags)), details, status)


# ----------------------------------------------------------------------------- G6
def g6_confidence(packet, cfg: dict, ctx: dict) -> GuardrailResult:
    gc = _gcfg(cfg, "G6_confidence")
    if packet.record_kind != "event_company" or packet.event is None:
        return _result("G6", "G6_confidence", cfg, [], status=S.NOT_APPLICABLE,
                       details={"reason": "Laya records carry probabilities, not an extraction confidence"})
    conf = packet.event.get("confidence")
    if not in_unit_interval(conf):
        return _result("G6", "G6_confidence", cfg, [], status=S.NOT_EVALUATED,
                       details={"reason": "confidence invalid; see G1"})
    calibrated = float(conf)          # calibration: none -> identity; flagged as uncalibrated
    details = {"raw_confidence": float(conf), "calibrated_confidence": calibrated,
               "calibrated": gc.get("calibration", "none") != "none",
               "threshold": gc["min_confidence"], "threshold_provisional": True}
    errs = []
    if calibrated < gc["min_confidence"]:
        errs.append(_err("low_confidence", "E4", "confidence",
                         f"confidence {calibrated:.3f} < provisional threshold {gc['min_confidence']}"))
    return _result("G6", "G6_confidence", cfg, errs, details=details)


# ----------------------------------------------------------------------------- G7
def parse_timestamp(value: Any, default_tz: str) -> Optional[datetime]:
    if isinstance(value, datetime):
        dt = value
    elif isinstance(value, str) and value.strip():
        s = value.strip().replace("Z", "+00:00")
        try:
            dt = datetime.fromisoformat(s)
        except ValueError:
            return None
    else:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=ZoneInfo(default_tz))


def parse_date(value: Any) -> Optional[date]:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str) and value.strip():
        try:
            return date.fromisoformat(value.strip()[:10])
        except ValueError:
            return None
    return None


_DATE_ONLY = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def earliest_eligible_session(published: datetime, tz: str, cutoff: str) -> date:
    """Lower bound without a trading calendar: at or after the cutoff -> next calendar day
    (same rule as R__views.sql v_article_effective_date: same day only if time < cutoff)."""
    local = published.astimezone(ZoneInfo(tz))
    hh, mm = (int(x) for x in cutoff.split(":"))
    return local.date() + timedelta(days=1) if local.time() >= time(hh, mm) else local.date()


def g7_temporal_and_duplicates(packet, cfg: dict, ctx: dict) -> GuardrailResult:
    gc = _gcfg(cfg, "G7_temporal_and_duplicates")
    errs, flags, details = [], [], {}
    raw_pub = packet.article.get("published_at")
    date_only = isinstance(raw_pub, str) and bool(_DATE_ONLY.match(raw_pub.strip()))
    pub = None if date_only else parse_timestamp(raw_pub, gc["assume_timezone_if_missing"])
    pub_date = parse_date(raw_pub) if date_only else None
    if pub is None and pub_date is None:
        errs.append(_err("invalid_published_at", "E5", "published_at",
                         f"published_at {raw_pub!r} is missing or not ISO-8601", "critical", False))
    else:
        if date_only:
            flags.append("date_only_publication")
        now = ctx.get("now") or datetime.now(ZoneInfo("UTC"))
        if (pub is not None and pub > now) or (pub_date is not None and pub_date > now.date()):
            errs.append(_err("published_in_future", "E5", "published_at", f"published_at {raw_pub} is in the future",
                             "critical", False))
        cutoff = ctx.get("decision_cutoff")
        if cutoff is not None:
            local_cut = cutoff.astimezone(ZoneInfo(gc["market_timezone"])).date()
            if pub is not None and pub > cutoff:
                errs.append(_err("after_decision_cutoff", "E5", "published_at",
                                 f"published after the decision cutoff {cutoff.isoformat()}", "critical", False))
            elif pub_date is not None and pub_date >= local_cut:
                errs.append(_err("after_decision_cutoff", "E5", "published_at",
                                 f"date-only publication {pub_date} cannot be shown to precede the decision cutoff "
                                 f"{cutoff.isoformat()}", "critical", False))
        avail = parse_timestamp(packet.article.get("available_at"), gc["assume_timezone_if_missing"])
        if avail is not None and pub is not None and avail < pub:
            flags.append("available_before_published")
        # expected effective session: trading calendar when supplied, else a calendar-free lower bound
        expected, cal = None, ctx.get("trading_calendar")
        if cal is not None:
            eff = cal.get_effective_trade_date(pub, pub_date)
            details["calendar"] = {"source": cal.source, "status": eff.status, "basis": eff.basis,
                                   "effective_trade_date": eff.effective_trade_date.isoformat()
                                   if eff.effective_trade_date else None,
                                   "skipped_unverified_days": eff.skipped_unverified_days}
            if eff.effective_trade_date is None:
                flags.append("calendar_cannot_verify")
            else:
                expected = eff.effective_trade_date
                if eff.uncertain:
                    flags.append("calendar_uncertain")
        else:
            flags.append("no_trading_calendar")
        lower = (earliest_eligible_session(pub, gc["market_timezone"], gc["session_cutoff_local"]) if pub
                 else pub_date + timedelta(days=1))
        details["earliest_eligible_session_lower_bound"] = lower.isoformat()
        bound = expected or lower
        etd_raw = packet.article.get("effective_trade_date")
        etd = parse_date(etd_raw)
        if etd_raw in (None, ""):
            if gc.get("require_effective_trade_date"):
                errs.append(_err("missing_effective_trade_date", "E5", "effective_trade_date",
                                 "effective_trade_date is missing", "major", False))
        elif etd is None:
            errs.append(_err("invalid_effective_trade_date", "E5", "effective_trade_date",
                             f"effective_trade_date {etd_raw!r} is not a date", "major", False))
        else:
            if etd < bound:
                if date_only and gc.get("date_only_policy", "next_session") == "flag":
                    flags.append("date_only_possible_lookahead")
                else:
                    code = "date_only_same_day_lookahead" if date_only else "effective_date_lookahead"
                    errs.append(_err(code, "E5", "effective_trade_date",
                                     f"effective_trade_date {etd} is before the earliest eligible session {bound}",
                                     "critical", False))
            elif expected is not None and etd > expected:
                flags.append("effective_date_later_than_calendar")
            if cal is not None:
                st = cal.day_status(etd)
                details["effective_trade_date_status"] = st.status
                if st.status in ("weekend", "official_holiday"):
                    errs.append(_err("effective_date_not_a_session", "E5", "effective_trade_date",
                                     f"effective_trade_date {etd} is a {st.status}", "major", False))
                elif st.status == "no_session_observed":
                    flags.append("effective_date_session_unverified")
    dup_of = (ctx.get("duplicate_of") or {}).get(packet.packet_id)
    if dup_of:
        errs.append(_err("duplicate_packet", "E5", "packet_id", f"duplicate of {dup_of}", "critical", False))
    if gc.get("flag_cross_article_duplicates") and packet.packet_id in (ctx.get("cross_article_duplicates") or {}):
        flags.append("same_story_other_article")
        details["same_story_as"] = ctx["cross_article_duplicates"][packet.packet_id]
    return _result("G7", "G7_temporal_and_duplicates", cfg, errs, flags, details)


# ----------------------------------------------------------------------------- G8
def g8_monitoring(packet, cfg: dict, ctx: dict) -> GuardrailResult:
    return _result("G8", "G8_monitoring", cfg, [], status=S.LOGGED,
                   details={"audit_log": ctx.get("audit_log_path") or "in-memory"})


GUARDRAILS: list[tuple[str, str, Callable]] = [
    ("G1", "G1_schema", g1_schema),
    ("G2", "G2_target_grounding", g2_target_grounding),
    ("G3", "G3_evidence_grounding", g3_evidence_grounding),
    ("G4", "G4_independent_signals", g4_independent_signals),
    ("G5", "G5_financial_logic", g5_financial_logic),
    ("G6", "G6_confidence", g6_confidence),
    ("G7", "G7_temporal_and_duplicates", g7_temporal_and_duplicates),
    ("G8", "G8_monitoring", g8_monitoring),
]


def applicability(record_kind: str, guardrail: str, cfg: dict) -> Optional[str]:
    """mandatory | optional | not_applicable from config, or None = use guardrails.<G>.mandatory."""
    return ((cfg.get("guardrail_applicability") or {}).get(record_kind) or {}).get(guardrail)


def run_guardrails(packet, cfg: dict, ctx: dict) -> list[GuardrailResult]:
    out = []
    for name, key, fn in GUARDRAILS:
        rule = applicability(packet.record_kind, name, cfg)
        if rule == "not_applicable":
            out.append(GuardrailResult(name, S.NOT_APPLICABLE, False,
                                       details={"reason": f"not applicable to {packet.record_kind}"}))
            continue
        if not cfg["guardrails"][key]["enabled"]:
            out.append(GuardrailResult(name, S.NOT_EVALUATED, False, details={"reason": "disabled in config"}))
            continue
        res = fn(packet, cfg, ctx)
        if rule in ("mandatory", "optional"):
            res.mandatory = rule == "mandatory"
        out.append(res)
    return out
