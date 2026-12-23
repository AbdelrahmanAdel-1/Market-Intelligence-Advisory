"""
Guardrails G1-G8 (EGX Insight architecture, Figure 3), shared by Direct and Indirect news.

A - Structural & Data      G1 schema/output, G2 target grounding, G7 timestamps & duplicates
B - Semantic               G3 evidence grounding, G4 independent signals (informational),
                           G5 financial logic (DISABLED: deferred to a separate research phase)
C - Reliability            G6 confidence (provisional threshold, calibration deferred) + diagnostics
D - Monitoring             G8 logging (not a correctness test)

One implementation per guardrail; behaviour depends on news_origin only where the contract differs:
G2 checks Company ID + entity for company targets and the financial scope for Indirect scope-level
events. Each guardrail is a pure function (packet, cfg, ctx) -> GuardrailResult and never changes the
prediction. A check whose input is missing returns NOT_EVALUATED, never PASS. NOT_APPLICABLE and
DISABLED never count as a successful check.

Record kinds: "event_company" (an event x company target), "event_scope" (an Indirect event with no
company: market / sector / exposure target) and "article_sentiment" (Laya only, no event).
"""
from __future__ import annotations

import math
import re
import unicodedata
from datetime import date, datetime, time, timedelta
from typing import Any, Callable, Optional
from zoneinfo import ZoneInfo

from egx_mi.nlp.entity_linking import normalize as normalize_arabic
from egx_mi.nlp.evaluation_layer.config import is_simulation_run, origin_profile
from egx_mi.nlp.evaluation_layer.contracts import ErrorItem, GuardrailResult, GuardrailStatus as S
from egx_mi.nlp.evaluation_layer.financial_logic import CONTRADICTION, HARD, NOT_APPLICABLE, \
    evaluate_financial_logic
from egx_mi.nlp.evaluation_layer.evidence import (APPROXIMATE, CANNOT_EVALUATE, NOT_FOUND, match_evidence,
                                                  normalize_loose)
from egx_mi.nlp.evaluation_layer.reliability import (CLASSES as LAYA_LABELS, PROB_FIELDS as LAYA_PROB_FIELDS,  # noqa: F401
                                                     distribution, laya_diagnostics, validate_laya_record)

_ARABIC_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩٫", "0123456789.")
CANONICAL_ID = re.compile(r"^EGXCO_[A-Z]{2}[A-Z0-9]{9}[0-9]$")      # EGXCO_ + ISIN (V1 companies)
COMPANY, SCOPE, SENTIMENT = "event_company", "event_scope", "article_sentiment"
EVENT_KINDS = (COMPANY, SCOPE)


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
    p = distribution(laya)
    return None if p is None else LAYA_LABELS[max(range(3), key=lambda i: p[i])]


def _origins(cfg: dict) -> tuple:
    return tuple((cfg.get("news_origins") or {}).keys()) or ("direct", "indirect")


def origin_rules(cfg: dict, origin: Optional[str]) -> dict:
    return (cfg.get("news_origins") or {}).get(origin) or {}


def build_vector_9d(packet, cfg: dict) -> Optional[dict]:
    """D1-D9 as carried by the packet. Invalid values are kept as None, never repaired.
    Scope-level events have no company sentiment: D1/D2 are None (not fabricated)."""
    if packet.record_kind not in EVENT_KINDS and packet.laya is None:
        return None
    prof = origin_profile(cfg, packet.news_origin)
    ev, comp, laya = packet.event or {}, packet.company or {}, packet.laya or {}
    pol = comp.get("sentiment_polarity")
    raw_int = comp.get("sentiment_intensity")
    if prof["sentiment_intensity_kind"] == "numeric":
        d2 = float(raw_int) if in_unit_interval(raw_int) else None
    else:
        d2 = (prof.get("intensity_numeric_map") or {}).get(raw_int) if isinstance(raw_int, str) else None
    conf = ev.get("confidence")
    p = distribution(laya)
    return {
        "D1_sentiment_polarity": pol if pol in prof["sentiment_polarities"] else None,
        "D2_sentiment_intensity": d2,
        "D2_sentiment_intensity_label": raw_int if isinstance(raw_int, str) else None,
        "D3_event_type": ev.get("event_type") if ev.get("event_type") in prof["event_types"] else None,
        "D4_impact_subject": ev.get("impact_subject") if isinstance(ev.get("impact_subject"), list) else None,
        "D5_time_horizon": ev.get("time_horizon") if ev.get("time_horizon") in prof["time_horizons"] else None,
        "D6_confidence": float(conf) if in_unit_interval(conf) else None,
        "D7_positive_probability": p[0] if p else None,
        "D8_negative_probability": p[1] if p else None,
        "D9_neutral_probability": p[2] if p else None,
    }


# ----------------------------------------------------------------------------- G1
def _check_origin(packet, cfg: dict) -> list[ErrorItem]:
    errs = []
    o = packet.news_origin
    if o in (None, ""):
        errs.append(_err("missing_news_origin", "E1", "news_origin",
                         "news_origin was not assigned by Record Integration", "critical", False))
        return errs
    if o not in _origins(cfg):
        errs.append(_err("invalid_news_origin", "E1", "news_origin", f"news_origin={o!r}", "critical", False))
        return errs
    up = packet.upstream
    rules = origin_rules(cfg, o)
    if rules.get("requires_upstream"):
        if not isinstance(up, dict):
            errs.append(_err("missing_upstream_classification", "E1", "upstream",
                             "Indirect record has no upstream relevance/scope classification", "critical", False))
        else:
            sc = cfg.get("indirect_upstream") or {}
            score, scope = up.get("relevance_score"), up.get("scope")
            if score is None:
                errs.append(_err("missing_required_field", "E1", "upstream.relevance_score",
                                 "relevance_score is missing", "critical", False))
            elif not (isinstance(score, int) and not isinstance(score, bool)) or \
                    score not in (sc.get("relevance_scores") or range(6)):
                errs.append(_err("invalid_range", "E1", "upstream.relevance_score",
                                 f"relevance_score={score!r} is not an allowed integer", "critical", False))
            if scope in (None, ""):
                errs.append(_err("missing_scope", "E1", "upstream.scope", "scope is missing", "critical", False))
            elif scope not in (sc.get("scopes") or []):
                errs.append(_err("invalid_scope", "E1", "upstream.scope", f"scope={scope!r} is not allowed",
                                 "critical", False))
    elif up is not None:
        errs.append(_err("unexpected_upstream_classification", "E1", "upstream",
                         f"{o} record carries an Indirect classification", "major", False))
    return errs


def _laya_errors(laya: dict, cfg: dict) -> list[ErrorItem]:
    g = _gcfg(cfg, "G1_schema")
    out = []
    for code, fld, msg in validate_laya_record(laya, g["probability_sum_tolerance"],
                                               g.get("aggregation_match_tolerance", 1e-6)):
        sev = "critical" if code in ("missing_probability", "invalid_probability", "laya_not_successful",
                                     "laya_not_object") else "major"
        out.append(_err(code, "E1", fld, msg, sev))
    return out


def _simulation_inputs(packet, cfg: dict) -> list[str]:
    """Model ids of this record that carry a simulation marker (simulation_testing.simulated_model_markers)."""
    marks = [str(m).lower() for m in (cfg.get("simulation_testing") or {}).get("simulated_model_markers") or []]
    vals = [packet.versions.get(k) for k in ("model_name", "model_version", "laya_model_id", "laya_model_version")]
    prov = packet.versions.get("input_provenance")
    if isinstance(prov, dict) and prov.get("kind") not in (None, "real"):
        vals.append(f"simulated:{prov.get('kind')}")
    return [str(v) for v in vals if isinstance(v, str) and any(str(v).lower().startswith(m) for m in marks)]


def _normalized_header_errors(packet, prof: dict) -> list[ErrorItem]:
    """Testing profile with normalized input: top-level article_id / news_type of the unified record."""
    hdr = packet.article.get("normalized_header")
    if hdr is None:
        return []
    errs = []
    for f in prof.get("required_top_level_fields") or []:
        if f != "events" and hdr.get(f) in (None, ""):
            errs.append(_err("missing_required_field", "E1", f, f"top-level field '{f}' is missing", "critical"))
    nt = hdr.get("news_type")
    if nt not in (None, ""):
        if nt not in (prof.get("news_types") or []):
            errs.append(_err("invalid_category", "E1", "news_type", f"news_type={nt!r} is not an allowed value",
                             "critical"))
        elif packet.news_origin in (prof.get("news_types") or []) and nt != packet.news_origin:
            errs.append(_err("news_type_origin_mismatch", "E1", "news_type",
                             f"news_type={nt!r} but Record Integration assigned news_origin={packet.news_origin!r}",
                             "critical"))
    return errs


def g1_schema(packet, cfg: dict, ctx: dict) -> GuardrailResult:
    prof = origin_profile(cfg, packet.news_origin)
    errs = [e for e in packet.input_errors if e.guardrail in (None, "G1")]
    errs += _check_origin(packet, cfg)
    flags = list(packet.article.get("integration_flags") or [])
    sim = _simulation_inputs(packet, cfg)
    if sim:
        if is_simulation_run(cfg):
            flags.append("simulated_upstream_output")
        else:
            errs.append(_err("simulated_input_in_production", "E5", "versions",
                             f"simulated model output {sim} outside an enabled simulation testing profile",
                             "critical", False))
    if prof.get("normalized_input"):
        errs += _normalized_header_errors(packet, prof)
    if packet.laya is not None:
        errs += _laya_errors(packet.laya, cfg)
    if packet.record_kind == SENTIMENT:
        if packet.laya is None and not errs:
            errs.append(_err("missing_laya_record", "E1", "laya", "sentiment packet has no Laya record", "critical"))
        return _result("G1", "G1_schema", cfg, errs, flags)
    ev = packet.event
    if ev is None:
        return _result("G1", "G1_schema", cfg, errs, flags)
    for f in prof["required_event_fields"]:
        if f not in ev or ev[f] is None:
            errs.append(_err("missing_required_field", "E1", f, f"event field '{f}' is missing", "critical"))

    def enum(fld, allowed):
        if allowed and fld in ev and ev[fld] is not None and ev[fld] not in allowed:
            errs.append(_err("invalid_category", "E1", fld, f"{fld}={ev[fld]!r} is not an allowed value"))
    enum("event_type", prof["event_types"])
    enum("event_status", prof.get("event_statuses"))
    enum("time_horizon", prof["time_horizons"])
    if prof.get("normalized_input"):
        enum("impact_scope", prof.get("impact_scopes"))        # normalized record: impact_scope is validated
    elif "impact_scope" in ev and ev["impact_scope"] is not None and prof.get("impact_scopes") \
            and ev["impact_scope"] not in prof["impact_scopes"]:
        flags.append("model_supplied_impact_scope_ignored")      # Python assigns impact_scope, not the model
    for fld in ("evidence_text", "event_description"):
        if fld in ev and ev[fld] is not None and (not isinstance(ev[fld], str) or not ev[fld].strip()):
            errs.append(_err("invalid_type", "E1", fld, f"{fld} must be a non-empty string"))
    if "confidence" in ev and ev["confidence"] is not None and not in_unit_interval(ev["confidence"]):
        errs.append(_err("invalid_range", "E1", "confidence",
                         f"confidence={ev['confidence']!r} is not a finite number in [0, 1]", "critical"))
    if "impact_subject" in ev and ev["impact_subject"] is not None:
        subj = ev["impact_subject"]
        if not isinstance(subj, list) or not all(isinstance(x, str) and re.fullmatch(r"[a-z][a-z0-9_]*", x)
                                                  for x in subj):
            errs.append(_err("invalid_type", "E1", "impact_subject",
                             "impact_subject must be a list of snake_case codes"))
        elif prof.get("impact_subjects"):
            bad = [x for x in subj if x not in prof["impact_subjects"]]
            if bad:
                errs.append(_err("invalid_category", "E1", "impact_subject", f"unknown codes {bad}"))
    comps = ev.get("affected_companies")
    if "affected_companies" in ev and comps is not None and not isinstance(comps, list):
        errs.append(_err("invalid_type", "E1", "affected_companies", "affected_companies must be an array", "critical"))
    if isinstance(comps, list):
        ids = [c.get("company_id") for c in comps if isinstance(c, dict)]
        dup = sorted({str(i) for i in ids if ids.count(i) > 1})
        if dup and packet.company_id is not None and str(packet.company_id) in dup:
            errs.append(_err("duplicate_company_in_event", "E1", "affected_companies.company_id",
                             f"company {packet.company_id} listed more than once in the event"))
    if prof.get("require_empty_companies") and isinstance(comps, list) and comps:
        errs.append(_err("companies_not_allowed_for_origin", "E1", "affected_companies",
                         f"{packet.news_origin} events must have an empty affected_companies array in profile "
                         f"{cfg['active_schema_profile']}"))
    comp = packet.company
    if comp is None:
        allowed_empty = ev.get("event_type") in (prof.get("empty_companies_allowed_for") or [])
        if packet.record_kind == SCOPE:
            allowed_empty = allowed_empty or origin_rules(cfg, packet.news_origin).get("company_targets_optional")
        if not allowed_empty and isinstance(comps, list):
            errs.append(_err("missing_affected_companies", "E1", "affected_companies",
                             "event has no affected company", "critical"))
        return _result("G1", "G1_schema", cfg, errs, flags)
    if "_raw" in comp:
        errs.append(_err("company_not_object", "E1", "affected_companies", "affected company must be an object",
                         "critical"))
        return _result("G1", "G1_schema", cfg, errs, flags)
    for f in prof["required_company_fields"]:
        if f not in comp or comp[f] is None:
            errs.append(_err("missing_required_field", "E1", f, f"company field '{f}' is missing", "critical"))
    cid_value = comp.get("company_id")
    if cid_value is not None and (not isinstance(cid_value, str) or not cid_value.strip()):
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
    return _result("G1", "G1_schema", cfg, errs, flags)


# ----------------------------------------------------------------------------- G2
def _as_of(packet) -> Optional[date]:
    pub = parse_timestamp(packet.article.get("published_at"), "Africa/Cairo")
    return pub.date() if pub else parse_date(packet.article.get("published_at"))


def _company_path(packet, cfg: dict, ctx: dict, gc: dict):
    """Direct (and any supplied company): Company ID validation + entity grounding."""
    cid = packet.company.get("company_id")
    checks: dict[str, Any] = {"scope_grounding": "not_applicable"}
    details: dict[str, Any] = {"path": "company", "checks": checks}
    if not isinstance(cid, str) or not cid.strip():
        details["reason"] = "company_id missing or invalid; reported by G1"
        return [], [], details, S.NOT_EVALUATED
    errs, flags = [], []
    resolver = ctx.get("company_resolver")
    as_of = _as_of(packet)
    canon, evaluated = None, False
    if CANONICAL_ID.match(cid):
        checks["company_id_format"] = "pass"
        canon = cid
    else:
        checks["company_id_format"] = "fail"
    if resolver is not None:
        res = resolver.resolve(cid, as_of)
        details["company_resolution"] = res.to_dict()
        evaluated = True
        # A supplied canonical company_id needs no ticker/alias resolution: existence is checked directly and
        # alias validity windows do not apply. A ticker or alias is resolved as of the publication date.
        checks["historical_alias_resolution"] = (
            "not_applicable: canonical company_id supplied" if res.matched_by == "company_id" else
            ("not_evaluated: no publication date" if as_of is None and res.status == "resolved" else
             ("pass" if res.status == "resolved" else res.status)))
        if res.status == "resolved":
            canon = res.canonical_id
            checks["company_resolution"] = "pass"
            if res.canonical_id != cid:
                checks["company_id_format"] = "fail"
                errs.append(_err("company_id_not_canonical", "E2", "company_id",
                                 f"{cid} is a {res.matched_by} of {res.canonical_id}; the contract requires the "
                                 f"canonical company_id"))
        elif res.status == "not_valid_as_of":
            canon = None
            checks["company_resolution"] = "not_valid_as_of"
            details["historical_uncertainty"] = {"as_of": res.as_of, "current_candidates": res.candidates,
                                                 "validity_windows": res.validity_windows}
            errs.append(_err("company_id_not_valid_as_of", "E2", "company_id",
                             f"{cid} maps to {res.candidates} today, but no alias record is valid on {res.as_of}: "
                             "the mapping cannot be verified historically"))
        else:
            canon = None
            checks["company_resolution"] = res.status
            errs.append(_err(f"company_id_{res.status}", "E2", "company_id",
                             f"{cid} could not be resolved to one canonical company ({res.status}"
                             + (f": {res.candidates}" if res.candidates else "") + ")"))
    elif checks["company_id_format"] == "fail":
        evaluated = True
        errs.append(_err("company_id_not_canonical", "E2", "company_id",
                         f"{cid} does not have the canonical EGXCO_<ISIN> format"))
    details["canonical_company_id"] = canon if resolver is not None else None
    cands = [str(c) for c in packet.article.get("candidate_company_ids") or []]
    if cands:
        evaluated = True
        cand_canon = cands
        unverified = []
        if resolver is not None:
            cand_canon = []
            for c in cands:
                r = resolver.resolve(c, as_of)
                cand_canon.append(r.canonical_id if r.status == "resolved" else c)
                if r.status == "not_valid_as_of":
                    unverified.append(c)
        target = canon or cid
        target_unverified = checks.get("company_resolution") == "not_valid_as_of"
        if target in cand_canon:
            checks["entity_layer_candidates"] = "pass"
        elif target_unverified:
            checks["entity_layer_candidates"] = (f"not_evaluated: {cid} cannot be resolved as of {as_of} "
                                                 "(see company_id_not_valid_as_of)")
        elif unverified:
            checks["entity_layer_candidates"] = (f"not_evaluated: candidates {unverified} cannot be resolved as of "
                                                 f"{as_of}")
        else:
            checks["entity_layer_candidates"] = "fail"
            errs.append(_err("company_not_in_candidates", "E2", "company_id",
                             f"{cid} is not among the Entity Layer company_ids {cands}"))
    else:
        checks["entity_layer_candidates"] = "not_evaluated: no candidates supplied"
    master = ctx.get("company_master")
    if master is not None:
        evaluated = True
        if (canon or cid) in master or cid in master:
            checks["company_master"] = "pass"
        else:
            checks["company_master"] = "fail"
            errs.append(_err("unknown_company_id", "E2", "company_id", f"{cid} is not in the company master"))
    aliases = ctx.get("company_aliases")
    if not gc.get("require_alias_in_text"):
        checks["entity_mention"] = "not_applicable"          # disabled by config
    elif aliases is None:
        checks["entity_mention"] = "not_evaluated: no alias source supplied"
    else:
        names = aliases.get(cid) or (aliases.get(canon) if canon else None)
        if not names:
            checks["entity_mention"] = "not_evaluated: no aliases known"
        else:
            evaluated = True
            text = normalize_arabic(packet.article.get("article_text") or "")
            if any(n and n in text for n in names):
                checks["entity_mention"] = "pass"
                evid = normalize_arabic((packet.event or {}).get("evidence_text") or "")
                if evid and not any(n and n in evid for n in names):
                    flags.append("company_not_named_in_evidence")
            else:
                checks["entity_mention"] = "fail"
                errs.append(_err("company_not_mentioned", "E2", "company_id",
                                 f"no known name or ticker of {cid} appears in the article"))
    if not evaluated:
        details["reason"] = ("canonical format checked, but no Entity Layer candidates, Company Master, resolver "
                             "or aliases were supplied: the entity grounding cannot be verified")
        return errs, flags, details, (S.FAIL if errs else S.NOT_EVALUATED)
    return errs, flags, details, None


def _scope_cues(cfg: dict) -> dict[str, list[str]]:
    cues = (_gcfg(cfg, "G2_target_grounding").get("scope_grounding") or {}).get("cues") or {}
    out = {}
    for k, v in cues.items():
        words = []
        for c in v or []:
            w = normalize_loose(str(c))
            words.append(w[2:] if w.startswith("ال") and len(w) > 4 else w)   # "al-" is optional in hits()
        out[k] = words
    return out


def _scope_path(packet, cfg: dict, gc: dict):
    """Company-independent Indirect event (no company identifier supplied).

    G2 is company/entity target grounding. With no company target, every mandatory company check is
    NOT_APPLICABLE (never PASS) and G2 does not block the unit. The allowed values and types of
    relevance_score and scope are G1's job. Financial scope grounding is NOT an approved requirement:
    the v0.3 lexical check is kept for research only (scope_grounding.enabled: false, status deferred)."""
    up = packet.upstream or {}
    scope = up.get("scope")
    sg = gc.get("scope_grounding") or {}
    checks = {"company_id_format": "not_applicable", "company_resolution": "not_applicable",
              "entity_layer_candidates": "not_applicable", "company_master": "not_applicable",
              "entity_mention": "not_applicable"}
    details: dict[str, Any] = {"path": "company_independent", "financial_scope": scope, "checks": checks,
                               "company_checks": "not_applicable: company-independent Indirect event, "
                                                 "no company identifier supplied"}
    if not sg.get("enabled", False):
        checks["scope_grounding"] = f"disabled ({sg.get('status', 'deferred')}): not an approved requirement"
        flags = []
        if scope == "none":
            flags.append("upstream_scope_none_but_event_extracted")
        elif scope == "company":
            flags.append("upstream_scope_company_without_company_id")
        return [], flags, details, S.NOT_APPLICABLE
    details["path"] = "scope_research"
    allowed = (cfg.get("indirect_upstream") or {}).get("scopes") or []
    if scope not in allowed:
        checks["scope_grounding"] = "not_evaluated"
        details["reason"] = "scope missing or invalid; reported by G1"
        return [], [], details, S.NOT_EVALUATED
    if scope == "none":
        checks["scope_grounding"] = "fail"
        return [_err("no_financial_target", "E2", "upstream.scope",
                     "the upstream classifier assigned no financial scope and the event names no company")], \
            [], details, None
    if scope == "company":
        checks["scope_grounding"] = "fail"
        return [_err("company_scope_without_company_id", "E2", "affected_companies",
                     "scope is company but the event has no company target")], [], details, None
    cues = _scope_cues(cfg)
    evid = normalize_loose((packet.event or {}).get("evidence_text") or "")
    text = normalize_loose(packet.article.get("article_text") or "")
    if not cues.get(scope):
        checks["scope_grounding"] = "not_evaluated"
        details["reason"] = f"no grounding cues configured for scope {scope!r}"
        return [], [], details, S.NOT_EVALUATED
    padded_e, padded_t = f" {evid} ", f" {text} "

    def hits(words, hay):
        # word start, optionally after Arabic clitics (wa/fa/bi/li) and the article al-
        return sorted({w for w in words if re.search(r"\s(?:[وفبل])?(?:ال)?" + re.escape(w), hay)})
    in_ev, in_art = hits(cues[scope], padded_e), hits(cues[scope], padded_t)
    others = {k: hits(v, padded_e) for k, v in cues.items() if k != scope and hits(v, padded_e)}
    details.update({"scope_cues_in_evidence": in_ev, "scope_cues_in_article": in_art[:10],
                    "other_scope_cues_in_evidence": others, "method": "lexical cues (provisional, label-free)"})
    if in_ev or (in_art and sg.get("article_level_cues_count", True)):
        checks["scope_grounding"] = "pass" if in_ev else "pass_article_level"
        return [], ([] if in_ev else ["scope_supported_by_article_not_evidence"]), details, None
    checks["scope_grounding"] = "not_evaluated"
    details["reason"] = (f"no {scope}-level cue found in the evidence or article; the scope is neither confirmed "
                         f"nor refuted by the lexical check")
    flags = ["scope_grounding_unverified"] + (["other_scope_cues_in_evidence"] if others else [])
    if sg.get("unverified_policy", "review") == "flag":
        return [], flags, details, S.FLAG
    return [], flags, details, S.NOT_EVALUATED


def g2_target_grounding(packet, cfg: dict, ctx: dict) -> GuardrailResult:
    gc = _gcfg(cfg, "G2_target_grounding")
    if packet.record_kind not in EVENT_KINDS:
        return _result("G2", "G2_target_grounding", cfg, [], status=S.NOT_APPLICABLE,
                       details={"reason": "no event target (article-level sentiment)"})
    if packet.news_origin not in _origins(cfg):
        return _result("G2", "G2_target_grounding", cfg, [], status=S.NOT_EVALUATED,
                       details={"reason": "news_origin missing or invalid: the grounding path cannot be chosen "
                                          "(see G1)"})
    if packet.company is not None and "_raw" not in packet.company:
        errs, flags, details, st = _company_path(packet, cfg, ctx, gc)
        if packet.news_origin == "indirect":
            details["note"] = "Indirect record with a supplied company identifier: validated like a Direct target"
            details["financial_scope"] = (packet.upstream or {}).get("scope")
        return _result("G2", "G2_target_grounding", cfg, errs, flags, details, st)
    if packet.record_kind == SCOPE:
        errs, flags, details, st = _scope_path(packet, cfg, gc)
        return _result("G2", "G2_target_grounding", cfg, errs, flags, details, st)
    return _result("G2", "G2_target_grounding", cfg, [], status=S.NOT_EVALUATED,
                   details={"reason": "Direct event without a company target; reported by G1"})


# ----------------------------------------------------------------------------- G3
def g3_evidence_grounding(packet, cfg: dict, ctx: dict) -> GuardrailResult:
    if packet.record_kind not in EVENT_KINDS or packet.event is None:
        return _result("G3", "G3_evidence_grounding", cfg, [], status=S.NOT_APPLICABLE)
    gc = _gcfg(cfg, "G3_evidence_grounding")
    ev_text = packet.event.get("evidence_text")
    if not isinstance(ev_text, str) or not ev_text.strip():
        return _result("G3", "G3_evidence_grounding", cfg,
                       [_err("missing_evidence", "E3", "evidence_text", "no evidence text", "major")],
                       details={"match_level": CANNOT_EVALUATE})
    art = packet.article.get("article_text") or ""
    if not art.strip():
        return _result("G3", "G3_evidence_grounding", cfg, [], status=S.NOT_EVALUATED,
                       details={"reason": "article text not supplied", "match_level": CANNOT_EVALUATE})
    m = match_evidence(ev_text, art, packet.article.get("title"), gc.get("approx_min_coverage", 0.8))
    details = {"match_level": m.level, "match": m.to_dict(), "pass_levels": gc["pass_levels"]}
    errs, flags = [], []
    if len(ev_text.strip()) < gc["min_evidence_chars"]:
        errs.append(_err("evidence_too_short", "E3", "evidence_text",
                         f"evidence has {len(ev_text.strip())} characters (< {gc['min_evidence_chars']})",
                         "minor", evidence=ev_text))
    if m.level in gc["pass_levels"]:
        if m.level != "exact":
            flags.append(f"evidence_{m.level}_match")
    elif m.level == NOT_FOUND:
        errs.append(_err("evidence_not_in_article", "E3", "evidence_text",
                         f"evidence is not a passage of the article (token coverage {m.coverage})",
                         evidence=ev_text[:300]))
    else:
        what = {APPROXIMATE: f"approximate ({m.kind}, token coverage {m.coverage})",
                "segmented": "several verbatim passages joined with '...'",
                "loose": "matches only after letter-variant and punctuation folding"}.get(m.level, m.level)
        errs.append(_err("evidence_not_verbatim", "E3", "evidence_text",
                         f"evidence is not one verbatim passage: {what}", evidence=ev_text[:300]))
    if m.location == "headline":
        flags.append("evidence_from_headline")
    return _result("G3", "G3_evidence_grounding", cfg, errs, flags, details)


# ----------------------------------------------------------------------------- G4
G4_SUBCHECKS = ("cross_model_agreement", "laya_aggregation_agreement")


def _g4_overall(sub: dict) -> S:
    """Overall G4 status from its two informational sub-checks (each is also reported on its own)."""
    vals = [v.split(":")[0] for v in sub.values()]
    for st in ("flag", "pass", "not_evaluated"):
        if st in vals:
            return S(st)
    return S.NOT_APPLICABLE


def g4_independent_signals(packet, cfg: dict, ctx: dict) -> GuardrailResult:
    """Informational, two sub-checks reported separately:
    cross_model_agreement      LLM company polarity vs Laya article sentiment, only where comparable:
                               agree -> pass, disagree -> flag, not comparable -> not_applicable,
                               a required signal missing or invalid -> not_evaluated. Company-independent
                               (scope-level) events and article-only records have no LLM company sentiment:
                               not_applicable (Indirect sentiment is never fabricated from Laya).
    laya_aggregation_agreement equal-weight mean vs token-weighted mean vs majority vote of Laya (recomputed):
                               agree -> pass, disagree -> flag, no Laya record -> not_evaluated.
    Neither sub-check can cause REVIEW or REJECT (G4 is never mandatory)."""
    gc = _gcfg(cfg, "G4_independent_signals")
    flags, errs = [], []
    details: dict[str, Any] = {"levels": "Laya article-level vs LLM event/company-level"}
    sub: dict[str, str] = {}
    diag = laya_diagnostics(packet.laya) if packet.laya is not None else None
    if diag is None:
        sub["laya_aggregation_agreement"] = "not_evaluated: no Laya output for this article"
    else:
        details["laya"] = diag
        if diag.get("methods_agree_recomputed") is False:
            flags.append("laya_aggregation_methods_disagree")
            sub["laya_aggregation_agreement"] = "flag"
        elif diag.get("methods_agree_recomputed") is True:
            sub["laya_aggregation_agreement"] = "pass"
        else:
            sub["laya_aggregation_agreement"] = "not_evaluated: aggregation methods cannot be recomputed"
    lay = laya_label(packet.laya) if packet.laya is not None else None
    if packet.record_kind == COMPANY and packet.company is not None and "_raw" not in packet.company:
        pol = packet.company.get("sentiment_polarity")
        pols = (ctx.get("article_polarities") or {}).get((str(packet.article_id), packet.news_origin))
        if packet.laya is None:
            comparison = "not_evaluated: no Laya output for this article"
        elif lay is None or pol not in LAYA_LABELS:
            comparison = "not_evaluated: a signal is invalid (see G1)"
        elif gc.get("compare_only_single_direction_articles", True) and pols is not None and len(pols) > 1:
            comparison = "not_comparable: the article has targets with different polarities (mixed news)"
        else:
            if {lay, pol} == {"positive", "negative"}:
                comparison = "opposite"
                flags.append("laya_llm_opposite_direction")
            elif lay != pol:
                comparison = "neutral_vs_directional"
                flags.append("laya_llm_neutral_vs_directional")
            else:
                comparison = "agree"
            details.update({"laya_label": lay, "llm_polarity": pol})
            if comparison == "opposite" and gc.get("conflict_blocks_pass"):
                errs.append(_err("independent_signal_conflict", "E3", "sentiment_polarity", f"Laya {lay} vs LLM {pol}"))
    elif packet.record_kind == COMPANY:
        comparison = "not_evaluated: no valid company target (see G1)"
    elif packet.record_kind == SCOPE:
        comparison = "not_applicable: company-independent event has no company-level financial sentiment"
    else:
        comparison = "not_applicable: article-level record has no LLM company sentiment"
    sub["cross_model_agreement"] = {"agree": "pass", "opposite": "flag", "neutral_vs_directional": "flag"}.get(
        comparison, "not_applicable" if comparison.startswith("not_comparable") else comparison)
    if comparison.startswith("not_comparable"):
        sub["cross_model_agreement"] = "not_applicable: " + comparison.split(": ", 1)[1]
    details["llm_laya_comparison"] = comparison
    details["subchecks"] = {k: sub[k] for k in G4_SUBCHECKS}
    st = None if errs else _g4_overall(sub)
    return _result("G4", "G4_independent_signals", cfg, errs, flags, details, st)


# ----------------------------------------------------------------------------- G5
def g5_financial_logic(packet, cfg: dict, ctx: dict) -> GuardrailResult:
    """DEFERRED in production config (enabled: false -> run_guardrails reports DISABLED, nothing executed).
    The v0.2 context-aware rule engine is preserved for the future research phase and only runs when a
    research config explicitly enables it (status: research); config validation forbids that while deferred."""
    if not _gcfg(cfg, "G5_financial_logic")["enabled"]:
        return GuardrailResult("G5", S.DISABLED, False, details=_g5_disabled_details(cfg))
    return _g5_rule_engine(packet, cfg, ctx)


_NUM = re.compile(r"\d+(?:[.,]\d+)?")


def _numbers(text: str) -> set[str]:
    t = (text or "").translate(_ARABIC_DIGITS)
    return {n.replace(",", "") for n in _NUM.findall(t)}


def _g5_rule_engine(packet, cfg: dict, ctx: dict) -> GuardrailResult:
    """Context-aware financial logic (financial_logic.py). Validates; never rewrites the prediction."""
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




def _g5_disabled_details(cfg: dict) -> dict:
    gc = _gcfg(cfg, "G5_financial_logic")
    return {"executed": False, "status": gc.get("status", "deferred"), "affects_decision": False,
            "reason": "financial reasoning is deferred to a separate research phase (rule applicability was "
                      "23/112 = 20.5% in the v0.2 test); financial correctness is NOT verified by this layer"}


# ----------------------------------------------------------------------------- G6
def g6_confidence(packet, cfg: dict, ctx: dict) -> GuardrailResult:
    gc = _gcfg(cfg, "G6_confidence")
    diag = {"llm_confidence": None, "laya": laya_diagnostics(packet.laya) if packet.laya is not None else None,
            "calibration": gc.get("calibration", "none"), "calibration_status": "deferred (P08): no human labels",
            "threshold": gc["min_confidence"], "threshold_provisional": True,
            "note": "diagnostics are informational; none is a measure of prediction correctness"}
    if packet.record_kind not in EVENT_KINDS or packet.event is None:
        return _result("G6", "G6_confidence", cfg, [], status=S.NOT_APPLICABLE,
                       details={**diag, "reason": "no LLM event confidence (Laya-only record)"})
    conf = packet.event.get("confidence")
    if not in_unit_interval(conf):
        return _result("G6", "G6_confidence", cfg, [], status=S.NOT_EVALUATED,
                       details={**diag, "reason": "confidence invalid; see G1"})
    calibrated = float(conf)          # calibration: none -> identity; flagged as uncalibrated
    details = {**diag, "llm_confidence": float(conf), "raw_confidence": float(conf),
               "calibrated_confidence": calibrated, "calibrated": gc.get("calibration", "none") != "none"}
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


_LOOKAHEAD = ("effective_date_lookahead", "date_only_same_day_lookahead")


def _temporal_class(errs, flags, details) -> str:
    """One label for reporting: what G7 concluded about the timing of this record."""
    codes = {e.code for e in errs}
    if codes & {"invalid_published_at", "missing_effective_trade_date", "invalid_effective_trade_date"}:
        return "missing_or_invalid_temporal_information"
    if "published_in_future" in codes or "after_decision_cutoff" in codes:
        return "published_after_decision"
    if codes & set(_LOOKAHEAD):
        return "lookahead_assignment"
    if "effective_date_not_a_session" in codes:
        return "invalid_session_assignment"
    if {"calendar_uncertain", "effective_date_session_unverified", "calendar_cannot_verify"} & set(flags):
        return "unverified_calendar_gap"
    basis = (details.get("calendar") or {}).get("basis")
    return {"timestamp_before_cutoff": "same_session", "timestamp_after_cutoff": "next_session_after_cutoff",
            "non_trading_day": "next_session_after_non_trading_day",
            "date_only": "next_session_date_only"}.get(basis, "no_calendar_lower_bound_only")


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
        if avail is not None and cutoff is not None and avail > cutoff:
            # availability is taken as the publication time; a later collection time is recorded only
            flags.append("collected_after_decision_cutoff")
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
                # A date-only publication is ambiguous only for the same calendar day (time unknown). An effective
                # date before the publication day is a definite look-ahead under every date_only_policy.
                same_day = date_only and pub_date is not None and etd >= pub_date
                if same_day and gc.get("date_only_policy", "next_session") == "flag":
                    flags.append("date_only_possible_lookahead")
                else:
                    code = "date_only_same_day_lookahead" if same_day else "effective_date_lookahead"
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
    dup_art = ctx.get("duplicate_article")
    if dup_art:
        details["duplicate_article"] = dup_art
        errs.append(_err("duplicate_article", "E5", "article_id",
                         f"occurrence {dup_art['occurrence']} of article {packet.article_id} in this run (first "
                         f"occurrence: {dup_art['first_packet_id']})"
                         + ("; its content differs from the first occurrence" if dup_art["content_conflict"] else ""),
                         "critical", False))
        if dup_art["content_conflict"]:
            flags.append("duplicate_article_content_conflict")
    elif ctx.get("article_id_reused_with_different_content"):
        flags.append("article_id_reused_with_different_content")
    dup_of = (ctx.get("duplicate_of") or {}).get(packet.packet_id)
    if dup_of:
        errs.append(_err("duplicate_packet", "E5", "packet_id", f"duplicate of {dup_of}", "critical", False))
    details["temporal_classification"] = _temporal_class(errs, flags, details)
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
        gcfg = cfg["guardrails"][key]
        if not gcfg["enabled"]:
            # Disabled guardrails are not executed, never count as passed and never affect the decision.
            details = _g5_disabled_details(cfg) if name == "G5" else {"executed": False,
                                                                       "reason": "disabled in config"}
            out.append(GuardrailResult(name, S.DISABLED, False, details=details))
            continue
        rule = applicability(packet.record_kind, name, cfg)
        if rule == "not_applicable":
            out.append(GuardrailResult(name, S.NOT_APPLICABLE, False,
                                       details={"reason": f"not applicable to {packet.record_kind}"}))
            continue
        res = fn(packet, cfg, ctx)
        if rule in ("mandatory", "optional"):
            res.mandatory = rule == "mandatory"
        if res.status in (S.NOT_APPLICABLE, S.DISABLED):
            res.mandatory = False
        out.append(res)
    return out
