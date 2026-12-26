"""Component G: prompt and system optimization (non-weight-changing improvement, Feedback Loop 2).

For a Loop 2 pattern routed to Component G, build a structured improvement proposal and register a candidate prompt
version. The production prompt is never overwritten: candidates live in the prompt VersionRegistry and become stable
only through release.decide_release on independent, temporally separated data. Proposals are structured templates
written for review; no LLM rewrites prompts automatically.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Callable

from .release import (
    VersionRegistry,
    check_validation_set,
    compute_metrics,
    decide_release,
)

COMPONENT_G_VERSION = "component-g-v1.0.0"
TEMPLATES: dict[str, dict[str, Any]] = {
    "recurring_structural_failure": {
        "component": "extraction prompt + output schema",
        "problem": "the model repeatedly emits values outside the output contract",
        "modification": "restate the allowed values of the failing fields verbatim in the prompt, add one valid "
                        "example per failing field, and require JSON matching the schema",
        "benefit": "fewer contract (E1) errors and Loop 1 corrections",
        "risks": "longer prompt (latency, input-length failures); examples may bias event types"},
    "recurring_evidence_failure": {
        "component": "extraction prompt (evidence requirement)",
        "problem": "cited evidence is not found verbatim in the article",
        "modification": "require evidence_text to be copied verbatim from one sentence of the article and forbid "
                        "paraphrase; add a negative example",
        "benefit": "fewer evidence (E3) failures",
        "risks": "the model may cite shorter, less informative spans"},
    "recurring_company_outside_universe": {
        "component": "company attribution instructions",
        "problem": "the model attributes companies outside the PoC universe",
        "modification": "give the complete PoC universe with every article, state that it is the same list each time and "
                        "not a hint of relevance, and accept only its canonical company_id values",
        "benefit": "fewer attribution (E2) errors",
        "risks": "longer prompt; the model may link a listed company that the article does not support"},
    "recurring_alias_failure": {
        "component": "company attribution instructions",
        "problem": "attributed companies are not named in the article",
        "modification": "require the company name or ticker to appear in the cited evidence",
        "benefit": "fewer ungrounded attributions",
        "risks": "subsidiary / brand mentions may be rejected"},
    "hidden_event_loss": {
        "component": "JAIS attribution stage prompt",
        "problem": "candidate events are dropped because the attribution step fails validation",
        "modification": "make the attribution step return a company span id or an explicit 'no company' answer; "
                        "clarify the span format in the codebook",
        "benefit": "fewer events lost inside the pipeline",
        "risks": "more weakly attributed events reach the guardrails (G2 still checks them)"},
    "repeated_unsuccessful_correction": {
        "component": "Loop 1 corrective instruction templates",
        "problem": "the same error code is not resolved by corrective prompting",
        "modification": "rewrite the corrective instruction for the code with the expected constraint and one "
                        "counter-example; keep 'no predetermined value'",
        "benefit": "higher Loop 1 resolution rate",
        "risks": "over-correction of unrelated fields (comparison checks remain)"},
}


class NotEligible(ValueError):
    """The pattern is not routed to Component G."""


def build_proposal(pattern: dict, *, current_prompt_version: str, registry: VersionRegistry | None = None) -> dict:
    target = (pattern.get("improvement") or {}).get("target")
    if target not in ("component_g", "component_g_and_h"):
        raise NotEligible(f"pattern {pattern.get('pattern_id')} is routed to {target}, not Component G")
    t = TEMPLATES.get(pattern["pattern"])
    if t is None:
        raise NotEligible(f"no Component G template for {pattern['pattern']}")
    n = 1 + sum(1 for v in (registry.data["versions"] if registry else {}) if v.startswith(f"{current_prompt_version}-g"))
    return {"proposal_version": COMPONENT_G_VERSION, "pattern_id": pattern["pattern_id"],
            "pattern_key": pattern["pattern_key"], "current_prompt_version": current_prompt_version,
            "candidate_prompt_version": f"{current_prompt_version}-g{n}", "identified_problem": t["problem"],
            "supporting_evidence": {"distinct_articles": pattern["distinct_articles"],
                                    "applicable_denominator": pattern["applicable_denominator"],
                                    "frequency": pattern["frequency"], "error_codes": pattern["error_codes"],
                                    "examples": pattern["representative_evidence"]},
            "proposed_modification": t["modification"], "expected_benefit": t["benefit"], "potential_risks": t["risks"],
            "affected_component": t["component"],
            "required_validation": {"independent_articles_published_after": max(
                (e for e in pattern.get("temporal_distribution", {}) if e != "unknown"), default=None),
                "exclude_supporting_articles": pattern["supporting_article_ids"],
                "regression_checks": ["output_validity_rate", "entity_attribution_error_rate", "evidence_failure_rate",
                                      "macro_f1 (verified labels)"]},
            "pattern_status": pattern.get("status"), "status": "proposed",
            "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}


def register_candidate(registry: VersionRegistry, proposal: dict, prompt_text: str | None = None) -> dict:
    """Register the candidate prompt version (status candidate). The stable production prompt is unchanged."""
    if registry.stable is None:
        raise NotEligible("register the current production prompt as the stable baseline first")
    return registry.register(proposal["candidate_prompt_version"], parent=proposal["current_prompt_version"],
                             metadata={"proposal": proposal, "prompt_text_provided": prompt_text is not None,
                                       "prompt_text": prompt_text})


def evaluate_candidate(registry: VersionRegistry, proposal: dict, *, run_version: Callable[[str, list[dict]], dict],
                       validation_articles: list[dict], reference_cutoff: str | None, policy: dict | None = None,
                       labels: dict | None = None, evaluation_kind: str = "genuine", min_articles: int = 50) -> dict:
    """Baseline vs candidate on an independent validation set. ``run_version(version, articles)`` runs NLP Level 1
    with that prompt version and the Evaluation Layer, and returns {"reports": [...], "outcomes": [...],
    "comparisons": [...]}. A mock runner must pass evaluation_kind='simulated'; the decision is then pending."""
    val = check_validation_set(validation_articles, reference_cutoff=reference_cutoff,
                               excluded_article_ids=set(proposal["required_validation"]["exclude_supporting_articles"]),
                               min_articles=min_articles)
    stable, cand = registry.stable, proposal["candidate_prompt_version"]
    rb, rc = run_version(stable, validation_articles), run_version(cand, validation_articles)
    mb = compute_metrics(rb.get("reports"), outcomes=rb.get("outcomes"), comparisons=rb.get("comparisons"), labels=labels)
    mc = compute_metrics(rc.get("reports"), outcomes=rc.get("outcomes"), comparisons=rc.get("comparisons"), labels=labels)
    target = {"recurring_structural_failure": ("model_error_rate",), "recurring_evidence_failure": ("evidence_failure_rate",),
              "recurring_company_outside_universe": ("entity_attribution_error_rate",),
              "recurring_alias_failure": ("entity_attribution_error_rate",)}.get(proposal["pattern_key"].split("|")[0],
                                                                                 ("macro_f1",))
    decision = decide_release(mb, mc, val, policy, target_metrics=target, evaluation_kind=evaluation_kind)
    decision.update(stable_version=stable, candidate_version=cand, pattern_id=proposal["pattern_id"])
    registry.record_decision(cand, decision)
    return decision
