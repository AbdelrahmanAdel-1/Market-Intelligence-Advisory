"""v1.2 conservative validation: evidence attribution, material uncertainty, generation status, article-level release,
routing, Loop 1 / Loop 2 effects. Synthetic texts; the expected decision of every case was fixed before the code ran.
Real regression cases (short passages of evaluated articles) are marked REAL."""
import copy
import json
from typing import ClassVar

import pytest
from el_helpers import (
    ALIAS_CSV,
    CID,
    JAIS,
    NO_EVENT,
    NOW,
    TE,
    jais_envelope,
    make_article,
    make_event,
    make_laya,
    run_loop,
    with_universe,
)

from egx_mi.nlp.evaluation_layer import taxonomy as tx
from egx_mi.nlp.evaluation_layer.adapters import build_packets
from egx_mi.nlp.evaluation_layer.company_mentions import MentionMatcher
from egx_mi.nlp.evaluation_layer.config import ConfigError, load_config
from egx_mi.nlp.evaluation_layer.error_analysis import analyze_article
from egx_mi.nlp.evaluation_layer.loop2 import analyze_patterns
from egx_mi.nlp.evaluation_layer.pipeline import evaluate_packets
from egx_mi.nlp.evaluation_layer.routing import route_article
from egx_mi.nlp.evaluation_layer.run import evaluate_files
from egx_mi.nlp.evaluation_layer.service import FeedbackService

PALM, HERMES, SHARED1, SHARED2 = ("EGXCO_EGS655L1C012", "EGXCO_EGS69101C011", "EGXCO_EGS00000C001",
                                  "EGXCO_EGS00000C002")
OTHER, UNCERTAIN_T, AMBIGUOUS = "evidence_names_other_company", "evidence_target_unverified", "company_reference_ambiguous"
ROWS = [
    {"company_id": CID, "alias": "أبو قير للأسمدة"}, {"company_id": CID, "alias": "ابوقير للاسمدة"},
    {"company_id": PALM, "alias": "بالم هيلز للتعمير"}, {"company_id": PALM, "alias": "بالم هيلز"},
    {"company_id": TE, "alias": "المصرية للاتصالات"},
    {"company_id": TE, "alias": "WE", "verification_status": "ambiguous", "alias_type": "brand_name"},
    {"company_id": HERMES, "alias": "المجموعة المالية هيرميس", "verification_status": "verified_context",
     "exclude_after": "للحلول|للتنمية|للوساطة"},
    {"company_id": HERMES, "alias": "المجموعة المالية هيرميس القابضة"},
    {"company_id": HERMES, "alias": "هيرميس", "verification_status": "verified_context", "preceded_by": "سهم"},
    {"company_id": SHARED1, "alias": "النيل"}, {"company_id": SHARED2, "alias": "النيل"},
    {"company_id": SHARED1, "alias": "النيل للادوية"}]
ALL = [CID, PALM, TE, HERMES, SHARED1]


@pytest.fixture(scope="module")
def matcher():
    return MentionMatcher.from_rows(ROWS)


@pytest.fixture
def ctx(matcher):
    return {"now": NOW, "company_aliases": matcher}


@pytest.fixture
def cfg(cfg):
    return with_universe(cfg, SHARED1)


def company(cid, pol="positive"):
    return {"company_id": cid, "sentiment_polarity": pol,
            "sentiment_intensity": {"positive": 0.6, "negative": -0.6, "neutral": 0.0}[pol]}


def event(evidence, *cids, pol="positive", **kw):
    return make_event(evidence_text=evidence, affected_companies=[company(c, pol) for c in cids], **kw)


def evaluate(cfg, ctx, title, body, events, laya=None, **env):
    art = make_article(title=title, article_text=f"{title}\n\n{body}", company_ids=ALL)
    out = {"events": events, "confidence": 0.9}
    e = jais_envelope(out, **env)
    ps = build_packets(art, out, laya or make_laya(), {"model_name": JAIS}, 0, envelope=e)
    reps = evaluate_packets(ps, cfg, ctx)
    aa = analyze_article(reps, output=out, envelope=e, cfg=cfg)
    return reps, aa, route_article(aa, cfg=cfg)


def codes(rep):
    return {e.code for e in rep.errors}


ROUNDUP = "أخبار البورصة المصرية اليوم الخميس"
A_NEWS = "أعلنت شركة أبو قير للأسمدة نتائج أعمالها السنوية"
P_NEWS = "وقعت شركة بالم هيلز للتعمير عقد تمويل جديد مع أحد البنوك"
# (id, title, body, evidence, assigned company, expected code | None, expected route | None)
ATTRIBUTION = [
    # ---- supported
    ("name", A_NEWS, A_NEWS, A_NEWS, CID, None, None),
    ("name_with_clitic", A_NEWS, "وبالنسبة لأبو قير للأسمدة فقد زادت الأرباح", "وبالنسبة لأبو قير للأسمدة فقد زادت الأرباح",
     CID, None, None),
    ("contextual_company", A_NEWS, "وقالت الشركة في بيان إن الأرباح ارتفعت بنسبة 20%",
     "وقالت الشركة في بيان إن الأرباح ارتفعت بنسبة 20%", CID, None, None),
    ("contextual_assembly", A_NEWS, "وأقرت العمومية توزيع كوبون نقدي بواقع جنيه للسهم",
     "وأقرت العمومية توزيع كوبون نقدي بواقع جنيه للسهم", CID, None, None),
    ("contextual_board", A_NEWS, "ووافق مجلس الإدارة على مشروع توزيع الأرباح للعام المالي",
     "ووافق مجلس الإدارة على مشروع توزيع الأرباح للعام المالي", CID, None, None),
    ("contextual_missing_space_REAL_12232", A_NEWS, "ووافقت عمومية الشركةفى 27 مارس الماضى على توزيع أرباح",
     "ووافقت عمومية الشركةفى 27 مارس الماضى على توزيع أرباح", CID, None, None),
    ("contextual_with_counterparty", A_NEWS, "ووقعت الشركة عقد توريد مع المصرية للاتصالات لمدة عام",
     "ووقعت الشركة عقد توريد مع المصرية للاتصالات لمدة عام", CID, None, None),
    ("shortened_name", "«أبو قير» ترفع أرباحها", f"«أبو قير» ترفع أرباحها السنوية. {A_NEWS}", "«أبو قير» ترفع أرباحها السنوية",
     CID, None, None),
    ("alias_defined_by_article", "«هيرميس» تتم صفقة جديدة",
     "«هيرميس» تتم صفقة جديدة. أعلنت المجموعة المالية هيرميس القابضة إتمام الصفقة", "«هيرميس» تتم صفقة جديدة",
     HERMES, None, None),
    ("ambiguous_brand_defined_REAL_11586", "«WE» تقدم منتجها الجديد",
     "«WE» تقدم منتجها الجديد. أطلقت الشركة المصرية للاتصالات \"WE\" حملة إعلانية", "«WE» تقدم منتجها الجديد",
     TE, None, None),
    ("multi_company_brand_REAL_22298", "«بالم هيلز» و«WE» توقعان بروتوكول تعاون",
     "«بالم هيلز» و«WE» توقعان بروتوكول تعاون. وقعت المصرية للاتصالات WE البروتوكول",
     "«بالم هيلز» و«WE» توقعان بروتوكول تعاون", TE, None, None),
    ("company_named_in_the_sentence_before", ROUNDUP, f"{P_NEWS}. وأوضحت الشركة في بيان أن الأرباح زادت",
     "وأوضحت الشركة في بيان أن الأرباح زادت", PALM, None, None),
    ("the_company_and_a_named_counterparty", "بالم هيلز توقع عقدا مع المصرية للاتصالات",
     "بالم هيلز توقع عقدا مع المصرية للاتصالات. ووقعت الشركة عقد معاوضة مع المصرية للاتصالات لمدة عام",
     "ووقعت الشركة عقد معاوضة مع المصرية للاتصالات لمدة عام", PALM, None, None),
    ("persian_letters", "إعلان", "أعلنت المجموعة المالیة ھیرمیس القابضة نتائجها", "أعلنت المجموعة المالیة ھیرمیس القابضة نتائجها",
     HERMES, None, None),
    # ---- another company
    ("roundup_other_company_REAL_11732", ROUNDUP,
     f"المصرية للاتصالات تعدل موعد الكشف عن القوائم المالية السنوية. {P_NEWS}",
     "المصرية للاتصالات تعدل موعد الكشف عن القوائم المالية السنوية", PALM, OTHER, tx.LOOP1),
    # the headline names the assigned company: a quote about another one is not proof that it is unrelated (v1.8)
    ("other_company_quote_in_an_article_about_the_company", P_NEWS, f"{A_NEWS}. {P_NEWS}", A_NEWS, PALM, UNCERTAIN_T,
     tx.LOOP1),
    ("mentioned_elsewhere_but_not_in_this_event", A_NEWS, f"{A_NEWS}. {P_NEWS}. وأضافت أبو قير للأسمدة أن المبيعات زادت",
     "وأضافت أبو قير للأسمدة أن المبيعات زادت", PALM, OTHER, tx.LOOP1),
    ("source_company_in_the_sentence_before_but_another_one_in_the_quote", ROUNDUP,
     f"{P_NEWS}. وأوضحت الشركة أن المصرية للاتصالات زادت أرباحها", "وأوضحت الشركة أن المصرية للاتصالات زادت أرباحها",
     PALM, OTHER, tx.LOOP1),
    # v1.9: the place of "the company" in the quote does not matter; the nearest named organisation does
    ("noun_does_not_open_the_quote", ROUNDUP, f"{P_NEWS}. ارتفعت أسعار مواد البناء عالميا وقالت الشركة إنها مستعدة",
     "ارتفعت أسعار مواد البناء عالميا وقالت الشركة إنها مستعدة", PALM, None, None),
    ("two_companies_in_the_sentence_before", ROUNDUP,
     "تراجع سهم بالم هيلز وصعد سهم أبو قير للأسمدة. وأوضحت الشركة في بيان أن الأرباح زادت",
     "وأوضحت الشركة في بيان أن الأرباح زادت", PALM, UNCERTAIN_T, tx.LOOP1),
    ("other_company_with_pronoun_in_roundup", ROUNDUP,
     f"كشفت أبو قير للأسمدة عن ارتفاع صافي ربح الشركة بنسبة 10%. {P_NEWS}",
     "كشفت أبو قير للأسمدة عن ارتفاع صافي ربح الشركة بنسبة 10%", PALM, OTHER, tx.LOOP1),
    ("two_other_companies", ROUNDUP, f"تراجع سهم المصرية للاتصالات وصعد سهم أبو قير للأسمدة. {P_NEWS}",
     "تراجع سهم المصرية للاتصالات وصعد سهم أبو قير للأسمدة", PALM, OTHER, tx.LOOP1),
    # ---- material uncertainty
    ("unknown_company_in_roundup_REAL_11732e1", ROUNDUP,
     f"حددت إميرالد للتطوير موعد انعقاد الجمعية العمومية لاعتماد الأرباح. {P_NEWS}",
     "حددت إميرالد للتطوير موعد انعقاد الجمعية العمومية لاعتماد الأرباح", PALM, UNCERTAIN_T, tx.LOOP1),
    ("unknown_headline_subject_REAL_22483", "«العقارية للبنوك» توضح مستجدات حكم قضائي",
     f"وأوضحت الشركة في بيان أنه صدر حكم ضد أحد أعضاء المجلس. {P_NEWS}",
     "وأوضحت الشركة في بيان أنه صدر حكم ضد أحد أعضاء المجلس", PALM, UNCERTAIN_T, tx.LOOP1),
    ("market_wide_REAL_21293", "أسعار الأسهم في البورصة المصرية بختام التعاملات",
     f"أسعار الأسهم في البورصة المصرية بختام التعاملات. {P_NEWS}", "أسعار الأسهم في البورصة المصرية بختام التعاملات",
     PALM, UNCERTAIN_T, tx.LOOP1),
    ("sector_news", "قرار جديد لأسعار الغاز", f"قرار جديد يؤثر على قطاع الصناعات الثقيلة في مصر. {A_NEWS}",
     "قرار جديد يؤثر على قطاع الصناعات الثقيلة في مصر", CID, UNCERTAIN_T, tx.LOOP1),
    ("country_statement_REAL_11906", A_NEWS, "وقال إن مصر ستحقق الاكتفاء الذاتي من هذه السلعة خلال عامين",
     "وقال إن مصر ستحقق الاكتفاء الذاتي من هذه السلعة خلال عامين", CID, UNCERTAIN_T, tx.LOOP1),
    ("subsidiary_REAL_21700", "«هيرميس للحلول التمويلية» تعتزم إصدار سندات",
     "«هيرميس للحلول التمويلية» تعتزم إصدار سندات. وتتبع الشركة المجموعة المالية هيرميس القابضة",
     "«هيرميس للحلول التمويلية» تعتزم إصدار سندات", HERMES, AMBIGUOUS, tx.LOOP1),
    ("undefined_ambiguous_alias", "«WE» تقدم منتجها الجديد",
     "«WE» تقدم منتجها الجديد للعملاء. ومن جهة أخرى زادت إيرادات المصرية للاتصالات",
     "«WE» تقدم منتجها الجديد للعملاء", TE, AMBIGUOUS, tx.LOOP1),
    ("shared_name_grounds_nobody", ROUNDUP, "ارتفعت أرباح النيل بنسبة 10% هذا العام. النيل للادوية تعلن نتائجها",
     "ارتفعت أرباح النيل بنسبة 10% هذا العام", SHARED1, UNCERTAIN_T, tx.LOOP1),
]


class TestEvidenceAttribution:
    @pytest.mark.parametrize("title,body,evidence,cid,code,route", [c[1:] for c in ATTRIBUTION],
                             ids=[c[0] for c in ATTRIBUTION])
    def test_expected_decision_and_route(self, cfg, ctx, title, body, evidence, cid, code, route):
        [rep], _, [r] = evaluate(cfg, ctx, title, body, [event(evidence, cid)])
        assert codes(rep) == ({code} if code else set()), rep.results[1].details
        assert rep.decision.value == ("REVIEW" if code else "PASS") and rep.enters_level2 is (code is None)
        if code:
            assert r["primary_route"] == route and r["blocking_codes"] == [code]
            assert rep.errors[0].evidence and rep.errors[0].message and r["evidence"][0]["why"]
            assert rep.errors[0].finding_type == ("error" if code == OTHER else "material_uncertainty")

    def test_legitimate_multi_company_event_passes_for_both(self, cfg, ctx):
        ev = "وقعت بالم هيلز بروتوكول تعاون مع المصرية للاتصالات لخدمات الاتصالات"
        reps, _, _ = evaluate(cfg, ctx, ev, ev, [event(ev, PALM, TE)])
        assert [r.decision.value for r in reps] == ["PASS", "PASS"] and all(r.enters_level2 for r in reps)

    def test_model_confidence_and_laya_agreement_never_override_wrong_evidence(self, cfg, ctx):
        e = event("المصرية للاتصالات تعدل موعد إعلان النتائج", PALM)
        out = {"events": [e], "confidence": 1.0}
        art = make_article(title=ROUNDUP, article_text=f"{ROUNDUP}\n{e['evidence_text']}. {P_NEWS}", company_ids=ALL)
        [rep] = evaluate_packets(build_packets(art, out, make_laya(0.98, 0.01, 0.01), {"model_name": JAIS}), cfg, ctx)
        assert rep.decision.value == "REVIEW" and rep.diagnostics["llm_laya_comparison"] == "agree"

    def test_switched_off_it_is_the_v11_observation(self, cfg, ctx):
        cfg["guardrails"]["G2_target_grounding"]["evidence_attribution"]["enabled"] = False
        [rep], _, _ = evaluate(cfg, ctx, ROUNDUP, f"المصرية للاتصالات تعدل موعد النتائج. {P_NEWS}",
                               [event("المصرية للاتصالات تعدل موعد النتائج", PALM)])
        assert rep.decision.value == "PASS" and "company_not_named_in_evidence" in rep.conflict_flags

    def test_company_missing_from_the_source_tags_passes(self, cfg, ctx):
        art = make_article(title=A_NEWS, article_text=A_NEWS, company_ids=[PALM])
        out = {"events": [event(A_NEWS, CID)], "confidence": 0.9}
        [rep] = evaluate_packets(build_packets(art, out, make_laya(), {"model_name": JAIS}), cfg, ctx)
        assert codes(rep) == set() and rep.decision.value == "PASS"

    def test_every_transaction_participant_is_supported_whatever_the_tags(self, cfg, ctx):
        ev = "عمومية بالم هيلز توافق على إبرام عقد معاوضة مع المصرية للاتصالات"
        art = make_article(title=ev, article_text=ev, company_ids=[PALM])
        out = {"events": [event(ev, PALM, TE)], "confidence": 0.9}
        reps = evaluate_packets(build_packets(art, out, make_laya(), {"model_name": JAIS}), cfg, ctx)
        assert [r.decision.value for r in reps] == ["PASS", "PASS"]

    def test_a_short_or_excluded_name_is_uncertain_and_an_absent_one_is_an_error(self, cfg, ctx):
        t = "هيرميس للوساطة تتصدر شركات السمسرة"
        [rep], _, _ = evaluate(cfg, ctx, t, t, [event(t, HERMES)])
        assert codes(rep) == {"company_not_mentioned"} and rep.errors[0].finding_type == "material_uncertainty"
        [rep], _, _ = evaluate(cfg, ctx, A_NEWS, A_NEWS, [event(A_NEWS, HERMES)])
        assert codes(rep) == {"company_not_mentioned"} and rep.errors[0].finding_type == "error"

    def test_several_findings_are_all_kept(self, cfg, ctx):
        art = make_article(title=ROUNDUP, article_text=f"{A_NEWS}. {P_NEWS}", company_ids=[CID])
        out = {"events": [event(A_NEWS, PALM, event_status="maybe")], "confidence": 0.9}
        reps = evaluate_packets(build_packets(art, out, make_laya(), {"model_name": JAIS}), cfg, ctx)
        assert codes(reps[0]) == {OTHER, "invalid_category"}


def sentiment(cfg, ctx, pol, laya, n_events=1, cids=(CID,)):
    evs = [event(A_NEWS, *cids, pol=pol)] + [event(f"{A_NEWS} للعام الماضي", CID, pol=pol, event_type="other")
                                             for _ in range(n_events - 1)]
    body = f"{A_NEWS} للعام الماضي. وتشارك بالم هيلز"
    return evaluate(cfg, ctx, A_NEWS, body, evs, laya=laya)


def laya(label, stable=True):
    p = {"positive": (0.9, 0.05, 0.05), "negative": (0.05, 0.9, 0.05), "neutral": (0.1, 0.1, 0.8)}[label]
    r = make_laya(*p, predicted_sentiment=label)
    names = ("sentiment_positive_probability", "sentiment_negative_probability", "sentiment_neutral_probability")
    same = dict(zip(names, p), predicted_sentiment=label)
    other = "neutral" if label != "neutral" else "positive"
    q = {"positive": (0.6, 0.2, 0.2), "neutral": (0.2, 0.2, 0.6)}[other]
    r["aggregation_results"] = {"equal_mean": same, "token_weighted_mean": same if stable else
                                dict(zip(names, q), predicted_sentiment=other)}
    return r


class TestMaterialSentimentDisagreement:
    @pytest.fixture(autouse=True)
    def stability(self, monkeypatch):
        """Laya aggregation stability is computed from the aggregation block (tested elsewhere); here it is set."""
        from egx_mi.nlp.evaluation_layer import guardrails
        real = guardrails.laya_diagnostics
        monkeypatch.setattr(guardrails, "laya_diagnostics", lambda r: {
            **real({k: v for k, v in r.items() if k != "aggregation_results"}),
            "methods_agree_recomputed": r["aggregation_results"]["token_weighted_mean"]
            == r["aggregation_results"]["equal_mean"]})
        monkeypatch.setattr(guardrails, "validate_laya_record", lambda *a: [])

    @pytest.mark.parametrize("pol,lab,stable,n,cids,review", [
        ("positive", "negative", True, 1, (CID,), True), ("negative", "positive", True, 1, (CID,), True),
        ("positive", "positive", True, 1, (CID,), False), ("positive", "neutral", True, 1, (CID,), True),
        ("neutral", "negative", True, 1, (CID,), True), ("positive", "negative", False, 1, (CID,), True),
        ("positive", "negative", True, 2, (CID,), True)],
        ids=["opposite", "opposite_reversed", "agree", "neutral_vs_directional", "directional_vs_neutral",
             "unstable_laya", "two_events_same_polarity"])
    def test_unexplained_disagreements_are_material(self, cfg, ctx, pol, lab, stable, n, cids, review):
        cfg["guardrails"]["G4_independent_signals"]["unexplained_disagreement"] = "review"
        reps, _, routes = sentiment(cfg, ctx, pol, laya(lab, stable), n, cids)
        assert ("material_sentiment_disagreement" in codes(reps[0])) is review
        assert reps[0].decision.value == ("REVIEW" if review else "PASS")
        g4 = next(r for r in reps[0].results if r.guardrail == "G4")
        assert not g4.mandatory and g4.status.value != "fail"                 # G4 stays an independent comparison
        if review:
            assert routes[0]["primary_route"] == tx.LOOP1 and reps[0].reason_type == "material_uncertainty"

    def test_policy_can_be_switched_off(self, cfg, ctx):
        cfg["guardrails"]["G4_independent_signals"].update(comparable_opposite_direction="flag",
                                                           unexplained_disagreement="flag")
        reps, _, _ = sentiment(cfg, ctx, "positive", laya("negative"))
        assert reps[0].decision.value == "PASS" and "laya_llm_opposite_direction" in reps[0].conflict_flags


def pc(candidates, emitted, *reasons, status="complete", **kw):
    return {"status": status, "candidate_events": candidates, "emitted_events": emitted,
            "dropped": [{"stage": "attribution", "reason": r} for r in reasons], **kw}


LOST = "attribution_validation_failed"
# (id, number of events, envelope, state, unit decision, article level2 status)
GENERATION = [
    ("legit_empty", 0, NO_EVENT, "success_empty", "PASS", "released"),
    ("legit_empty_filtered", 0, {"pipeline_completeness": pc(1, 0, "not_linked")}, "success_empty", "PASS", "released"),
    ("unknown_status", 0, {}, "empty_unverified", "REVIEW", "none"),
    ("status_without_completeness", 0, {"generation_status": "success"}, "empty_unverified", "REVIEW", "none"),
    ("failed_as_empty", 0, {"generation_status": "failed"}, "failed_generation", "REVIEW", "none"),
    ("run_error_as_empty", 0, {"run_error": "CUDA out of memory", **NO_EVENT}, "failed_generation", "REVIEW", "none"),
    ("all_events_lost", 0, {"pipeline_completeness": pc(1, 0, LOST)}, "complete_event_loss", "REVIEW", "none"),
    ("unaccounted_candidate", 0, {"pipeline_completeness": pc(2, 0, "not_linked")}, "empty_unverified", "REVIEW", "none"),
    ("offline_completeness_cannot_certify", 0, {"pipeline_completeness": pc(0, 0, source="offline_trace_derived")},
     "empty_unverified", "REVIEW", "none"),
    ("invalid_completeness", 0, {"pipeline_completeness": {"status": "fine"}}, "empty_unverified", "REVIEW", "none"),
    ("events_complete", 1, {"pipeline_completeness": pc(1, 1)}, "success_with_events", "PASS", "released"),
    ("events_missing_metadata", 1, {}, "success_with_events_completeness_unknown", "PASS", "released"),
    ("partial_loss", 1, {"pipeline_completeness": pc(2, 1, LOST, status="partial")}, "partial_event_loss", "PASS", "held"),
    ("undetermined_drop", 1, {"pipeline_completeness": pc(2, 1, "something_new")}, "partial_event_loss", "PASS", "held"),
    ("count_mismatch", 1, {"pipeline_completeness": pc(3, 3)}, "inconsistent_metadata", "PASS", "held"),
    ("failed_but_events", 1, {"run_error": "timeout"}, "inconsistent_metadata", "PASS", "held"),
]


class TestGenerationStatus:
    @pytest.mark.parametrize("n,env,state,decision,level2", [c[1:] for c in GENERATION], ids=[c[0] for c in GENERATION])
    def test_state_decision_and_release(self, cfg, ctx, n, env, state, decision, level2):
        [rep], _, [r] = evaluate(cfg, ctx, A_NEWS, A_NEWS, [event(A_NEWS, CID)] * n, **env)
        rel = rep.article_release
        assert (rel["generation_state"], rep.decision.value, rel["level2_status"]) == (state, decision, level2)
        assert rep.enters_level2 is (level2 == "released")
        if decision == "REVIEW":
            assert r["primary_route"] == tx.UPSTREAM                          # never a model correction
        if level2 == "held":
            assert rel["article_decision"] == "REVIEW" and rel["hold_reasons"][0]["codes"]
            assert any(s["route"] == tx.UPSTREAM and s.get("article_level") for s in r["secondary_routes"])

    def test_missing_provenance_is_recorded_not_invented(self, cfg, ctx):
        [rep], _, _ = evaluate(cfg, ctx, A_NEWS, A_NEWS, [event(A_NEWS, CID)], model_version=None, prompt_version=None)
        assert rep.article_release["missing_metadata"] == ["generation_status", "model_version", "prompt_version",
                                                           "pipeline_completeness"]
        assert rep.versions.get("model_version") is None and rep.decision.value == "PASS"

    def test_missing_output_is_not_an_empty_result(self, cfg, ctx):
        ps = build_packets(make_article(), None, make_laya(), {"model_name": JAIS}, 0, envelope=jais_envelope(None))
        [rep] = evaluate_packets(ps, cfg, ctx)
        assert rep.article_release["generation_state"] == "missing_prediction" and codes(rep) == {"missing_model_output"}


class TestArticleRelease:
    GOOD_BAD = (event(A_NEWS, CID), event("المصرية للاتصالات تعدل موعد إعلان النتائج", CID, event_type="other"))
    BODY = f"{A_NEWS}. المصرية للاتصالات تعدل موعد إعلان النتائج"

    def test_one_unresolved_unit_holds_the_article_and_keeps_decisions(self, cfg, ctx):
        reps, _, _ = evaluate(cfg, ctx, ROUNDUP, self.BODY, list(copy.deepcopy(self.GOOD_BAD)))
        assert [r.decision.value for r in reps] == ["PASS", "REVIEW"] and not any(r.enters_level2 for r in reps)
        rel = reps[0].article_release
        assert rel["article_decision"] == "REVIEW" and rel["held_units"] == [reps[0].packet_id[:-3]]
        assert rel["hold_reasons"][0]["codes"] == [OTHER]

    def test_protection_off_releases_the_passed_unit(self, cfg, ctx):
        cfg["decision"]["article_release_protection"] = False
        reps, _, _ = evaluate(cfg, ctx, ROUNDUP, self.BODY, list(copy.deepcopy(self.GOOD_BAD)))
        assert [r.enters_level2 for r in reps] == [True, False]

    def test_other_articles_are_not_held(self, cfg, ctx):
        ps = []
        for aid, evs in (("1", self.GOOD_BAD), ("2", self.GOOD_BAD[:1])):
            art = make_article(article_id=aid, title=ROUNDUP, article_text=self.BODY, company_ids=ALL,
                               url=f"https://example.test/{aid}")
            ps += build_packets(art, {"events": list(copy.deepcopy(evs)), "confidence": 0.9}, make_laya(article_id=aid),
                                {"model_name": JAIS})
        assert [r.enters_level2 for r in evaluate_packets(ps, cfg, ctx)] == [False, False, True]


class TestLoop1:
    BODY = f"{ROUNDUP}\n\nالمصرية للاتصالات تعدل موعد إعلان النتائج. {P_NEWS}"
    BAD: ClassVar = {"events": [event("المصرية للاتصالات تعدل موعد إعلان النتائج", PALM)], "confidence": 0.9}
    GOOD: ClassVar = {"events": [event(P_NEWS, PALM)], "confidence": 0.9}

    def run(self, cfg, ctx, output, script, **kw):
        art = make_article(title=ROUNDUP, article_text=self.BODY, company_ids=ALL)
        return run_loop(cfg, ctx, output, copy.deepcopy(script), article=art, **kw)

    def test_packet_explains_the_problem_and_the_correction_is_released(self, cfg, ctx):
        out, repo, prov = self.run(cfg, ctx, self.BAD, [self.GOOD])
        assert out["stop_reason"] == "passed" and out["article_release"]["level2_status"] == "released"
        p = prov.calls[0].feedback_packet
        err = p["targets"][0]["errors"][0]
        assert err["error_code"] == OTHER and err["guardrail"] == "G2" and TE in err["why_questionable"]
        assert p["remaining_attempts"] == 1 and p["originating_model"]["model_name"] == JAIS
        text = " ".join(p["corrective_instructions"])
        assert "positive" not in text and "higher" not in text
        assert [r["payload"]["article_decision"] for r in repo.records("article_release")] == ["PASS"]

    def test_a_correction_that_introduces_a_new_error_is_not_accepted(self, cfg, ctx):
        worse = {"events": [event(P_NEWS, PALM, event_status="maybe")], "confidence": 0.9}
        out, _, prov = self.run(cfg, ctx, self.BAD, [worse, worse])
        assert len(prov.calls) == 2 and out["level2_units"] == [] and out["stop_reason"] == "budget_exhausted"

    def test_confirmed_error_is_rejected_after_two_attempts(self, cfg, ctx):
        still = [copy.deepcopy(self.BAD) for _ in range(3)]
        out, _, prov = self.run(cfg, ctx, self.BAD, still)
        assert len(prov.calls) <= 2 and set(out["final_decisions"].values()) == {"REJECT"}

    def test_uncertainty_is_rejected_after_two_completed_attempts(self, cfg, ctx):
        unsure = {"events": [event("المصرية تعدل موعد إعلان نتائج العام", PALM)], "confidence": 0.9}
        art = make_article(title=ROUNDUP, article_text=f"المصرية تعدل موعد إعلان نتائج العام. {P_NEWS}", company_ids=ALL)
        out, _, _ = run_loop(cfg, ctx, unsure, [copy.deepcopy(unsure), copy.deepcopy(unsure)], article=art)
        assert set(out["final_decisions"].values()) == {"REJECT"} and out["level2_units"] == []
        assert out["attempts_used"] == 2 and out["article_release"]["rejected_after_corrections"]
        assert out["article_release"]["hold_reasons"][0]["codes"]                  # the unresolved finding is recorded

    def test_removing_the_unsupported_event_is_a_valid_correction(self, cfg, ctx):
        out, _, _ = self.run(cfg, ctx, self.BAD, [{"events": [], "confidence": 0.9}])
        assert out["stop_reason"] == "passed" and out["article_release"]["generation_state"] == "success_empty"

    def test_a_correction_never_releases_events_lost_upstream(self, cfg, ctx):
        env = jais_envelope(self.BAD, pipeline_completeness=pc(2, 1, LOST, status="partial"))
        out, _, _ = self.run(cfg, ctx, self.BAD, [self.GOOD], envelope=env)
        assert set(out["final_decisions"].values()) == {"PASS"} and out["level2_units"] == []
        assert out["article_release"]["level2_status"] == "held"


class TestStorageLoop2AndApi:
    TITLE, BODY = ROUNDUP, f"{ROUNDUP}\n\nالمصرية للاتصالات تعدل موعد إعلان النتائج. {A_NEWS}"

    def inputs(self, aid, kind):
        ev = {"wrong": [event("المصرية للاتصالات تعدل موعد إعلان النتائج", CID)], "good": [event(A_NEWS, CID)],
              "empty": []}[kind]
        out = {"events": ev, "confidence": 0.9, "news_type": "direct"}
        return (make_article(article_id=aid, title=self.TITLE, article_text=self.BODY, company_ids=ALL,
                             url=f"https://example.test/{aid}"), jais_envelope(out, article_id=aid), make_laya(article_id=aid))

    @pytest.fixture
    def svc(self, tmp_path, matcher):
        s = FeedbackService(repository_path=tmp_path / "fb.jsonl", queue_path=tmp_path / "q.jsonl",
                            context={"now": NOW, "company_aliases": matcher})
        for i in range(3):
            for kind in ("wrong", "good", "empty"):
                s.loop1(*self.inputs(f"{kind}{i}", kind))
        return s

    def test_persisted_searchable_and_idempotent(self, svc, matcher):
        n = len(svc.repository.records())
        again = FeedbackService(repository_path=svc.repository.path, queue_path=svc.queue_path,
                                context={"now": NOW, "company_aliases": matcher})
        assert again.loop1(*self.inputs("wrong0", "wrong"))["resumed"] and len(again.repository.records()) == n
        assert len(again.search(error_code=OTHER, correction_status="pending_external")) == 3
        assert len(again.search(finding_type="missing_information")) == 3
        assert len(again.search(level2_status="released")) == 3 and len(again.search(article_decision="REVIEW")) == 6
        assert len(again.repository.records("article_release")) == 9

    def test_loop2_separates_errors_suspicions_and_observations(self, svc):
        res = analyze_patterns(svc.repository.records(), svc.cfg)
        p = {x["pattern"]: x for x in res["patterns"]}
        assert set(p) == {"evidence_company_mismatch", "missing_generation_metadata"}
        wrong, meta = p["evidence_company_mismatch"], p["missing_generation_metadata"]
        assert (wrong["distinct_articles"], wrong["applicable_denominator"]) == (3, 9)
        assert wrong["evidence_status"] == "rule_confirmed_errors" and meta["evidence_status"] == "unverified_suspicions"
        assert not any(x["improvement"]["target"].startswith("component_") for x in p.values())    # a person first
        legacy = [o for o in res["observations"] if o["kind"] == "compatibility"]
        assert len(legacy) == 1 and legacy[0]["occurrences"] == 9 and legacy[0]["evidence_status"] == "informational"

    def test_legacy_notes_create_no_route_but_stay_in_the_analysis(self, svc):
        a = svc.repository.records("error_analysis")[0]["payload"]["units"][0]
        r = svc.repository.records("routing")[0]["payload"]["routes"][0]
        assert a["compatibility_notes"] and not any(tx.is_compatibility_flag(s.get("flag")) for s in r["secondary_routes"])

    def test_api_equals_batch_and_level2_never_gets_a_held_article(self, tmp_path):
        testclient = pytest.importorskip("fastapi.testclient")
        from egx_mi.nlp.evaluation_layer.api import create_app
        cid_text = "أعلنت ابوقير للاسمدة نتائج أعمالها السنوية"
        two = {"events": [event(cid_text, CID), event("أسعار الأسهم في البورصة المصرية اليوم", CID, event_type="other")],
               "confidence": 0.9}
        art = make_article(title=ROUNDUP, article_text=f"{cid_text}. أسعار الأسهم في البورصة المصرية اليوم")
        files = {"a": art, "e": jais_envelope(two), "l": make_laya()}
        for k, v in files.items():
            (tmp_path / f"{k}.jsonl").write_text(json.dumps(v, ensure_ascii=False), encoding="utf-8")
        res = evaluate_files(tmp_path / "a.jsonl", tmp_path / "e.jsonl", tmp_path / "o", laya_path=tmp_path / "l.jsonl",
                             aliases_path=[ALIAS_CSV], feedback_repository_path=tmp_path / "fb.jsonl")
        c = testclient.TestClient(create_app(FeedbackService(aliases_path=ALIAS_CSV)))
        body = {"article": art, "extraction": files["e"], "laya": files["l"]}
        api = c.post("/v1/evaluation/evaluate", json=body).json()
        assert [(u["decision"], u["enters_level2"]) for u in api["units"]] == \
            [(r.decision.value, r.enters_level2) for r in res["reports"]] == [("PASS", False), ("REVIEW", False)]
        assert api["article_release"] == res["reports"][0].article_release
        assert (tmp_path / "o" / "level2_input.jsonl").read_text(encoding="utf-8") == ""
        assert c.post("/v1/feedback/loop1", json=body).json()["article_release"]["level2_status"] == "held"
        row = json.loads((tmp_path / "o" / "article_release.jsonl").read_text(encoding="utf-8"))
        assert row["level2_status"] == "held" and row["article_decision"] == "REVIEW"


@pytest.mark.parametrize("override", [
    {"guardrails": {"G1_schema": {"generation_completeness": {"empty_events_policy": "ignore"}}}},
    {"guardrails": {"G2_target_grounding": {"evidence_attribution": {"contextual_references": []}}}},
    {"guardrails": {"G4_independent_signals": {"comparable_opposite_direction": "reject"}}},
    {"guardrails": {"G4_independent_signals": {"unexplained_disagreement": "ignore"}}},
    {"decision": {"article_release_protection": "yes"}}])
def test_invalid_settings_are_refused(override):
    with pytest.raises(ConfigError):
        load_config(overrides=override)
