"""Load and validate the Evaluation Layer configuration (config/nlp/evaluation_layer.yaml)."""
from __future__ import annotations

import copy
import csv
import hashlib
import json
import re
from pathlib import Path
from typing import Any

import yaml

from egx_mi.nlp.evaluation_layer.contracts import LEGACY_INDIRECT_EVENT_TYPES

DEFAULT_CONFIG_PATH = Path(__file__).resolve().parents[4] / "config" / "nlp" / "evaluation_layer.yaml"

# Official PoC company names and tickers (Company Master export, table companies). Read for external output only.
COMPANY_REFERENCE_PATH = DEFAULT_CONFIG_PATH.with_name("poc_company_reference.csv")

GUARDRAIL_KEYS = (
    "G1_schema", "G2_target_grounding", "G3_evidence_grounding", "G4_independent_signals",
    "G5_financial_logic", "G6_confidence", "G7_temporal_and_duplicates", "G8_monitoring",
)
NEVER_MANDATORY = ("G4_independent_signals", "G8_monitoring")
GUARDRAIL_NAMES = tuple(k.split("_")[0] for k in GUARDRAIL_KEYS)
RECORD_KINDS = ("event_company", "article_sentiment")
# Configuration of the removed Indirect News path. Direct-only PoC: refused, never ignored.
REMOVED_TOP_LEVEL_KEYS = ("news_origins", "indirect_upstream")
# The temporary simulation-testing mode was removed: such settings are refused, never ignored.
REMOVED_SIMULATION_KEYS = ("simulation_testing",)
REMOVED_PROFILE_KEYS = ("origin_values", "news_types", "require_empty_companies", "relations", "impact_subjects",
                        "sentiment_intensity_kind", "sentiment_intensities", "intensity_numeric_map",
                        "empty_companies_allowed_for", "normalized_input", "required_top_level_fields",
                        "testing_only")


class ConfigError(ValueError):
    """The configuration file is missing, unreadable or inconsistent."""


def _require(cond: bool, msg: str) -> None:
    if not cond:
        raise ConfigError(msg)


def _is_hhmm(v: Any) -> bool:
    parts = str(v or "").split(":")
    return len(parts) == 2 and all(p.isdigit() for p in parts) and int(parts[0]) < 24 and int(parts[1]) < 60


def _is_number(x: Any) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def poc_company_ids(cfg: dict) -> list[str]:
    """The complete, fixed company universe of the PoC (config). The same list applies to every article."""
    return [c["company_id"] for c in cfg["guardrails"]["G2_target_grounding"].get("poc_company_universe") or []]


def poc_company_reference(cfg: dict) -> dict[str, dict]:
    """company_id -> {"ticker", "company_name"} of the PoC companies, in the order of the configured universe."""
    with COMPANY_REFERENCE_PATH.open(encoding="utf-8-sig", newline="") as fh:
        rows = {r["company_id"]: {"ticker": r["ticker"], "company_name": r["company_name"]} for r in csv.DictReader(fh)}
    out = {}
    for c in cfg["guardrails"]["G2_target_grounding"].get("poc_company_universe") or []:
        r = rows.get(c["company_id"])
        _require(bool(r and r["company_name"] and r["ticker"] == c.get("ticker")),
                 f"{COMPANY_REFERENCE_PATH.name} has no name, or another ticker, for {c['company_id']}")
        out[c["company_id"]] = r
    return out


def validate_config(cfg: Any) -> dict:
    _require(isinstance(cfg, dict), "config must be a mapping")
    for key in ("config_version", "active_schema_profile", "schema_profiles", "guardrails", "decision"):
        _require(key in cfg, f"config is missing '{key}'")
    profiles = cfg["schema_profiles"]
    _require(isinstance(profiles, dict) and profiles, "schema_profiles must be a non-empty mapping")
    _require(cfg["active_schema_profile"] in profiles,
             f"active_schema_profile '{cfg['active_schema_profile']}' is not defined")
    for key in REMOVED_TOP_LEVEL_KEYS:
        _require(key not in cfg, f"'{key}' belongs to the removed Indirect News path: the Evaluation Layer is "
                                 "Direct-only (v0.6)")
    for key in REMOVED_SIMULATION_KEYS:
        _require(key not in cfg, f"'{key}' belonged to the removed simulation-testing mode: simulated or transformed "
                                 "inputs are always rejected (input_provenance)")
    prov = cfg.get("input_provenance") or {}
    markers = prov.get("rejected_model_markers")
    _require(isinstance(markers, list) and markers and all(isinstance(m, str) and m.strip() for m in markers),
             "input_provenance.rejected_model_markers must be a non-empty list of strings")
    for name, prof in profiles.items():
        _require(isinstance(prof, dict), f"profile {name} must be a mapping")
        for k in ("event_types", "event_statuses", "time_horizons", "impact_scopes", "sentiment_polarities",
                  "required_event_fields", "required_company_fields"):
            _require(k in prof, f"profile {name} is missing '{k}'")
        bad = [k for k in REMOVED_PROFILE_KEYS if k in prof]
        _require(not bad, f"profile {name} uses removed schema options {bad}: one Direct-only contract (v0.6)")
        legacy = sorted(set(prof["event_types"]) & set(LEGACY_INDIRECT_EVENT_TYPES))
        _require(not legacy, f"profile {name}: event types {legacy} belong to the removed Indirect News path")
        _require(list(prof["impact_scopes"]) == ["firm_level"],
                 f"profile {name}: impact_scopes must be [firm_level] (Direct-only PoC)")
        _require(prof.get("confidence_scope", "article") == "article",
                 f"profile {name}: confidence_scope must be 'article' (one confidence per article, v0.8)")
        _require("confidence" not in prof["required_event_fields"],
                 f"profile {name}: confidence is article-level (v0.8), not a required event field")
        _require(prof.get("input_intensity_convention", "signed") in ("signed", "unsigned"),
                 f"profile {name}: input_intensity_convention must be signed or unsigned")
    g = cfg["guardrails"]
    _require(isinstance(g, dict), "guardrails must be a mapping")
    for key in GUARDRAIL_KEYS:
        _require(key in g and isinstance(g[key], dict), f"guardrails.{key} is missing")
        _require(isinstance(g[key].get("enabled"), bool), f"guardrails.{key}.enabled must be true/false")
        _require(isinstance(g[key].get("mandatory"), bool), f"guardrails.{key}.mandatory must be true/false")
    for key in NEVER_MANDATORY:
        _require(not g[key]["mandatory"],
                 f"guardrails.{key} cannot be mandatory (architecture: flag/logging only)")
    _require(g["G8_monitoring"]["enabled"], "G8_monitoring must stay enabled (traceability)")
    _require(isinstance(g["G1_schema"].get("laya_required", False), bool), "G1 laya_required must be true/false")
    gen = g["G1_schema"].get("generation_completeness") or {}
    _require(gen.get("empty_events_policy", "review") in ("review", "pass"),
             "G1 generation_completeness.empty_events_policy must be review or pass")
    _require(gen.get("event_loss_policy", "hold") in ("hold", "note"),
             "G1 generation_completeness.event_loss_policy must be hold or note")
    uni = g["G2_target_grounding"].get("poc_company_universe")
    ids = [c.get("company_id") for c in uni if isinstance(c, dict)] if isinstance(uni, list) else []
    _require(ids and len(ids) == len(uni) == len(set(ids)) and all(re.fullmatch(r"EGXCO_[A-Z0-9]{12}", str(i)) for i in ids),
             "G2 poc_company_universe must list the PoC companies once each, with canonical company_id values")
    ea = g["G2_target_grounding"].get("evidence_attribution") or {}
    _require(isinstance(ea.get("enabled", False), bool), "G2 evidence_attribution.enabled must be true/false")
    for k in ("contextual_references", "market_wide_terms"):
        _require(not ea.get("enabled") or (isinstance(ea.get(k), list) and ea[k]
                                           and all(isinstance(x, str) and x.strip() for x in ea[k])),
                 f"G2 evidence_attribution.{k} must be a non-empty list of strings")
    for k in ("transaction_terms", "comparison_terms", "implied_subject_verbs", "market_list_terms",
              "company_action_terms", "profit_taking_terms"):
        v = ea.get(k, [])
        _require(isinstance(v, list) and all(isinstance(x, str) and x.strip() for x in v),
                 f"G2 evidence_attribution.{k} must be a list of strings")
    _require(g["G4_independent_signals"].get("comparable_opposite_direction", "flag") in ("review", "flag"),
             "G4 comparable_opposite_direction must be review or flag")
    _require(g["G4_independent_signals"].get("unexplained_disagreement", "flag")
             in ("review", "context", "advisory", "flag"),
             "G4 unexplained_disagreement must be review, context, advisory or flag")
    for gk, k in (("G4_independent_signals", "same_passage_conflict"),
                  ("G4_independent_signals", "cross_article_conflict"),
                  ("G4_independent_signals", "unsupported_negative_article_label"),
                  ("G4_independent_signals", "quote_contradicts_sentiment"),
                  ("G7_temporal_and_duplicates", "published_after_session_close")):
        _require(g[gk].get(k, "off") in ("review", "flag", "off"), f"{gk[:2]} {k} must be review, flag or off")
    cues = g["G3_evidence_grounding"].get("event_label_cues") or {}
    _require(isinstance(cues, dict) and all(isinstance(v, list) and v and all(isinstance(x, str) and x.strip()
                                                                              for x in v) for v in cues.values()),
             "G3 event_label_cues must map event types to non-empty lists of words")
    tol = g["G1_schema"].get("probability_sum_tolerance")
    _require(_is_number(tol) and 0 <= tol < 1, "G1 probability_sum_tolerance must be in [0, 1)")
    mc = g["G6_confidence"].get("min_confidence")
    _require(_is_number(mc) and 0 <= mc <= 1, "G6 min_confidence must be in [0, 1]")
    pl = g["G3_evidence_grounding"].get("pass_levels")
    _require(isinstance(pl, list) and pl and set(pl) <= {"exact", "normalized", "loose", "segmented"},
             "G3 pass_levels must be a non-empty subset of exact, normalized, loose, segmented "
             "(approximate never certifies a quotation)")
    g5 = g["G5_financial_logic"]
    if g5.get("status") == "deferred":
        _require(not g5["enabled"] and not g5["mandatory"] and not g5.get("affects_decision", False),
                 "G5 is deferred: enabled, mandatory and affects_decision must all be false")
    _require("scope_grounding" not in g["G2_target_grounding"],
             "G2 scope_grounding belonged to the removed Indirect News path: G2 is company/entity grounding only")
    mec = g["G3_evidence_grounding"].get("min_evidence_chars")
    _require(isinstance(mec, int) and not isinstance(mec, bool) and mec >= 0,
             "G3 min_evidence_chars must be a non-negative integer")
    cutoff = str(g["G7_temporal_and_duplicates"].get("session_cutoff_local", ""))
    _require(_is_hhmm(cutoff), "G7 session_cutoff_local must look like HH:MM")
    _require(g["G7_temporal_and_duplicates"].get("date_only_policy", "next_session") in ("next_session", "flag"),
             "G7 date_only_policy must be next_session or flag")
    app = cfg.get("guardrail_applicability") or {}
    _require(isinstance(app, dict), "guardrail_applicability must be a mapping")
    for kind, rules in app.items():
        _require(kind in RECORD_KINDS, f"guardrail_applicability: unknown record kind {kind!r}")
        for gname, rule in (rules or {}).items():
            _require(gname in GUARDRAIL_NAMES, f"guardrail_applicability.{kind}: unknown guardrail {gname!r}")
            _require(rule in ("mandatory", "optional", "not_applicable"),
                     f"guardrail_applicability.{kind}.{gname} must be mandatory, optional or not_applicable")
            _require(not (gname in ("G4", "G8") and rule == "mandatory"),
                     f"guardrail_applicability.{kind}.{gname} cannot be mandatory")
        _require((rules or {}).get("G8") != "not_applicable", f"guardrail_applicability.{kind}: G8 must stay")
    cal = cfg.get("trading_calendar") or {}
    _require(cal.get("source", "none") in ("none", "csv"), "trading_calendar.source must be none or csv")
    rc = cal.get("ranking_cutoff")
    _require(rc is None or str(rc) == cutoff,
             f"trading_calendar.ranking_cutoff {rc!r} must equal G7 session_cutoff_local {cutoff!r} (one decision "
             "cutoff)")
    for h in cal.get("session_hours") or []:
        _require(isinstance(h, dict) and all(_is_hhmm(h.get(k)) for k in ("open", "close")),
                 f"trading_calendar.session_hours entry {h!r} needs open and close as HH:MM")
    if cal.get("source") == "csv":
        _require(bool(cal.get("csv_path")), "trading_calendar.csv_path is required when source is csv")
    d = cfg["decision"]
    mca = d.get("max_correction_attempts")
    _require(isinstance(mca, int) and not isinstance(mca, bool) and mca >= 0,
             "decision.max_correction_attempts must be a non-negative integer")
    _require(isinstance(d.get("allow_review_to_level2"), bool), "decision.allow_review_to_level2 must be true/false")
    _require(isinstance(d.get("article_release_protection", True), bool),
             "decision.article_release_protection must be true/false")
    fb = cfg.get("feedback_layer")
    if fb is not None:          # v0.9 Feedback Layer / Loop 1
        _require(isinstance(fb, dict) and isinstance(fb.get("enabled"), bool), "feedback_layer.enabled must be true/false")
        mpo = fb.get("min_pattern_occurrences", 3)
        _require(isinstance(mpo, int) and not isinstance(mpo, bool) and mpo >= 1,
                 "feedback_layer.min_pattern_occurrences must be a positive integer")
        _require(_is_number(fb.get("correction_timeout_s", 600)) and fb.get("correction_timeout_s", 600) > 0,
                 "feedback_layer.correction_timeout_s must be a positive number")
        _require(mca <= 2, "decision.max_correction_attempts must be <= 2 (architecture: Loop 1 allows at most two "
                           "correction attempts)")
        caps = fb.get("correction_capabilities") or {}
        _require(isinstance(caps, dict), "feedback_layer.correction_capabilities must be a mapping")
        for name, c in caps.items():
            _require(isinstance(c, dict) and isinstance(c.get("supports_correction"), bool),
                     f"feedback_layer.correction_capabilities.{name}.supports_correction must be true/false")
        l2 = fb.get("loop2")
        if l2 is not None:      # Feedback Loop 2
            _require(isinstance(l2, dict), "feedback_layer.loop2 must be a mapping")
            md = l2.get("pattern_min_distinct_articles", 3)
            _require(isinstance(md, int) and not isinstance(md, bool) and md >= 2,
                     "feedback_layer.loop2.pattern_min_distinct_articles must be an integer >= 2 (one article is "
                     "never a pattern)")
            mf = l2.get("pattern_min_frequency", 0.0)
            _require(_is_number(mf) and 0 <= mf <= 1, "feedback_layer.loop2.pattern_min_frequency must be in [0, 1]")
            rel = l2.get("release") or {}
            _require(rel.get("require_verified_labels", True) is True,
                     "feedback_layer.loop2.release.require_verified_labels must stay true: guardrail metrics are not "
                     "accuracy")
            srcs = set((l2.get("training") or {}).get("accepted_label_sources") or [])
            _require(srcs <= {"gold", "silver", "verified_correction"},
                     "feedback_layer.loop2.training.accepted_label_sources: only gold, silver (approved) and "
                     "verified_correction are allowed")
    return cfg


def config_hash(cfg: dict) -> str:
    blob = json.dumps(cfg, sort_keys=True, ensure_ascii=False, default=str).encode("utf-8")
    return hashlib.sha256(blob).hexdigest()[:16]


def load_config(path: str | Path | None = None, overrides: dict | None = None) -> dict:
    """Read, merge overrides into, and validate the YAML config. Raises ConfigError."""
    p = Path(path) if path else DEFAULT_CONFIG_PATH
    try:
        text = p.read_text(encoding="utf-8")
    except OSError as exc:
        raise ConfigError(f"cannot read config {p}: {exc}") from exc
    try:
        cfg = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise ConfigError(f"config {p} is not valid YAML: {exc}") from exc
    cfg = copy.deepcopy(cfg)
    if overrides:
        _deep_merge(cfg, overrides)
    validate_config(cfg)
    cfg["_config_hash"] = config_hash({k: v for k, v in cfg.items() if not k.startswith("_")})
    cfg["_config_path"] = str(p)
    return cfg


def _deep_merge(base: dict, extra: dict) -> None:
    for k, v in extra.items():
        if isinstance(v, dict) and isinstance(base.get(k), dict):
            _deep_merge(base[k], v)
        else:
            base[k] = v


def active_profile(cfg: dict) -> dict:
    return cfg["schema_profiles"][cfg["active_schema_profile"]]

