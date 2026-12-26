"""
Error Taxonomy of the Feedback Layer (architecture Figure 3, Feedback Layer section 1).

Six categories: E1 structural, E2 entity and target, E3 semantic and financial, E4 reliability, E5 data and temporal,
E6 systematic. Every error code and informational flag the guardrails G1-G8 can emit is catalogued here with
its originating guardrail, primary category, related categories, blocking status, the root causes it CAN have, the
component responsible for each root cause, its recoverability and the default route of the Decision Engine.

One code does not mean one root cause. `company_not_in_candidates`, for example, may come from the Entity Layer
(a relevant company was not proposed), from the extraction model (an unrelated company was attributed), from
incomplete reference data or from an unresolved attribution policy. The catalogue lists all of them; Error Analysis
(error_analysis.py) narrows them only with evidence that is present in the report, and otherwise keeps the
uncertainty. Unknown codes are never ignored: lookup() returns an explicit `unmapped` entry.

E6 is a SECONDARY category: a recurring pattern of another category (detected over many records by
error_analysis.detect_patterns), never assigned to a single error on its own.
"""
from __future__ import annotations

from typing import Any

from egx_mi.nlp.evaluation_layer.contracts import ERROR_CLASSES

TAXONOMY_VERSION = "error-taxonomy-v1.2.0"

CATEGORIES = {
    "E1": {"name": "structural", "description": "output contract: JSON, required fields, types, categories, ranges, "
                                                "confidence and intensity values, missing model output"},
    "E2": {"name": "entity_and_target", "description": "company identifiers, Entity Layer candidates, company "
                                                       "mention, alias resolution, company-event attribution"},
    "E3": {"name": "semantic_and_financial", "description": "evidence support, event interpretation, sentiment "
                                                            "direction, financial logic, contradictions"},
    "E4": {"name": "reliability", "description": "article-level confidence below the provisional threshold, "
                                                 "unreliable prediction indicators"},
    "E5": {"name": "data_and_temporal", "description": "duplicates, look-ahead, temporal availability, invalid "
                                                       "source data or provenance, out-of-scope records"},
    "E6": {"name": "systematic", "description": "recurring pattern of another category (aliases, candidates, "
                                                "attribution, generation, hidden event loss, failed corrections)"},
}
assert set(CATEGORIES) == set(ERROR_CLASSES)

# Routing destinations of the Decision Engine (routing.py). R1-R7 are the labels of the design document.
LOOP1 = "loop1_correction"            # R1 same-model correction of the current prediction
DETERMINISTIC = "approved_deterministic"  # R2 explicitly approved deterministic processing (v0.8 abs())
UPSTREAM = "upstream_component"       # R3 fix outside the prediction (Entity Layer, reference data, GPU, ...)
LOOP2 = "loop2_pattern_record"        # R4 systematic-pattern record for the future Loop 2 (no execution)
HUMAN = "human_verification"          # R5 LEGACY (up to v1.6): only read from old records, never assigned since v1.7
TERMINAL = "terminal_reject"          # R6 unrecoverable: never corrected, never Level 2
INFO = "informational_log"            # R7 non-blocking observation
ROUTES = {LOOP1: "R1", DETERMINISTIC: "R2", UPSTREAM: "R3", LOOP2: "R4", HUMAN: "R5", TERMINAL: "R6", INFO: "R7"}

# Origins (who can cause an error) and the component that owns the fix.
ORIGINS = {
    "originating_model": "the NLP model that produced the prediction (JAIS event extraction or Laya)",
    "laya_model": "Laya sentiment record (fixed classifier)",
    "entity_layer": "Entity Layer candidate companies",
    "reference_data": "Company Master / alias reference / trading calendar",
    "attribution_policy": "team policy not yet decided (parent / subsidiary, list membership, commentary)",
    "generation_infrastructure": "inference run (GPU memory, token budget, input caps, timeouts)",
    "data_source": "article record, preprocessing, scraping or provenance",
    "record_integration": "Record Integration / pipeline wiring",
    "correction_provider": "the Loop 1 correction call itself",
}
RECOVERABILITY = ("model_correctable", "upstream_fix", "policy_decision", "unrecoverable", "not_applicable",
                  "uncertain")


def _rc(origin: str, component: str, why: str) -> dict[str, str]:
    return {"origin": origin, "component": component, "description": why}


M = "originating_model"
MODEL_FIX = _rc(M, "NLP extraction model (JAIS)", "the model produced an output that violates the contract")


def _e(code, guardrails, category, *, blocking="blocking", recover="model_correctable", route=LOOP1,
       causes=(MODEL_FIX,), constraint=None, related=(), pattern=None, note=None) -> dict[str, Any]:
    return {"code": code, "guardrails": list(guardrails), "category": category, "related_categories": list(related),
            "blocking": blocking, "recoverability": recover, "default_route": route,
            "possible_root_causes": list(causes), "expected_constraint": constraint, "systematic_pattern": pattern,
            "note": note}


INFRA = _rc("generation_infrastructure", "JAIS inference run (Kaggle GPU) / extraction owner",
            "no output was produced (GPU out of memory, input cap, crash, timeout)")
LAYA_RUN = _rc("laya_model", "Laya pipeline owner", "the Laya record is missing or invalid; Laya is a fixed "
                                                    "classifier with no corrective prompting interface")
SOURCE = _rc("data_source", "preprocessing / scraping owner", "the article record or its provenance is invalid")
REF = _rc("reference_data", "Data team (Company Master, aliases)", "the reference data is incomplete or outdated")
ENTITY = _rc("entity_layer", "Entity Layer owner", "a relevant company was not proposed as a candidate")
POLICY = _rc("attribution_policy", "NLP lead", "parent / subsidiary, brokerage arm, list membership or analyst "
                                               "commentary attribution is not decided")
ATTR = _rc(M, "NLP extraction model (JAIS)", "the model attributed the event to a company the evidence does "
                                            "not support")
METADATA = _rc("record_integration", "extraction pipeline owner (JAIS)", "the pipeline does not state whether generation "
                                                                       "succeeded and which events were dropped")
PIPELINE_LOSS = _rc("generation_infrastructure", "extraction pipeline owner (JAIS)", "candidate events were dropped inside "
                                                                                   "the extraction pipeline")
GROUP = _rc("attribution_policy", "NLP lead", "whether an event of a group entity concerns the assigned company is not "
                                              "decided")
INTEGRATION = _rc("record_integration", "pipeline owner", "records were joined or repeated incorrectly")

T = "terminal"
CATALOGUE: dict[str, dict[str, Any]] = {e["code"]: e for e in [
    # ---------------- E1 structural (G1, Record Integration)
    _e("missing_model_output", ["G1"], "E1", recover="upstream_fix", route=UPSTREAM, causes=(INFRA,),
       constraint="one extraction output per article", pattern="recurring_generation_failure",
       note="infrastructure, not a semantic error: never sent to Loop 1"),
    _e("model_output_truncated", ["G1"], "E1", recover="upstream_fix", route=UPSTREAM,
       causes=(_rc("generation_infrastructure", "extraction owner (num_predict / num_ctx)",
                   "generation stopped at the token budget"), MODEL_FIX),
       constraint="done_reason != length", pattern="recurring_generation_failure"),
    _e("invalid_model_json", ["G1"], "E1", constraint="valid JSON object", pattern="recurring_structural_failure"),
    _e("model_output_not_object", ["G1"], "E1", constraint="JSON object", pattern="recurring_structural_failure"),
    _e("missing_events", ["G1"], "E1", constraint="'events' field present", pattern="recurring_structural_failure"),
    _e("events_not_list", ["G1"], "E1", constraint="'events' is an array", pattern="recurring_structural_failure"),
    _e("event_not_object", ["G1"], "E1", constraint="each event is an object", pattern="recurring_structural_failure"),
    _e("missing_required_field", ["G1"], "E1", constraint="required event / company fields and one article "
                                                         "confidence present", related=["E4"],
       pattern="recurring_structural_failure",
       note="related category E4 when the field is the article confidence"),
    _e("invalid_category", ["G1"], "E1", constraint="value in the configured category list",
       pattern="recurring_structural_failure"),
    _e("invalid_type", ["G1"], "E1", constraint="configured data type", pattern="recurring_structural_failure"),
    _e("invalid_range", ["G1"], "E1", constraint="finite number in [0, 1] (confidence, intensity)", related=["E4"],
       pattern="recurring_structural_failure"),
    _e("polarity_intensity_mismatch", ["G1"], "E1", constraint="neutral -> intensity 0; directional -> intensity > 0",
       related=["E3"]),
    _e("polarity_sign_mismatch", ["G1"], "E1", constraint="signed intensity sign follows polarity (never repaired)",
       related=["E3"]),
    _e("missing_affected_companies", ["G1"], "E1", constraint="non-empty affected_companies"),
    _e("company_not_object", ["G1"], "E1", constraint="each affected company is an object"),
    _e("conflicting_company_records", ["G1"], "E1", constraint="one record per company and event", related=["E5"]),
    # Laya: a fixed classifier. Its record cannot be corrected by prompting; a rerun is an upstream task.
    *[_e(c, ["G1"], "E1", recover="upstream_fix", route=UPSTREAM, causes=(LAYA_RUN,),
         constraint="valid Laya record (docs/nlp/laya/output_schema.md)", pattern="recurring_laya_failure")
      for c in ("missing_laya_record", "laya_not_object", "missing_probability", "invalid_probability",
                "laya_not_successful", "invalid_label", "label_probability_mismatch", "invalid_chunk_count",
                "invalid_aggregation_result", "invalid_aggregation_results", "unknown_aggregation_method",
                "aggregation_label_mismatch", "aggregation_probabilities_do_not_sum_to_one",
                "probabilities_do_not_sum_to_one", "majority_vote_label_mismatch", "methods_agree_incorrect",
                "selected_method_label_mismatch", "selected_method_mismatch", "selected_method_missing",
                "vote_count_mismatch", "vote_share_mismatch")],
    # ---------------- E5 data and temporal (never repaired by an NLP correction)
    *[_e(c, ["G1"], "E5", blocking=T, recover="unrecoverable", route=TERMINAL, causes=(SOURCE, INTEGRATION),
         constraint=k) for c, k in (
        ("invalid_input_json", "article record is a JSON object"),
        ("missing_article_id", "article_id present"),
        ("article_id_mismatch", "extraction article_id equals the article"),
        ("unsupported_news_scope", "Direct Financial News only (Indirect is outside the PoC)"),
        ("simulated_input_in_production", "genuine model output (provenance kind 'real')"))],
    _e("duplicate_event", ["G1"], "E5", blocking=T, recover="unrecoverable", route=TERMINAL,
       causes=(MODEL_FIX, INTEGRATION), constraint="each event once per article",
       note="emitted with class E1 by G1 (not correctable); taxonomy E5 (duplicate record)"),
    _e("duplicate_company_record", ["G1"], "E5", blocking=T, recover="unrecoverable", route=TERMINAL,
       causes=(MODEL_FIX, INTEGRATION), constraint="each company once per event",
       note="emitted with class E1 by G1 (not correctable); taxonomy E5 (duplicate record)"),
    *[_e(c, ["G7"], "E5", blocking=T, recover="unrecoverable", route=TERMINAL, causes=(SOURCE,), constraint=k)
      for c, k in (
        ("duplicate_article", "each article once per decision context"),
        ("duplicate_packet", "each evaluation unit once"),
        ("invalid_published_at", "ISO-8601 publication timestamp"),
        ("published_in_future", "published_at <= evaluation time"),
        ("after_decision_cutoff", "available before the decision cutoff"),
        ("missing_effective_trade_date", "effective trade date present"),
        ("invalid_effective_trade_date", "ISO date"),
        ("effective_date_not_a_session", "effective date is an EGX session"),
        ("effective_date_lookahead", "effective date >= earliest eligible session (no look-ahead)"),
        ("date_only_same_day_lookahead", "date-only publication cannot feed the same session"))],
    _e("effective_date_after_close", ["G7"], "E5", recover="uncertain", route=UPSTREAM, causes=(SOURCE, POLICY),
       constraint="published before the close of its effective session (shorter hours in Ramadan)",
       note="the project cutoff is 14:30; whether an earlier close moves the date is the Quant Layer owner's decision"),
    # ---------------- E2 entity and target (G2)
    _e("company_not_in_candidates", ["G2"], "E2", recover="uncertain", route=UPSTREAM,
       causes=(ENTITY, ATTR, REF, POLICY), constraint="company in the Entity Layer candidates",
       pattern="recurring_candidate_omission",
       note="routed by Error Analysis from the mention evidence; without it the cause stays undetermined"),
    _e("company_not_mentioned", ["G2"], "E2", recover="uncertain", route=LOOP1, causes=(ATTR, REF, POLICY),
       constraint="a verified name or ticker of the company in the article", pattern="recurring_alias_failure"),
    _e("company_mention_not_verifiable", ["G2"], "E2", recover="upstream_fix", route=UPSTREAM, causes=(REF,),
       constraint="alias reference with a verified alias for the company", pattern="recurring_alias_failure"),
    _e("company_id_not_canonical", ["G2"], "E2", causes=(MODEL_FIX, REF),
       constraint="canonical company_id (EGXCO_<ISIN>)"),
    _e("unknown_company_id", ["G2"], "E2", recover="uncertain", route=LOOP1, causes=(MODEL_FIX, REF),
       constraint="company_id in the Company Master"),
    *[_e(f"company_id_{s}", ["G2"], "E2", recover="uncertain", route=LOOP1, causes=(MODEL_FIX, REF),
         constraint="company_id resolves to one canonical company") for s in ("ambiguous", "unknown", "invalid")],
    _e("company_id_not_valid_as_of", ["G2"], "E2", recover="upstream_fix", route=UPSTREAM, causes=(REF,),
       constraint="alias record valid on the publication date"),
    # v1.2 evidence attribution: the company is in the article, but does the cited evidence support it?
    _e("evidence_names_other_company", ["G2"], "E2", causes=(ATTR, REF),
       constraint="the cited evidence names or refers to the assigned company", pattern="evidence_company_mismatch",
       note="another known company is named in the evidence and the assigned one is not"),
    _e("evidence_target_unverified", ["G2"], "E2", causes=(ATTR, REF),
       constraint="the cited evidence names or refers to the assigned company", pattern="evidence_target_unverified",
       note="material uncertainty: market-wide evidence, or evidence that identifies no known company"),
    _e("company_reference_ambiguous", ["G2"], "E2", recover="policy_decision", route=LOOP1, causes=(GROUP, REF),
       constraint="the evidence refers unambiguously to the assigned company", pattern="ambiguous_company_reference",
       note="material uncertainty: a group entity (subsidiary / parent) or an undefined ambiguous alias"),
    # v1.2 generation status and completeness (generation_status.py)
    _e("generation_failed_empty_output", ["G1"], "E1", recover="upstream_fix", route=UPSTREAM, causes=(INFRA,),
       constraint="a failed generation is never delivered as an empty events array",
       pattern="recurring_generation_failure"),
    _e("generation_status_unverified", ["G1"], "E1", recover="upstream_fix", route=UPSTREAM, causes=(METADATA,),
       constraint="an empty events array comes with valid pipeline_completeness metadata",
       pattern="missing_generation_metadata", note="missing information, not a prediction error"),
    _e("event_extraction_loss", ["G1"], "E2", recover="upstream_fix", route=UPSTREAM, causes=(PIPELINE_LOSS,),
       constraint="no candidate event is dropped by a pipeline failure",
       note="the pattern is counted once, as hidden_event_loss, from pipeline_completeness"),
    _e("generation_metadata_inconsistent", ["G1"], "E1", recover="upstream_fix", route=UPSTREAM, causes=(METADATA,),
       constraint="generation status and event counts agree with the delivered output"),
    # ---------------- E3 semantic and financial (G3, G4 when blocking, G5 when enabled)
    _e("missing_evidence", ["G3"], "E3", constraint="evidence_text present"),
    _e("evidence_not_in_article", ["G3"], "E3", constraint="evidence is a span of the article",
       pattern="recurring_evidence_failure"),
    _e("evidence_not_verbatim", ["G3"], "E3", constraint="verbatim evidence span",
       pattern="recurring_evidence_failure"),
    _e("evidence_too_short", ["G3"], "E3", constraint="evidence of the configured minimum length"),
    _e("independent_signal_conflict", ["G4"], "E3", recover="uncertain", route=LOOP1,
       causes=(_rc(M, "NLP lead", "LLM and Laya disagree; neither is ground truth"),),
       constraint="only blocking when conflict_blocks_pass is true (default false)",
       note="never corrected towards the other model (no cross-model correction)"),
    _e("material_sentiment_disagreement", ["G4"], "E3", recover="uncertain", route=LOOP1,
       causes=(_rc(M, "NLP lead", "the extraction model may have the direction wrong"),
               _rc("laya_model", "Laya pipeline owner", "Laya may have the direction wrong")),
       constraint="no unexplained disagreement between event-company and article sentiment",
       pattern="material_sentiment_disagreement",
       note="material uncertainty; neither model is ground truth and neither is corrected towards the other"),
    _e("inconsistent_event_sentiment", ["G4"], "E3", recover="uncertain", route=LOOP1, causes=(MODEL_FIX,),
       constraint="one fact has one sentiment for one company", pattern="inconsistent_event_sentiment",
       note="the extraction model contradicts itself; Laya plays no part"),
    _e("event_sentiment_contradicted_by_quote", ["G4"], "E3", recover="uncertain", route=LOOP1, causes=(MODEL_FIX,),
       constraint="the event sentiment agrees with the financial direction its quote states",
       pattern="event_sentiment_contradicted_by_quote", note="read from the quote alone; Laya plays no part"),
    _e("unstable_article_sentiment", ["G4"], "E3", recover="uncertain", route=UPSTREAM, causes=(
        _rc("laya_model", "Laya pipeline owner", "the chunks of one article point in different directions"),),
       constraint="the article label does not depend on the chunk weighting", pattern="unstable_article_sentiment",
       note="no longer raised since v1.7.1 (diagnostic only); kept to read earlier records"),
    _e("event_label_unsupported", ["G3"], "E3", recover="uncertain", route=LOOP1, causes=(MODEL_FIX,),
       constraint="the quote contains wording that supports the event type", pattern="event_label_unsupported"),
    _e("financial_direction_contradiction", ["G5"], "E3", recover="uncertain", route=LOOP1,
       causes=(MODEL_FIX, _rc("evaluation_rule", "NLP lead", "rule engine not validated (G5 disabled)")),
       constraint="G5 is disabled in the PoC: not emitted"),
    # ---------------- E4 reliability (G6)
    _e("low_confidence", ["G6"], "E4",
       constraint="article confidence >= provisional threshold (uncalibrated)", pattern="recurring_low_confidence",
       note="Loop 1 asks for a targeted re-check; a higher confidence alone is never accepted"),
]}

# Informational flags (never block). Category is the category they would belong to IF confirmed.
FLAGS: dict[str, dict[str, Any]] = {f: {"flag": f, "category": c, "route": INFO, "systematic_pattern": p,
                                        "note": n} for f, c, p, n in [
    ("laya_llm_opposite_direction", "E3", None, "LLM-Laya disagreement: not evidence of an error"),
    ("laya_llm_neutral_vs_directional", "E3", None, "LLM-Laya disagreement: not evidence of an error"),
    ("cross_scope_disagreement_warning", "E3", None, "Event and article sentiment differ: PASS, processed by NLP Level 2"),
    ("laya_aggregation_methods_disagree", "E3", None, "Laya internal aggregation difference"),
    ("laya_record_missing", "E1", None, "Laya not required (team decision pending)"),
    ("company_not_named_in_evidence", "E2", None, "company named in the article, not in the evidence"),
    ("evidence_from_headline", "E3", None, "evidence taken from the headline"),
    ("same_story_other_article", "E5", None, "same story in another article"),
    ("duplicate_article_content_conflict", "E5", None, ""),
    ("article_id_reused_with_different_content", "E5", None, ""),
    ("published_after_session_close", "E5", None, ""),
    ("date_only_publication", "E5", None, ""), ("date_only_possible_lookahead", "E5", None, ""),
    ("effective_date_session_unverified", "E5", None, ""), ("effective_date_later_than_calendar", "E5", None, ""),
    ("calendar_cannot_verify", "E5", None, ""), ("calendar_uncertain", "E5", None, ""),
    ("no_trading_calendar", "E5", None, ""), ("collected_after_decision_cutoff", "E5", None, ""),
    ("available_before_published", "E5", None, ""),
    ("article_confidence_invalid_without_events", "E4", None, ""),
    ("event_confidence_ignored:article_confidence_used", "E4", None, "v0.8 contract"),
    ("expected_not_confirmed", "E3", None, ""), ("mixed_signals", "E3", None, ""),
    ("financial_logic_ambiguous", "E3", None, ""), ("soft_financial_contradiction", "E3", None, ""),
    ("description_numbers_not_in_article", "E3", None, ""),
    ("hidden_event_loss", "E2", "hidden_event_loss",
     "candidate events dropped before the output (needs pipeline_completeness metadata)"),
]}
# Flags with a variable suffix
# "legacy_*": compatibility notes, aggregated in reports, routing and Loop 2 (never one entry per unit)
FLAG_PREFIXES = {"legacy_": ("E1", "legacy field ignored"), "output_extra_top_level_fields:": ("E1", "extra field")}


# Fields of the Laya record: an E1 code on one of them (e.g. missing_required_field on predicted_sentiment) comes
# from Laya, not from the extraction model.
LAYA_FIELDS = ("laya", "predicted_sentiment", "sentiment_positive_probability", "sentiment_negative_probability",
               "sentiment_neutral_probability", "processing_status", "chunk_count", "aggregation", "methods_agree",
               "selected_method", "vote")


def is_laya_field(fld: Any) -> bool:
    return isinstance(fld, str) and any(fld == f or fld.startswith(f) for f in LAYA_FIELDS)


def is_compatibility_flag(flag: Any) -> bool:
    return isinstance(flag, str) and flag.startswith("legacy_")


def lookup(code: str) -> dict[str, Any]:
    """Catalogue entry of an error code; an unknown code gets an explicit, conservative 'unmapped' entry."""
    if code in CATALOGUE:
        return CATALOGUE[code]
    return {**_e(code, [], None, recover="uncertain", route=UPSTREAM,
                 causes=(_rc("unknown", "Evaluation Layer owner", "code not in the taxonomy catalogue"),),
                 note="unmapped error code: recorded and kept pending for the Evaluation Layer owner, never ignored"),
            "unmapped": True}


def lookup_flag(flag: str) -> dict[str, Any]:
    if flag in FLAGS:
        return FLAGS[flag]
    for pre, (cat, note) in FLAG_PREFIXES.items():
        if flag.startswith(pre):
            return {"flag": flag, "category": cat, "route": INFO, "systematic_pattern": None, "note": note}
    return {"flag": flag, "category": None, "route": INFO, "systematic_pattern": None, "note": "unmapped flag",
            "unmapped": True}


def mapping_rows() -> list[dict[str, Any]]:
    """Flat mapping table (deliverable / documentation)."""
    rows = []
    for c, e in sorted(CATALOGUE.items()):
        rows.append({"code": c, "guardrails": ";".join(e["guardrails"]), "category": e["category"],
                     "category_name": CATEGORIES[e["category"]]["name"],
                     "related_categories": ";".join(e["related_categories"]),
                     "systematic_pattern": e["systematic_pattern"] or "", "blocking": e["blocking"],
                     "recoverability": e["recoverability"], "default_route": e["default_route"],
                     "route_label": ROUTES[e["default_route"]],
                     "possible_root_causes": ";".join(r["origin"] for r in e["possible_root_causes"]),
                     "responsible_components": ";".join(r["component"] for r in e["possible_root_causes"]),
                     "expected_constraint": e["expected_constraint"] or "", "note": e["note"] or ""})
    return rows
