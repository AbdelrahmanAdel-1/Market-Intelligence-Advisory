"""
Guardrails G1-G8 (EGX Insight architecture, Figure 3) for the Direct-only PoC.

A - Structural & Data      G1 schema/output + scope boundary, G2 company/entity target grounding,
                           G7 timestamps & duplicates
B - Semantic               G3 evidence grounding, G4 independent signals (informational),
                           G5 financial logic (DISABLED: deferred to a separate research phase)
C - Reliability            G6 confidence (provisional threshold, calibration deferred) + diagnostics
D - Monitoring             G8 logging (not a correctness test)

Each guardrail is a pure function (packet, cfg, ctx) -> GuardrailResult and never changes the prediction.
A check whose input is missing returns NOT_EVALUATED, never PASS. NOT_APPLICABLE and DISABLED never count
as a successful check. Record kinds: "event_company" (an event x company target) and "article_sentiment"
(Laya only, no event).
"""
from __future__ import annotations

import math
import re
import unicodedata
from datetime import date, datetime, time, timedelta
from typing import Any, Callable, Optional
from zoneinfo import ZoneInfo

from egx_mi.nlp.evaluation_layer.company_mentions import MentionMatcher
from egx_mi.nlp.evaluation_layer.config import active_profile
from egx_mi.nlp.evaluation_layer.contracts import (
    MISSING_INFORMATION,
    UNCERTAIN,
    ErrorItem,
    GuardrailResult,
)
from egx_mi.nlp.evaluation_layer.contracts import GuardrailStatus as S
from egx_mi.nlp.evaluation_layer.evidence import (
    APPROXIMATE,
    CANNOT_EVALUATE,
    NOT_FOUND,
    match_evidence,
    normalize_orthographic,
)
from egx_mi.nlp.evaluation_layer.evidence_attribution import (
    ERROR_CODES,
    classify_evidence,
)
from egx_mi.nlp.evaluation_layer.financial_logic import (
    CONTRADICTION,
    HARD,
    NOT_APPLICABLE,
    evaluate_financial_logic,
)
from egx_mi.nlp.evaluation_layer.reliability import CLASSES as LAYA_LABELS
from egx_mi.nlp.evaluation_layer.reliability import (
    distribution,
    laya_diagnostics,
    validate_laya_record,
)

_ARABIC_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩٫", "0123456789.")
CANONICAL_ID = re.compile(r"^EGXCO_[A-Z]{2}[A-Z0-9]{9}[0-9]$")      # EGXCO_ + ISIN (V1 companies)
COMPANY, SENTIMENT = "event_company", "article_sentiment"
EVENT_KINDS = (COMPANY,)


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


def _err(code, cls, fld, msg, sev="major", correctable=True, evidence=None, kind="error") -> ErrorItem:
    return ErrorItem(code, cls, fld, msg, sev, correctable, evidence, finding_type=kind)


def laya_label(laya: dict) -> Optional[str]:
    p = distribution(laya)
    return None if p is None else LAYA_LABELS[max(range(3), key=lambda i: p[i])]


def build_vector_9d(packet, cfg: dict) -> Optional[dict]:
    """D1-D9 as carried by the packet. Invalid values are kept as None, never repaired.
    D4 (impact subject) is not part of the official Direct contract: always None."""
    if packet.record_kind not in EVENT_KINDS and packet.laya is None:
        return None
    prof = active_profile(cfg)
    ev, comp, laya = packet.event or {}, packet.company or {}, packet.laya or {}
    pol = comp.get("sentiment_polarity")
    raw_int = comp.get("sentiment_intensity")          # normalized (unsigned) value of Record Integration
    conf = (packet.article_confidence or {}).get("value") if packet.record_kind in EVENT_KINDS else None
    p = distribution(laya)
    return {
        "D1_sentiment_polarity": pol if pol in prof["sentiment_polarities"] else None,
        "D2_sentiment_intensity": float(raw_int) if in_unit_interval(raw_int) else None,
        "D3_event_type": ev.get("event_type") if ev.get("event_type") in prof["event_types"] else None,
        "D4_impact_subject": None,
        "D5_time_horizon": ev.get("time_horizon") if ev.get("time_horizon") in prof["time_horizons"] else None,
        "D6_confidence": float(conf) if in_unit_interval(conf) else None,
        "D7_positive_probability": p[0] if p else None,
        "D8_negative_probability": p[1] if p else None,
        "D9_neutral_probability": p[2] if p else None,
    }


# ----------------------------------------------------------------------------- G1
def _laya_errors(laya: dict, cfg: dict) -> list[ErrorItem]:
    g = _gcfg(cfg, "G1_schema")
    out = []
    for code, fld, msg in validate_laya_record(laya, g["probability_sum_tolerance"],
                                               g.get("aggregation_match_tolerance", 1e-6)):
        sev = "critical" if code in ("missing_probability", "invalid_probability", "laya_not_successful",
                                     "laya_not_object") else "major"
        out.append(_err(code, "E1", fld, msg, sev))
    return out


def _non_genuine_inputs(packet, cfg: dict) -> list[str]:
    """Model ids carrying a rejected marker (input_provenance.rejected_model_markers), plus a provenance kind other
    than "real" (simulated / transformed pilot outputs)."""
    marks = [str(m).lower() for m in (cfg.get("input_provenance") or {}).get("rejected_model_markers") or []]
    vals = [packet.versions.get(k) for k in ("model_name", "model_version", "laya_model_id", "laya_model_version")]
    prov = packet.versions.get("input_provenance")
    if isinstance(prov, dict) and prov.get("kind") not in (None, "real"):
        vals.append(f"simulated:{prov.get('kind')}")
    return [str(v) for v in vals if isinstance(v, str) and any(str(v).lower().startswith(m) for m in marks)]


def g1_schema(packet, cfg: dict, ctx: dict) -> GuardrailResult:
    prof = active_profile(cfg)
    errs = [e for e in packet.input_errors if e.guardrail in (None, "G1")]
    flags = list(packet.article.get("integration_flags") or [])
    sim = _non_genuine_inputs(packet, cfg)
    if sim:          # permanent protection: only genuine model outputs are evaluated
        errs.append(_err("simulated_input_in_production", "E5", "versions",
                         f"input {sim} is not a genuine model output (simulated or transformed): never evaluated",
                         "critical", False))
    if packet.laya is not None:
        errs += _laya_errors(packet.laya, cfg)
    elif packet.record_kind == COMPANY and _gcfg(cfg, "G1_schema").get("laya_required"):
        errs.append(_err("missing_laya_record", "E1", "laya",
                         "Laya output is required (G1 laya_required) but missing for this article", "major"))
    if packet.record_kind == SENTIMENT:
        if packet.laya is None and not errs:
            errs.append(_err("missing_laya_record", "E1", "laya", "sentiment packet has no Laya record", "critical"))
        gen = packet.generation or {}
        policy = (_gcfg(cfg, "G1_schema").get("generation_completeness") or {}).get("empty_events_policy", "review")
        errs += [_err(f["code"], "E2" if f["code"] == "event_extraction_loss" else "E1", "events", f["message"],
                      kind=f["finding_type"]) for f in gen.get("findings") or [] if policy == "review"]
        return _result("G1", "G1_schema", cfg, errs, flags,
                       {"generation_state": gen["state"]} if gen.get("state") else None)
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
    # impact_scope other than firm_level is rejected at the scope boundary (Record Integration)
    if "evidence_text" in ev and ev["evidence_text"] is not None and \
            (not isinstance(ev["evidence_text"], str) or not ev["evidence_text"].strip()):
        errs.append(_err("invalid_type", "E1", "evidence_text", "evidence_text must be a non-empty string"))
    # confidence is article-level (v0.8): validated in Record Integration (adapters.article_confidence)
    comps = ev.get("affected_companies")
    if "affected_companies" in ev and comps is not None and not isinstance(comps, list):
        errs.append(_err("invalid_type", "E1", "affected_companies", "affected_companies must be an array", "critical"))
    # repeated / conflicting company records inside one event: Record Integration (company_occurrences)
    comp = packet.company
    if comp is None:
        # An extracted Direct event needs company targets (an empty top-level events array is allowed).
        if isinstance(comps, list):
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
    inten = comp.get("sentiment_intensity")       # after signed -> unsigned normalization (adapters)
    sign_conflict = (packet.intensity_transform or {}).get("status") == "not_normalized:sign_contradiction"
    if inten is not None and not sign_conflict:      # a sign contradiction is reported once (polarity_sign_mismatch)
        if pol == "neutral" and is_finite_number(inten) and abs(float(inten)) <= 1.0 \
                and float(inten) != prof.get("neutral_intensity", 0.0):
            # a nonzero neutral value (also a negative one under the signed convention) is never normalized
            errs.append(_err("polarity_intensity_mismatch", "E1", "sentiment_intensity",
                             f"neutral polarity requires intensity 0.0 (got {inten!r})"))
        elif not in_unit_interval(inten):
            errs.append(_err("invalid_range", "E1", "sentiment_intensity",
                             f"sentiment_intensity={inten!r} is not a finite number in [0, 1]"))
        elif pol in ("positive", "negative") and float(inten) == 0.0:
            errs.append(_err("polarity_intensity_mismatch", "E1", "sentiment_intensity",
                             "directional polarity requires intensity above 0.0"))
    return _result("G1", "G1_schema", cfg, errs, flags)


# ----------------------------------------------------------------------------- G2
def _as_of(packet) -> Optional[date]:
    pub = parse_timestamp(packet.article.get("published_at"), "Africa/Cairo")
    return pub.date() if pub else parse_date(packet.article.get("published_at"))


def mention_matcher(ctx: dict, cfg: dict) -> Optional[MentionMatcher]:
    """The run's G2 alias reference as a MentionMatcher (a plain {company_id: [aliases]} mapping is converted;
    evaluate_packets converts it once per run)."""
    a = ctx.get("company_aliases")
    if a is None or isinstance(a, MentionMatcher):
        return a
    return build_mention_matcher(a, cfg)


def build_mention_matcher(mapping: dict, cfg: dict) -> MentionMatcher:
    mm = _gcfg(cfg, "G2_target_grounding").get("mention_matching") or {}
    kw = {k2: mm[k1] for k1, k2 in (("ticker_market_cues", "cues"), ("ticker_cue_window_chars", "cue_window"))
          if mm.get(k1)}
    return MentionMatcher.from_mapping(mapping, **kw)


def _company_path(packet, cfg: dict, ctx: dict, gc: dict):
    """Company ID validation + entity grounding of one company target."""
    cid = packet.company.get("company_id")
    checks: dict[str, Any] = {}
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
    matcher = mention_matcher(ctx, cfg)
    if not gc.get("require_alias_in_text"):
        checks["entity_mention"] = "not_applicable"          # disabled by config
    elif matcher is None:
        # A missing reference-data dependency never bypasses grounding: the target cannot be verified -> REVIEW.
        evaluated = True
        checks["entity_mention"] = "not_evaluated: no alias reference supplied"
        errs.append(_err("company_mention_not_verifiable", "E2", "company_id",
                         "no company alias reference was supplied: the company mention cannot be verified"))
    else:
        key = cid if matcher.has_aliases(cid) else canon
        if not key or not matcher.has_aliases(key):
            evaluated = True
            if any(e.code.startswith("company_id") or e.code == "missing_required_field" for e in errs):
                # the target ID itself already failed (REVIEW): no separate mention error for the same target
                checks["entity_mention"] = "not_evaluated: target company ID not resolved (see company ID checks)"
            else:
                checks["entity_mention"] = "not_evaluated: no grounding alias for this company in the reference"
                errs.append(_err("company_mention_not_verifiable", "E2", "company_id",
                                 f"the alias reference ({matcher.source}) has no verified alias for {cid}: the "
                                 "company mention cannot be verified"))
        else:
            evaluated = True
            m = matcher.match(key, packet.article.get("title"), packet.article.get("article_text"), as_of)
            details["mention"] = {k: m[k] for k in (
                "status", "matched_alias", "alias_status", "alias_status_defaulted", "alias_source", "location",
                "rule", "historical_validity", "ambiguous", "ambiguous_aliases", "historical_invalid_aliases",
                "context_failed", "covered_by_other_company")}
            if m["grounded"]:
                checks["entity_mention"] = "pass"
                evid = (packet.event or {}).get("evidence_text")
                if isinstance(evid, str) and evid.strip():
                    _evidence_attribution(packet, gc, matcher, key, evid, as_of, errs, flags, details)
            else:
                checks["entity_mention"] = "fail"
                why = {"ambiguous_only": f"only ambiguous names ({', '.join(m['ambiguous_aliases'])})",
                       "historical_only": f"only names not valid on {as_of} "
                                          f"({', '.join(m['historical_invalid_aliases'])})"}.get(
                    m["status"], "no verified name or ticker")
                errs.append(_err("company_not_mentioned", "E2", "company_id",
                                 f"{why} of {cid} appear in the article: the company target is not grounded"))
    if not evaluated:
        details["reason"] = ("canonical format checked, but no Entity Layer candidates, Company Master, resolver "
                             "or aliases were supplied: the entity grounding cannot be verified")
        return errs, flags, details, (S.FAIL if errs else S.NOT_EVALUATED)
    return errs, flags, details, None


def _evidence_attribution(packet, gc: dict, matcher: MentionMatcher, key: str, evid: str, as_of, errs: list,
                          flags: list, details: dict) -> None:
    """The company is named in the article; here: does the cited evidence support it (evidence_attribution.py)?"""
    rules = gc.get("evidence_attribution") or {}
    if not rules.get("enabled"):                                     # v1.1 behaviour: an observation only
        if not matcher.match(key, "", evid, as_of)["grounded"]:
            flags.append("company_not_named_in_evidence")
        return
    r = classify_evidence(matcher, key, evid, packet.article.get("title"), packet.article.get("article_text"), as_of,
                          rules)
    details["evidence_attribution"] = r
    if r["class"] != "explicit":
        flags.append("company_not_named_in_evidence")
    if not r["supported"]:
        code = ERROR_CODES[r["class"]]
        errs.append(_err(code, "E2", "evidence_text", f"[{r['class']}] {r['reason']}", evidence=evid[:300],
                         kind="error" if r["class"] == "other_company" else UNCERTAIN))


def g2_target_grounding(packet, cfg: dict, ctx: dict) -> GuardrailResult:
    gc = _gcfg(cfg, "G2_target_grounding")
    if packet.record_kind not in EVENT_KINDS:
        return _result("G2", "G2_target_grounding", cfg, [], status=S.NOT_APPLICABLE,
                       details={"reason": "no event target (article-level sentiment)"})
    if packet.company is not None and "_raw" not in packet.company:
        errs, flags, details, st = _company_path(packet, cfg, ctx, gc)
        return _result("G2", "G2_target_grounding", cfg, errs, flags, details, st)
    return _result("G2", "G2_target_grounding", cfg, [], status=S.NOT_EVALUATED,
                   details={"reason": "event without a company target; reported by G1"})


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
    cues = (gc.get("event_label_cues") or {}).get(str(packet.event.get("event_type")))
    if cues:                                         # v1.5: the quote must speak of what the label says
        text = normalize_orthographic(ev_text)
        details["event_label_supported"] = any(normalize_orthographic(c) in text for c in cues)
        if not details["event_label_supported"]:
            errs.append(_err("event_label_unsupported", "E3", "event_type",
                             f"the quote has no wording that supports the label {packet.event['event_type']}",
                             evidence=ev_text[:300], kind=UNCERTAIN))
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


def explain_disagreement(packet, pol, lay, stable: bool, ctx: dict) -> dict | None:
    """Why Laya's article label may differ from this unit's polarity, using only the article's other targets; None =
    not explained. A target counts when it is another company, or another event with its own evidence passage: two
    polarities for one company from one passage contradict each other. An unstable Laya label explains nothing.
    article_label_matches_other_target   another target carries exactly the polarity Laya gives the article
    opposing_targets_in_neutral_article  Laya is neutral and the article has both a positive and a negative target"""
    if not stable or lay is None or pol == lay:
        return None
    own = normalize_orthographic(str((packet.event or {}).get("evidence_text") or ""))
    others = [t for t in (ctx.get("article_sentiment_targets") or {}).get(str(packet.article_id)) or []
              if t["packet_id"] != packet.packet_id
              and (t["company_id"] != packet.company_id or t["evidence"] != own)]
    same = [t["packet_id"] for t in others if t["polarity"] == lay]
    if same:
        return {"reason": "article_label_matches_other_target", "supported_by": same}
    against = [t["packet_id"] for t in others if {t["polarity"], pol} == {"positive", "negative"}]
    if lay == "neutral" and against:
        return {"reason": "opposing_targets_in_neutral_article", "supported_by": against}
    return None


CROSS_SCOPE_POLICIES = ("review", "context", "advisory", "flag")


def classify_disagreement(event_sentiment, article_sentiment) -> str:
    """none | neutral_vs_directional | opposite_direction: event-company label (JAIS) next to the article label (Laya).
    A description, not a finding: NLP Level 2 processes the difference."""
    if event_sentiment not in LAYA_LABELS or article_sentiment not in LAYA_LABELS:
        raise ValueError(f"not a sentiment pair: {event_sentiment!r}, {article_sentiment!r}")
    if event_sentiment == article_sentiment:
        return "none"
    return "neutral_vs_directional" if "neutral" in (event_sentiment, article_sentiment) else "opposite_direction"


def assess_cross_scope(packet, pol: str, lay: str, policy: str, cfg: dict, ctx: dict) -> dict:
    """Is a disagreement that the article's other targets do not explain a material problem? {"material", "basis", ...}.
    The two labels answer different questions (effect of one event on one company / tone of the whole article), so the
    difference alone proves nothing. What decides is the unit's own quote, read by the deterministic financial-logic
    rules, which know neither model's reasoning; G5 as a guardrail stays disabled.
    context    neutral event: material only when the quote states a financial direction the neutral label leaves out.
               directional event, neutral article: material unless the quote supports the direction, or Laya's own
               probabilities lean the same way and the quote does not speak against it.
               opposite directions: material unless the quote supports the event's direction.
    advisory   (v1.6, default) never used to block: g4 records the disagreement and leaves it to NLP Level 2.
    unsupported_negative_article_label = review: Laya's label and probabilities are delivered too, and a negative label
    that no event of the article carries is held for the extraction model."""
    logic = _g5_rule_engine(packet, cfg, ctx)
    outcome = logic.details.get("logic_outcome")
    p = distribution(packet.laya) if packet.laya else None
    out = {"logic_outcome": outcome, "rules_fired": logic.details.get("rules_fired") or []}
    if outcome == CONTRADICTION:
        return {**out, "material": True, "basis": "quote_contradicts_event_sentiment"}
    if lay == "negative" and _gcfg(cfg, "G4_independent_signals").get("unsupported_negative_article_label") == "review":
        return {**out, "material": True, "basis": "negative_article_label_without_negative_event"}
    if pol == "neutral":
        ignored = "neutral_despite_directional_evidence" in logic.flags
        return {**out, "material": ignored,
                "basis": "neutral_label_ignores_stated_direction" if ignored else "no_stated_financial_direction"}
    if outcome == "CONSISTENT":
        return {**out, "material": False, "basis": "quote_supports_event_sentiment"}
    if lay == "neutral" and p and outcome == NOT_APPLICABLE:
        same, against = (p[0], p[1]) if pol == "positive" else (p[1], p[0])
        if same > against:
            return {**out, "material": False, "basis": "article_probabilities_lean_the_same_way"}
    return {**out, "material": True, "basis": "direction_not_supported_by_quote_rules"}


def g4_independent_signals(packet, cfg: dict, ctx: dict) -> GuardrailResult:
    """Two sub-checks reported separately:
    cross_model_agreement      LLM company polarity vs Laya article sentiment, only where comparable:
                               agree -> pass, disagree -> flag, not comparable -> not_applicable,
                               a required signal missing or invalid -> not_evaluated. Article-level sentiment is
                               not automatically comparable with event-company sentiment: a difference explained by
                               the article's other targets is not_applicable, and so are Laya-only records.
    laya_aggregation_agreement equal-weight mean vs token-weighted mean vs majority vote of Laya (recomputed):
                               agree -> pass, disagree -> flag, no Laya record -> not_evaluated. A diagnostic only
                               (v1.7.1): how Laya aggregates never blocks; G1 validates its official final output.
    Neither sub-check can fail G4 (never mandatory, never a correction towards the other model).
    comparable_opposite_direction = review (v1.2): an OPPOSITE direction where both signals describe the same thing (one
    event-company target, one label from Laya's three aggregations) is the material uncertainty
    material_sentiment_disagreement (REVIEW, extraction model re-examines).
    unexplained_disagreement = review (v1.4): so is every other disagreement that the article's own targets do not
    explain (see explain_disagreement). An explained one is recorded and does not block. No prediction is changed.
    unexplained_disagreement = context | advisory (v1.5): assess_cross_scope decides between REVIEW and PASS with the
    non-blocking warning cross_scope_disagreement_warning; it then also replaces comparable_opposite_direction.
    advisory (v1.6, default): a disagreement is never a finding. Every unit is compared on its own, mixed news included,
    and gets the flag of its type. Separate from Laya, a quote whose figures contradict the unit's own sentiment is
    event_sentiment_contradicted_by_quote (REVIEW), whether or not the two models agree."""
    gc = _gcfg(cfg, "G4_independent_signals")
    policy = gc.get("unexplained_disagreement", "flag")
    review = policy != "flag"
    flags, errs, uncertain = [], [], []
    details: dict[str, Any] = {"levels": "Laya article-level vs LLM event/company-level"}
    sub: dict[str, str] = {}
    diag = laya_diagnostics(packet.laya) if packet.laya is not None else None
    if diag is None:
        sub["laya_aggregation_agreement"] = "not_evaluated: no Laya output for this article"
        if ctx.get("laya_supplied"):
            flags.append("laya_record_missing")      # a Laya file was supplied but has no record for this article
            if review and not _gcfg(cfg, "G1_schema").get("laya_required"):          # else G1 reports it
                uncertain.append(_err("missing_laya_record", "E1", "laya",
                                      "Laya output was supplied for this run but not for this article: no traceable "
                                      "article probabilities", kind=MISSING_INFORMATION))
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
        pols = (ctx.get("article_polarities") or {}).get(str(packet.article_id))
        advisory = policy == "advisory"
        mixed = not advisory and gc.get("compare_only_single_direction_articles", True) and pols is not None and len(pols) > 1
        stable = diag is not None and diag.get("methods_agree_recomputed") is True
        explained = explain_disagreement(packet, pol, lay, stable, ctx) if mixed else None
        if packet.laya is None:
            comparison = "not_evaluated: no Laya output for this article"
        elif lay is None or pol not in LAYA_LABELS or packet.laya.get("predicted_sentiment") != lay:
            comparison = "not_evaluated: a signal is invalid (see G1)"
        elif mixed and (lay == pol or explained or not review):
            comparison = "not_comparable: the article has targets with different polarities (mixed news)"
            details.update({"laya_label": lay, "llm_polarity": pol})
            if lay != pol:
                details["disagreement"] = {"status": "explained" if explained else "unexplained", **(explained or {})}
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
            single = (ctx.get("article_targets") or {}).get(str(packet.article_id)) == 1
            details["article_level_comparable"] = single and stable
            if comparison != "agree":
                details["disagreement"] = {"status": "unexplained"}
            if advisory:
                details["disagreement_type"] = classify_disagreement(pol, lay)
                if comparison != "agree":
                    details["disagreement"] = {"status": "advisory", "policy": policy}
                    flags.append("cross_scope_disagreement_warning")
            elif comparison != "agree" and policy == "context":
                a = assess_cross_scope(packet, pol, lay, policy, cfg, ctx)
                details["disagreement"] = {"status": "material" if a["material"] else "warning", "policy": policy, **a}
                if a["material"]:
                    uncertain.append(_err(
                        "material_sentiment_disagreement", "E3", "sentiment_polarity",
                        f"extraction model (event-company): {pol}; Laya (whole article): {lay}; {a['basis']}. Neither is "
                        "ground truth", kind=UNCERTAIN))
                else:
                    flags.append("cross_scope_disagreement_warning")
            elif comparison == "opposite" and single and stable:
                if gc.get("comparable_opposite_direction") == "review":
                    uncertain.append(_err(
                        "material_sentiment_disagreement", "E3", "sentiment_polarity",
                        f"extraction model: {pol}; Laya: {lay} (all three aggregations). The article has one event and "
                        "one company, so both describe the same news; neither is ground truth", kind=UNCERTAIN))
            elif comparison != "agree" and review:
                uncertain.append(_err(
                    "material_sentiment_disagreement", "E3", "sentiment_polarity",
                    f"extraction model (event-company): {pol}; Laya (whole article): {lay}. The article's other targets "
                    "do not explain the difference; neither is ground truth", kind=UNCERTAIN))
        if advisory and pol in LAYA_LABELS and gc.get("quote_contradicts_sentiment", "off") == "review":
            logic = _g5_rule_engine(packet, cfg, ctx)
            if logic.errors:                                                    # hard contradictions only
                details["quote_contradiction"] = logic.details.get("rules_fired") or []
                uncertain.append(_err("event_sentiment_contradicted_by_quote", "E3", "sentiment_polarity",
                                      f"the figures in the quote contradict the event sentiment {pol}", kind=UNCERTAIN))
    elif packet.record_kind == COMPANY:
        comparison = "not_evaluated: no valid company target (see G1)"
    else:
        comparison = "not_applicable: article-level record has no LLM company sentiment"
    for key, text in (("same_passage_conflict", "one passage is given two sentiments for one company"),
                      ("cross_article_conflict", "one transaction is given opposite sentiments in several articles")):
        other = (ctx.get(key) or {}).get(packet.packet_id)
        if other and gc.get(key, "off") == "review":
            details[key] = other
            uncertain.append(_err("inconsistent_event_sentiment", "E3", "sentiment_polarity",
                                  f"{text}: {', '.join(other)}", kind=UNCERTAIN))
    sub["cross_model_agreement"] = {"agree": "pass", "opposite": "flag", "neutral_vs_directional": "flag"}.get(
        comparison, "not_applicable" if comparison.startswith("not_comparable") else comparison)
    if comparison.startswith("not_comparable"):
        sub["cross_model_agreement"] = "not_applicable: " + comparison.split(": ", 1)[1]
    details["llm_laya_comparison"] = comparison
    details["subchecks"] = {k: sub[k] for k in G4_SUBCHECKS}
    st = None if errs else _g4_overall(sub)
    return _result("G4", "G4_independent_signals", cfg, errs + uncertain, flags, details, st)


# ----------------------------------------------------------------------------- G5
def g5_financial_logic(packet, cfg: dict, ctx: dict) -> GuardrailResult:
    """DEFERRED in production config (enabled: false -> run_guardrails reports DISABLED, nothing executed).
    The context-aware rule engine is preserved for the future research phase and only runs when a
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
    m_ = mention_matcher(ctx, cfg)
    aliases = m_.names(cid) if m_ is not None else None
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
            "threshold": gc["min_confidence"],
            "threshold_provisional": "guardrails.G6_confidence.min_confidence" in (cfg.get("provisional_values") or ()),
            "note": "raw LLM confidence is self-reported, not calibrated accuracy; diagnostics are informational"}
    ci = packet.article_confidence or {}
    diag.update(confidence_scope=ci.get("scope", "article"), confidence_source=ci.get("source"))
    if packet.record_kind not in EVENT_KINDS or packet.event is None:
        return _result("G6", "G6_confidence", cfg, [], status=S.NOT_APPLICABLE,
                       details={**diag, "reason": "no LLM event prediction (Laya-only record)"})
    conf = ci.get("value")       # one confidence per article (v0.8): given, or the mean over distinct events
    if not in_unit_interval(conf):
        return _result("G6", "G6_confidence", cfg, [], status=S.NOT_EVALUATED,
                       details={**diag, "reason": "no valid article-level confidence; see G1"})
    calibrated = float(conf)          # calibration: none -> identity; flagged as uncalibrated
    details = {**diag, "llm_confidence": float(conf), "raw_confidence": float(conf),
               "calibrated_confidence": calibrated, "calibrated": gc.get("calibration", "none") != "none"}
    errs = []
    if calibrated < gc["min_confidence"]:
        errs.append(_err("low_confidence", "E4", "confidence",
                         f"article confidence {calibrated:.3f} < provisional threshold {gc['min_confidence']}"))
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
        expected, cal, unverified_days = None, ctx.get("trading_calendar"), set()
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
                    unverified_days = set(eff.skipped_unverified_days or ())
            if pub is not None and eff.basis == "timestamp_before_cutoff":
                # Routed to the same session by the decision cutoff, but published after that session's verified
                # close (e.g. Ramadan hours): recorded for the Quant Layer; the routing rule itself is not changed.
                close = cal.get_session_close(eff.effective_trade_date)
                if close is not None and not cal.session_hours_provisional(eff.effective_trade_date) and pub >= close:
                    flags.append("published_after_session_close")
                    if gc.get("published_after_session_close", "flag") == "review" \
                            and parse_date(packet.article.get("effective_trade_date")) == eff.effective_trade_date:
                        errs.append(_err("effective_date_after_close", "E5", "effective_trade_date",
                                         f"published after the {close.isoformat()} close of its own effective session",
                                         kind=UNCERTAIN))
                    details["calendar"]["session_close"] = close.isoformat()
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
            if etd < bound and etd >= lower and etd.isoformat() in unverified_days:
                # The calendar skipped this weekday only because no session was observed; it is not a verified
                # holiday, so the assignment may be valid: recorded as unverified, never a look-ahead error.
                flags.append("effective_date_session_unverified")
            elif etd < bound:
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


def run_guardrails(packet, cfg: dict, ctx: dict, only: tuple | None = None) -> list[GuardrailResult]:
    out = []
    for name, key, fn in GUARDRAILS:
        if only and name not in only:
            continue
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
