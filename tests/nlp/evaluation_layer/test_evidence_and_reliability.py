"""G3 evidence matching levels and the shared Laya validation / diagnostics (G1, G4, G6, metrics).

All inputs are synthetic and built here; the regression cases reproduce the failure TYPES found in the
cached smoke outputs (no article text is copied)."""
import math

import pytest

from el_helpers import make_article, make_event, make_laya, packets_for, without_mention_check
from egx_mi.nlp.evaluation_layer.contracts import Decision
from egx_mi.nlp.evaluation_layer.evidence import match_evidence
from egx_mi.nlp.evaluation_layer.pipeline import evaluate_packets
from egx_mi.nlp.evaluation_layer.reliability import (entropy, jensen_shannon, laya_diagnostics, normalized_entropy,
                                                     top2_margin, validate_laya_record)

ART = ("أعلنت الشركة القابضة عن نتائج أعمالها السنوية. وقالت الإدارة إن صافي الربح ارتفع إلى 120 مليون جنيه "
       "خلال العام المالي. كما وافق مجلس الإدارة على توزيع كوبون نقدي بقيمة 0.5 جنيه للسهم.")
P1 = "وقالت الإدارة إن صافي الربح ارتفع إلى 120 مليون جنيه خلال العام المالي."
P2 = "كما وافق مجلس الإدارة على توزيع كوبون نقدي بقيمة 0.5 جنيه للسهم."
P0 = "أعلنت الشركة القابضة عن نتائج أعمالها السنوية"           # not adjacent to P2
NEAR = "وذكرت الإدارة إن صافي الربح ارتفع إلى 120 مليون جنيه خلال العام المالي."   # one lead-in verb changed


# ----------------------------------------------------------------- evidence levels
def test_exact():
    assert match_evidence(P1, ART).level == "exact"


@pytest.mark.parametrize("variant", [
    P1.replace(" ", "  "),                                  # whitespace
    P1.replace("الربح", "الرّبح"),                          # diacritic (shadda)
    P1.replace("الربح", "الربـــح"),                        # tatweel
    P1.replace("120", "١٢٠"),                               # Arabic-Indic digits
    "\u200f" + P1,                                          # bidi control
])
def test_normalized_is_still_verbatim(variant):
    assert match_evidence(variant, ART).level == "normalized"


def test_loose_letter_variants_and_punctuation():
    v = P1.replace("إن", "ان").replace("إلى", "الي").replace(".", "")
    assert match_evidence(v, ART).level == "loose"


def test_adjacent_pieces_joined_by_ellipsis_are_only_loose():
    assert match_evidence(P1 + "... " + P2, ART).level == "loose"      # punctuation-only difference


def test_segmented_ellipsis_join_of_verbatim_pieces():
    m = match_evidence(P0 + "... " + P2, ART)
    assert m.level == "segmented" and m.segments == 2


def test_approximate_near_edit_is_not_verbatim():
    m = match_evidence(NEAR, ART)
    assert m.level == "approximate" and m.kind == "near" and 0.8 <= m.coverage < 1
    # a larger rewrite of the lead-in falls below the coverage threshold -> not found, never approximate
    assert match_evidence("أشارت الإدارة إلى أن صافي الربح ارتفع إلى 120 مليون جنيه خلال العام المالي.",
                          ART).level == "not_found"


def test_fabricated_quote_is_not_found():
    m = match_evidence("انخفضت إيرادات الشركة بنسبة 40% بسبب تراجع الطلب على منتجاتها في السوق المحلي", ART)
    assert m.level == "not_found"


def test_cannot_evaluate_without_text():
    assert match_evidence(P1, "").level == "cannot_evaluate" and match_evidence("", ART).level == "cannot_evaluate"


def test_headline_location():
    m = match_evidence("نتائج قوية للشركة القابضة", "نتائج قوية للشركة القابضة\n\n" + ART, "نتائج قوية للشركة القابضة")
    assert m.location == "headline"


@pytest.mark.parametrize("variant,level,code,decision", [
    (P1, "exact", None, Decision.PASS),
    (P1.replace("الربح", "الرّبح"), "normalized", None, Decision.PASS),
    (P0 + "... " + P2, "segmented", "evidence_not_verbatim", Decision.REVIEW),
    (NEAR, "approximate", "evidence_not_verbatim", Decision.REVIEW),
    ("انخفضت إيرادات الشركة بنسبة 40% بسبب تراجع الطلب على منتجاتها في السوق المحلي", "not_found",
     "evidence_not_in_article", Decision.REVIEW),
])
def test_g3_policy_regression(cfg, ctx, variant, level, code, decision):
    without_mention_check(cfg)              # fixture text does not name the target company
    art = make_article(article_text=ART, company_ids=["EGXCO_EGS38191C010"])
    [rep] = evaluate_packets(packets_for(make_event(evidence_text=variant), article=art), cfg, ctx)
    g3 = next(r for r in rep.results if r.guardrail == "G3")
    assert g3.details["match_level"] == level and rep.decision == decision
    assert (code in {e.code for e in rep.errors}) if code else not g3.errors
    assert rep.evidence == [variant]                       # original evidence kept, never rewritten


# ----------------------------------------------------------------- diagnostics
def test_diagnostic_formulas_by_hand():
    p = (0.7, 0.2, 0.1)
    h = -(0.7 * math.log(0.7) + 0.2 * math.log(0.2) + 0.1 * math.log(0.1))
    assert entropy(p) == pytest.approx(h) and normalized_entropy(p) == pytest.approx(h / math.log(3))
    assert top2_margin(p) == pytest.approx(0.5)
    assert jensen_shannon(p, p) == pytest.approx(0) and jensen_shannon((1, 0, 0), (0, 1, 0)) == pytest.approx(1)
    assert normalized_entropy((1 / 3,) * 3) == pytest.approx(1) and entropy(None) is None


def full_laya(**kw):
    tok = {"sentiment_positive_probability": 0.6, "sentiment_negative_probability": 0.3,
           "sentiment_neutral_probability": 0.1, "predicted_sentiment": "positive",
           "aggregation_method": "token_count_weighted_mean"}
    r = make_laya(0.6, 0.3, 0.1, aggregation_method="token_count_weighted_mean", chunk_count=2, methods_agree=False,
                  aggregation_results={
                      "equal_weighted_mean": {**tok, "sentiment_positive_probability": 0.5,
                                              "sentiment_negative_probability": 0.4,
                                              "aggregation_method": "equal_weighted_mean"},
                      "token_count_weighted_mean": tok,
                      "majority_vote": {"sentiment_positive_probability": 0.5, "sentiment_negative_probability": 0.5,
                                        "sentiment_neutral_probability": 0.0, "predicted_sentiment": "negative",
                                        "aggregation_method": "majority_vote",
                                        "vote_counts": {"positive": 1, "negative": 1, "neutral": 0}}})
    r.update(kw)
    return r


def test_valid_laya_record_has_no_issues_and_tie_break_is_respected():
    assert validate_laya_record(full_laya()) == []            # 1-1 tie -> negative (neutral > negative > positive)
    d = laya_diagnostics(full_laya())
    assert d["methods_agree_recomputed"] is False and d["methods_agree_reported"] is False
    assert d["jensen_shannon_max"] is not None and d["chunk_count"] == 2


@pytest.mark.parametrize("mutate,code", [
    (lambda r: r.update(methods_agree=True), "methods_agree_incorrect"),
    (lambda r: r.update(chunk_count=3), "vote_count_mismatch"),
    (lambda r: r["aggregation_results"]["majority_vote"].update(predicted_sentiment="positive"),
     "majority_vote_label_mismatch"),
    (lambda r: r.update(sentiment_positive_probability=0.59, sentiment_neutral_probability=0.11),
     "selected_method_mismatch"),
    (lambda r: r.update(aggregation_method="median"), "unknown_aggregation_method"),      # v0.7 (G1-25)
    (lambda r: (r.update(aggregation_method="majority_vote"), r["aggregation_results"].pop("majority_vote")),
     "selected_method_missing"),
    (lambda r: r.update(chunk_count=0), "invalid_chunk_count"),
    (lambda r: r.update(processing_status="failed"), "laya_not_successful"),
    (lambda r: r.update(sentiment_positive_probability=0.7), "probabilities_do_not_sum_to_one"),
])
def test_incorrect_laya_aggregation_metadata(mutate, code):
    r = full_laya()
    mutate(r)
    assert code in {c for c, _, _ in validate_laya_record(r)}


def test_laya_errors_go_through_g1_and_disagreement_only_flags(cfg, ctx):
    [rep] = evaluate_packets(packets_for(laya=full_laya(methods_agree=True)), cfg, ctx)
    assert "methods_agree_incorrect" in {e.code for e in rep.errors} and rep.decision == Decision.REVIEW
    [rep] = evaluate_packets(packets_for(laya=full_laya()), cfg, ctx)
    assert "laya_aggregation_methods_disagree" in rep.conflict_flags and rep.decision == Decision.PASS
    g6 = next(r for r in rep.results if r.guardrail == "G6")
    assert g6.details["laya"]["top2_margin"] == pytest.approx(0.3) and g6.details["threshold_provisional"]
    assert g6.details["calibration_status"].startswith("deferred")


def test_high_laya_confidence_does_not_rescue_structural_failure(cfg, ctx):
    [rep] = evaluate_packets(packets_for(make_event(event_type="lottery"), laya=make_laya(0.98, 0.01, 0.01)), cfg, ctx)
    assert rep.decision == Decision.REVIEW
