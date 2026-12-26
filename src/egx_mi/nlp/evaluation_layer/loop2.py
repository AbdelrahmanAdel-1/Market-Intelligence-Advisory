"""Feedback Loop 2: systematic pattern analysis and improvement routing (architecture Figure 3, G + H).

Loop 1 corrects the current prediction; Loop 2 looks at the accumulated Feedback Repository to improve FUTURE NLP
Level 1 runs. Workflow:

    Feedback Repository -> ingest -> pattern analysis -> root cause / improvement routing
        -> Component G (prompt_optimization.py) and/or Component H (fine_tuning.py)
        -> independent validation -> release decision (release.py)

A pattern is a *candidate* until a person verifies it. Repetition alone is not proof of a model defect: every
pattern carries its denominator, frequency, responsible component, root-cause certainty, versions and time spread,
and infrastructure / upstream / reference-data patterns never become fine-tuning candidates. Synthetic records are
excluded unless an isolated test asks for them.
"""
from __future__ import annotations

import hashlib
from collections import Counter, defaultdict
from typing import Any

from . import taxonomy as tx
from .error_analysis import FAILURE_DROP_REASONS
from .feedback_repository import UNIFIED_KINDS

LOOP2_VERSION = "loop2-v1.2.0"
TARGETS = ("component_g", "component_h", "component_g_and_h", "entity_layer", "reference_data", "infrastructure",
           "upstream_model_owner", "human_verification", "evaluation_layer", "monitoring_only")
CERTAINTY_ORDER = ("undetermined", "possible", "probable", "confirmed")
MODEL_FIXABLE = {"recurring_structural_failure", "recurring_evidence_failure", "recurring_candidate_omission",
                 "recurring_alias_failure", "hidden_event_loss", "repeated_unsuccessful_correction"}


def _l2cfg(cfg: dict | None) -> dict:
    fl = (cfg or {}).get("feedback_layer") or {}
    d = {"pattern_min_distinct_articles": fl.get("min_pattern_occurrences", 3), "pattern_min_frequency": 0.0,
         "version_specific_ratio": 2.0}
    d.update(fl.get("loop2") or {})
    return d


def _pid(*parts: Any) -> str:
    return "pat-" + hashlib.sha256("|".join(map(str, parts)).encode()).hexdigest()[:12]


# ------------------------------------------------------------------------------------------- ingestion
def ingest(records: list[dict], *, include_synthetic: bool = False) -> dict:
    """Group repository records by lineage (article x model). Keeps original predictions, guardrail results,
    analyses, routes, correction history, outcomes, versions and verification status."""
    lin: dict[Any, dict] = {}
    # (lineage, input fingerprint) -> (model_version, prompt_version): errors of one version are never attributed to
    # another version of the same model. Records written before v1.1 have no fingerprint: the latest evaluation counts.
    block: dict[tuple, tuple] = {}
    counts = Counter()
    for r in records:
        if r.get("synthetic") and not include_synthetic:
            counts["synthetic_excluded"] += 1
            continue
        if r.get("kind") == "pattern_candidate" or not r.get("lineage_id"):
            continue
        if r.get("kind") in UNIFIED_KINDS:          # v1.3 records: long_term.py reads them; counted, not grouped here
            counts["synthetic" if r.get("synthetic") else "genuine"] += 1
            continue
        fp = (r.get("payload") or {}).get("input_fingerprint")
        if r.get("kind") == "evaluation":
            env = (r.get("payload") or {}).get("envelope") or {}
            for f in (fp, None):
                block[(r["lineage_id"], f)] = (env.get("model_version"), env.get("prompt_version"))
        version = block.get((r["lineage_id"], fp), block.get((r["lineage_id"], None)))
        L = lin.setdefault((r["lineage_id"], version), {"lineage_id": r["lineage_id"], "article_id": str(r.get("article_id")),
                                            "synthetic": bool(r.get("synthetic")), "analyses": [], "routes": [],
                                            "attempts": [], "comparisons": [], "outcome": None, "envelope": {},
                                            "article_meta": {}, "original_prediction": None, "reports": None,
                                            "verification_status": r.get("verification_status")})
        p, k = r.get("payload") or {}, r.get("kind")
        if k == "evaluation":
            L.update(envelope=p.get("envelope") or {}, article_meta=p.get("article_meta") or {},
                     original_prediction=p.get("original_prediction"), reports=p.get("reports"))
        elif k == "error_analysis":
            L["analyses"].append(p)
        elif k == "routing":
            L["routes"].append(p.get("routes") or [])
        elif k == "correction_attempt":
            L["attempts"].append(p)
        elif k == "comparison":
            L["comparisons"].append(p)
        elif k == "lineage_outcome":
            L["outcome"] = p
        if r.get("verification_status") not in (None, "unverified"):
            L["verification_status"] = r["verification_status"]
        counts["synthetic" if r.get("synthetic") else "genuine"] += 1
    for L in lin.values():
        env = L["envelope"]
        L["model_name"], L["model_version"] = env.get("model_name"), env.get("model_version")
        L["prompt_version"] = env.get("prompt_version")
        L["published_at"] = (L["article_meta"] or {}).get("published_at")
    return {"lineages": lin, "record_counts": dict(counts), "loop2_version": LOOP2_VERSION}


# ------------------------------------------------------------------------------------------- patterns
def _conservative(certs: list[str]) -> str:
    return min(certs, key=lambda c: CERTAINTY_ORDER.index(c) if c in CERTAINTY_ORDER else 0) if certs else "undetermined"


def _month(ts: Any) -> str:
    return str(ts)[:7] if ts else "unknown"


def analyze_patterns(records: list[dict], cfg: dict | None = None, *, include_synthetic: bool = False,
                     verifications: list[dict] | None = None, context: dict | None = None) -> dict:
    """Detect recurring patterns in the repository. ``verifications``: human pattern verifications
    ({pattern_key | pattern_id, verification_status: verified | rejected, verified_by}). ``context`` for improvement
    routing: {"rejected_g_patterns": set of pattern keys, "eligible_training_examples": int}."""
    c = _l2cfg(cfg)
    data = ingest(records, include_synthetic=include_synthetic)
    lins = list(data["lineages"].values())
    ver = {v.get("pattern_key") or v.get("pattern_id"): v for v in verifications or []}
    groups: dict[tuple, dict] = defaultdict(lambda: {"articles": set(), "occurrences": 0, "codes": Counter(),
                                                     "categories": set(), "certainty": [], "evidence": [],
                                                     "by_version": Counter(), "by_month": Counter(),
                                                     "finding_types": Counter()})
    denom_version: Counter = Counter()
    for L in lins:
        vkey = (L["model_name"], L["model_version"], L["prompt_version"])
        denom_version[vkey] += 1
        first = L["analyses"][0] if L["analyses"] else None
        for u in (first or {}).get("units", []):
            for e in u["errors"]:
                if not (e["blocking"] or e["terminal"]) or not e.get("systematic_pattern"):
                    continue
                g = groups[(e["systematic_pattern"], e["suspected_origin"], *vkey)]
                g["articles"].add(L["article_id"])
                g["occurrences"] += 1
                g["codes"][e["error_code"]] += 1
                g["categories"].add(e["taxonomy_category"])
                g["certainty"].append(e["root_cause_certainty"])
                g["finding_types"][e.get("finding_type") or "error"] += 1
                g["by_month"][_month(L["published_at"])] += 1
                if len(g["evidence"]) < 3:
                    g["evidence"].append({"article_id": L["article_id"], "code": e["error_code"],
                                          "evidence": (e.get("supporting_evidence") or [None])[0]})
        comp = (first or {}).get("completeness") or {}
        if comp.get("hidden_event_loss") and comp.get("failure_drops"):
            for stage in comp.get("drop_stages") or ["unknown"]:
                g = groups[("hidden_event_loss", stage, *vkey)]
                g["articles"].add(L["article_id"])
                g["occurrences"] += comp["failure_drops"]
                for d in comp.get("dropped") or []:
                    if d.get("reason") in FAILURE_DROP_REASONS:
                        g["codes"][d["reason"]] += 1
                g["categories"].add("E2")
                g["certainty"].append("probable" if comp.get("metadata_source") == "production" else "possible")
                g["by_month"][_month(L["published_at"])] += 1
                g.setdefault("metadata_sources", set()).add(comp.get("metadata_source"))
                if len(g["evidence"]) < 3:
                    g["evidence"].append({"article_id": L["article_id"], "code": "hidden_event_loss",
                                          "evidence": f"{comp['failure_drops']} candidate(s) dropped at {stage}"})
        out = L["outcome"] or {}
        if out.get("stop_reason") in ("no_progress", "budget_exhausted", "integrity_violation"):
            for code in out.get("targeted_codes") or []:
                g = groups[("repeated_unsuccessful_correction", "originating_model", *vkey)]
                g["articles"].add(L["article_id"])
                g["occurrences"] += 1
                g["codes"][code] += 1
                g["categories"].add(tx.lookup(code)["category"])
                g["certainty"].append("probable")
                g["by_month"][_month(L["published_at"])] += 1
    with_completeness = sum(bool(((L["analyses"] or [{}])[0].get("completeness") or {}).get("available")) for L in lins)
    corrected = sum(bool(L["attempts"]) for L in lins)
    patterns, below = [], []
    for (pat, origin, model, mver, pver), g in sorted(groups.items(), key=lambda x: tuple(map(str, x[0]))):
        denom = {"hidden_event_loss": with_completeness, "repeated_unsuccessful_correction": corrected}.get(
            pat, denom_version[(model, mver, pver)])
        n = len(g["articles"])
        freq = n / denom if denom else None
        key = f"{pat}|{origin}|{model}|{mver}|{pver}"
        row = {"pattern_id": _pid(key), "pattern_key": key, "pattern": pat, "category": "E6",
               "base_categories": sorted(g["categories"]), "error_codes": dict(g["codes"]),
               "responsible_component": origin, "root_cause_certainty": _conservative(g["certainty"]),
               "certainty_distribution": dict(Counter(g["certainty"])),
               "supporting_article_ids": sorted(g["articles"], key=lambda x: (len(x), x)), "occurrences": g["occurrences"],
               "distinct_articles": n, "applicable_denominator": denom, "frequency": freq,
               # "rule_confirmed": found by a deterministic rule, not verified by a person; kept apart from open suspicions
               "evidence_status": ("rule_confirmed_errors" if not set(g["finding_types"]) - {"error"} else
                                   "unverified_suspicions" if "error" not in g["finding_types"] else "mixed"),
               "finding_types": dict(g["finding_types"]),
               "model_name": model, "model_version": mver, "prompt_version": pver,
               "temporal_distribution": dict(sorted(g["by_month"].items())),
               "representative_evidence": g["evidence"],
               "metadata_sources": sorted(x for x in g.get("metadata_sources", set()) if x)}
        if n >= c["pattern_min_distinct_articles"] and (freq or 0) >= c["pattern_min_frequency"]:
            v = ver.get(key) or ver.get(row["pattern_id"])
            row["status"] = ("verified" if v and v.get("verification_status") == "verified" else
                             "rejected_by_reviewer" if v and v.get("verification_status") == "rejected" else "candidate")
            row["verification"] = v
            row["improvement"] = improvement_route(row, context)
            row["verification_requirements"] = verification_requirements(row)
            patterns.append(row)
        else:
            below.append({"pattern_key": key, "distinct_articles": n, "applicable_denominator": denom})
    _version_specific(patterns, c["version_specific_ratio"])
    return {"loop2_version": LOOP2_VERSION, "record_counts": data["record_counts"], "lineages": len(lins),
            "thresholds": {k: c[k] for k in ("pattern_min_distinct_articles", "pattern_min_frequency")},
            "patterns": patterns, "below_threshold": below, "observations": _observations(lins),
            "temporal_trends": _temporal(lins)}


def _observations(lins: list[dict]) -> list[dict]:
    """Informational observations of the first evaluation, counted apart from errors: they are no patterns, no evidence
    of an error and never reach Component G or H. Compatibility notes are one aggregated line each."""
    groups: dict[tuple, dict] = defaultdict(lambda: {"articles": set(), "occurrences": 0, "examples": []})
    units = 0

    def add(kind, name, aid):
        g = groups[(kind, name)]
        g["articles"].add(aid)
        g["occurrences"] += 1
        if len(g["examples"]) < 3 and aid not in g["examples"]:
            g["examples"].append(aid)
    for L in lins:
        first = L["analyses"][0] if L["analyses"] else {}
        for u in first.get("units", []):
            units += 1
            for o in u.get("observations") or []:
                add("compatibility" if tx.is_compatibility_flag(o["flag"]) else "observation", o["flag"], L["article_id"])
            for f in u.get("compatibility_notes") or []:
                add("compatibility", f, L["article_id"])
        for f in (first.get("generation") or {}).get("missing_metadata") or []:
            add("missing_metadata", f, L["article_id"])
    articles = len({L["article_id"] for L in lins})
    return [{"kind": k, "name": n, "distinct_articles": len(g["articles"]), "occurrences": g["occurrences"],
             "applicable_denominator": {"articles": articles, "units": units},
             "article_frequency": len(g["articles"]) / articles, "examples": g["examples"],
             "evidence_status": "informational", "destination": "extraction pipeline owner" if k == "missing_metadata"
             else "monitoring_only"} for (k, n), g in sorted(groups.items())]


def _version_specific(patterns: list[dict], ratio: float) -> None:
    by = defaultdict(list)
    for p in patterns:
        by[(p["pattern"], p["responsible_component"])].append(p)
    for group in by.values():
        for dim in ("prompt_version", "model_version"):
            vals = {p[dim] for p in group}
            if len(vals) < 2:
                continue
            fr = [p["frequency"] or 0 for p in group]
            if max(fr) > 0 and (min(fr) == 0 or max(fr) / min(fr) >= ratio):
                for p in group:
                    p.setdefault("version_specific", []).append(
                        {"dimension": dim, "by_version": {q[dim]: q["frequency"] for q in group}})


def _temporal(lins: list[dict]) -> dict:
    tot, err = Counter(), Counter()
    for L in lins:
        m = _month(L["published_at"])
        tot[m] += 1
        first = L["analyses"][0] if L["analyses"] else {}
        if any(e["blocking"] for u in first.get("units", []) for e in u["errors"]):
            err[m] += 1
    return {m: {"lineages": tot[m], "with_blocking_errors": err[m], "rate": err[m] / tot[m]} for m in sorted(tot)}


# ------------------------------------------------------------------------------------------- improvement routing
def improvement_route(pattern: dict, context: dict | None = None) -> dict:
    """Where a pattern should be addressed. Only patterns of the extraction model with at least probable certainty
    reach Component G; Component H additionally needs a human-verified pattern, verified training data and a
    G candidate that was tried and rejected for the same pattern."""
    ctx = context or {}
    pat, origin, cert = pattern["pattern"], pattern["responsible_component"], pattern["root_cause_certainty"]
    if pat == "missing_generation_metadata":
        return {"target": "infrastructure", "reason": "the extraction pipeline does not deliver generation status / "
                "pipeline_completeness: integration contract, not a model error"}
    if origin == "generation_infrastructure":
        return {"target": "infrastructure", "reason": "generation / GPU / input-length failure: not a model-weight "
                "or prompt problem; never a fine-tuning candidate"}
    if origin == "entity_layer":
        return {"target": "entity_layer", "reason": "Entity Layer candidate omission"}
    if origin == "reference_data":
        return {"target": "reference_data", "reason": "alias / Company Master reference data"}
    if origin == "laya_model":
        return {"target": "upstream_model_owner", "reason": "Laya is a fixed classifier: report to its owner"}
    if origin == "unknown":
        return {"target": "evaluation_layer", "reason": "unmapped codes: the taxonomy must be extended"}
    if pat == "recurring_low_confidence":
        return {"target": "monitoring_only", "reason": "confidence is uncalibrated: recurring low confidence is "
                "monitored until labels allow calibration"}
    if cert in ("undetermined", "possible") or origin in ("undetermined", "attribution_policy"):
        return {"target": "human_verification", "reason": f"root cause {origin} ({cert}): needs a person first"}
    if origin == "originating_model" or (pat == "hidden_event_loss" and origin == "attribution"):
        if pat not in MODEL_FIXABLE:
            return {"target": "human_verification", "reason": f"{pat}: no approved improvement path"}
        tried_g = pattern["pattern_key"] in set(ctx.get("rejected_g_patterns") or ())
        data = int(ctx.get("eligible_training_examples") or 0)
        if tried_g and pattern.get("status") == "verified" and data > 0:
            return {"target": "component_g_and_h", "reason": "verified pattern persisted after a rejected prompt "
                    f"candidate; {data} verified training examples available"}
        if tried_g:
            return {"target": "component_h", "reason": "prompt candidate rejected; fine-tuning BLOCKED until the "
                    "pattern is human-verified and verified training data exist", "blocked": data == 0 or
                    pattern.get("status") != "verified"}
        return {"target": "component_g", "reason": "recurring extraction-model failure: try the non-weight-changing "
                "prompt / system improvement first"}
    return {"target": "human_verification", "reason": f"origin {origin}: no automatic improvement path"}


def verification_requirements(pattern: dict) -> list[str]:
    req = ["a person confirms the pattern on the representative evidence before any change is released"]
    if pattern["improvement"]["target"].startswith("component_"):
        req += ["independent validation articles published after the last supporting article",
                "no regression on previously passing records; PASS rate is not accuracy"]
    if pattern["improvement"]["target"] in ("component_h", "component_g_and_h"):
        req.append("verified (Gold / approved Silver / verified correction) training labels only")
    if "offline_trace_derived" in pattern.get("metadata_sources", []):
        req.append("offline-derived completeness metadata: confirm with production pipeline_completeness")
    return req
