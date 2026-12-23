"""Load and validate the Evaluation Layer configuration (config/nlp/evaluation_layer.yaml)."""
from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path
from typing import Any

import yaml

DEFAULT_CONFIG_PATH = Path(__file__).resolve().parents[4] / "config" / "nlp" / "evaluation_layer.yaml"

GUARDRAIL_KEYS = (
    "G1_schema", "G2_target_grounding", "G3_evidence_grounding", "G4_independent_signals",
    "G5_financial_logic", "G6_confidence", "G7_temporal_and_duplicates", "G8_monitoring",
)
NEVER_MANDATORY = ("G4_independent_signals", "G8_monitoring")
GUARDRAIL_NAMES = tuple(k.split("_")[0] for k in GUARDRAIL_KEYS)
RECORD_KINDS = ("event_company", "event_scope", "article_sentiment")


class ConfigError(ValueError):
    """The configuration file is missing, unreadable or inconsistent."""


def _require(cond: bool, msg: str) -> None:
    if not cond:
        raise ConfigError(msg)


def _is_number(x: Any) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def validate_config(cfg: Any) -> dict:
    _require(isinstance(cfg, dict), "config must be a mapping")
    for key in ("config_version", "active_schema_profile", "schema_profiles", "guardrails", "decision"):
        _require(key in cfg, f"config is missing '{key}'")
    profiles = cfg["schema_profiles"]
    _require(isinstance(profiles, dict) and profiles, "schema_profiles must be a non-empty mapping")
    _require(cfg["active_schema_profile"] in profiles,
             f"active_schema_profile '{cfg['active_schema_profile']}' is not defined")
    for name, prof in profiles.items():
        _require(isinstance(prof, dict), f"profile {name} must be a mapping")
        for k in ("event_types", "time_horizons", "sentiment_polarities", "sentiment_intensity_kind",
                  "required_event_fields", "required_company_fields"):
            _require(k in prof, f"profile {name} is missing '{k}'")
        _require(prof["sentiment_intensity_kind"] in ("categorical", "numeric"),
                 f"profile {name}: sentiment_intensity_kind must be categorical or numeric")
        if prof["sentiment_intensity_kind"] == "categorical":
            _require(isinstance(prof.get("sentiment_intensities"), list),
                     f"profile {name}: categorical intensity needs sentiment_intensities")
    sim = cfg.get("simulation_testing") or {}
    _require(isinstance(sim.get("enabled", False), bool), "simulation_testing.enabled must be true/false")
    act = profiles[cfg["active_schema_profile"]]
    if act.get("testing_only"):
        _require(sim.get("enabled") is True,
                 f"schema profile '{cfg['active_schema_profile']}' is testing_only: it can be activated only "
                 "together with simulation_testing.enabled: true")
    reserved = sim.get("reserved_temporary_values") or {}
    _require(isinstance(reserved, dict), "simulation_testing.reserved_temporary_values must be a mapping")
    for name, prof in profiles.items():
        if prof.get("testing_only"):
            continue
        for k, vals in reserved.items():
            used = set(prof.get(k) or []) | {v for ov in (prof.get("origin_values") or {}).values()
                                             if isinstance(ov, dict) for v in ov.get(k) or []}
            bad = sorted(used & set(vals or []))
            _require(not bad, f"profile {name} is not testing_only but uses the reserved temporary {k} {bad}: "
                              "temporary testing values cannot become production values")
    for name, prof in profiles.items():
        for o, vals in (prof.get("origin_values") or {}).items():
            _require(o in (cfg.get("news_origins") or {}), f"profile {name}: origin_values.{o} is not a news origin")
            _require(isinstance(vals, dict), f"profile {name}: origin_values.{o} must be a mapping")
            for k in ("event_types", "impact_scopes"):
                if k in vals:
                    _require(set(vals[k]) <= set(prof.get(k) or []),
                             f"profile {name}: origin_values.{o}.{k} must be a subset of {k}")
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
    origins = cfg.get("news_origins")
    _require(isinstance(origins, dict) and origins, "news_origins must be a non-empty mapping")
    for o, rules in origins.items():
        _require(isinstance(rules, dict), f"news_origins.{o} must be a mapping")
    if any((r or {}).get("requires_upstream") for r in origins.values()):
        up = cfg.get("indirect_upstream") or {}
        _require(isinstance(up.get("scopes"), list) and up["scopes"], "indirect_upstream.scopes is required")
    sg = g["G2_target_grounding"].get("scope_grounding") or {}
    _require(sg.get("unverified_policy", "review") in ("review", "flag"),
             "G2 scope_grounding.unverified_policy must be review or flag")
    _require(sg.get("status", "deferred") in ("deferred", "research"),
             "G2 scope_grounding.status must be deferred or research")
    _require(not (sg.get("status", "deferred") == "deferred" and sg.get("enabled", False)),
             "G2 scope_grounding is deferred (not an approved requirement): enabled must be false")
    mec = g["G3_evidence_grounding"].get("min_evidence_chars")
    _require(isinstance(mec, int) and not isinstance(mec, bool) and mec >= 0,
             "G3 min_evidence_chars must be a non-negative integer")
    cutoff = str(g["G7_temporal_and_duplicates"].get("session_cutoff_local", ""))
    parts = cutoff.split(":")
    _require(len(parts) == 2 and all(p.isdigit() for p in parts) and int(parts[0]) < 24 and int(parts[1]) < 60,
             "G7 session_cutoff_local must look like HH:MM")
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
    if cal.get("source") == "csv":
        _require(bool(cal.get("csv_path")), "trading_calendar.csv_path is required when source is csv")
    d = cfg["decision"]
    mca = d.get("max_correction_attempts")
    _require(isinstance(mca, int) and not isinstance(mca, bool) and mca >= 0,
             "decision.max_correction_attempts must be a non-negative integer")
    _require(isinstance(d.get("allow_review_to_level2"), bool), "decision.allow_review_to_level2 must be true/false")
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


def origin_profile(cfg: dict, origin) -> dict:
    """Active profile with its origin-specific values (origin_values[origin]) applied on top."""
    prof = active_profile(cfg)
    extra = (prof.get("origin_values") or {}).get(origin) or {}
    return {**prof, **extra} if extra else prof


def is_simulation_run(cfg: dict) -> bool:
    return bool(active_profile(cfg).get("testing_only")) and bool((cfg.get("simulation_testing") or {}).get("enabled"))
