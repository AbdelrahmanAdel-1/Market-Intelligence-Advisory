"""v0.7 regression tests: G2 Option D mention matching, G1 duplicate / conflicting company records, Laya method
names, missing-Laya article records (G4-06), G7 calendar uncertainty after the cutoff, G8 run isolation.

The alias reference used here is a TEST fixture (fixtures/g2_mention_reference_TEST.csv, a subset of the research
reference). Scenario texts are synthetic."""
import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

from el_helpers import CID, TEXT, make_article, make_company, make_event, make_laya, packets_for
from egx_mi.nlp.evaluation_layer.company_mentions import MentionAlias, MentionMatcher, fold
from egx_mi.nlp.evaluation_layer.contracts import Decision
from egx_mi.nlp.evaluation_layer.pipeline import evaluate_packets
from egx_mi.nlp.evaluation_layer.run import OutputDirectoryInUse, evaluate_files, load_aliases
from egx_mi.nlp.evaluation_layer.trading_calendar import TradingCalendar

FIX = Path(__file__).parent / "fixtures" / "g2_mention_reference_TEST.csv"
T = {"EAST": "EGXCO_EGS37091C013", "ABUK": "EGXCO_EGS38191C010", "SWDY": "EGXCO_EGS3G0Z1C014",
     "GBCO": "EGXCO_EGS673T1C012", "ASCM": "EGXCO_EGS10001C013", "MASR": "EGXCO_EGS65571C019",
     "HRHO": "EGXCO_EGS69101C011", "COMI": "EGXCO_EGS60121C018", "EGAL": "EGXCO_EGS3E181C010",
     "ISPH": "EGXCO_EGS512O1C012", "SKPC": "EGXCO_EGS380S1C017", "PHAR": "EGXCO_EGS38081C013",
     "ETEL": "EGXCO_EGS48031C016", "PHDC": "EGXCO_EGS655L1C012"}
D22 = date(2022, 1, 10)


def codes(rep, g=None):
    return {e.code for e in rep.errors if g is None or e.guardrail == g}


def res(rep, g):
    return next(r for r in rep.results if r.guardrail == g)


def run(cfg, ctx, packets, **extra):
    return evaluate_packets(packets, cfg, {**ctx, **extra})


@pytest.fixture(scope="module")
def ref():
    return MentionMatcher.from_csv(FIX)


# ------------------------------------------------------------------------------------------- matcher (G2, Option D)
SCENARIOS = [   # id, ticker, text, date, expected grounded   (subset of the 39 v0.6.2 controlled scenarios)
    ("N1", "EAST", "تعد الشركة من أكبر المصدرين في Middle East وأفريقيا.", D22, False),
    ("N1b", "EAST", "مؤتمر MIDDLE EAST للطاقة يبدأ غدا في القاهرة.", D22, False),
    ("T03", "EAST", "ارتفع سهم EAST بنسبة 2% في البورصة اليوم.", D22, True),
    ("T06", "EAST", "ارتفعت أرباح مصر للألومنيوم خلال الربع الأول.", D22, False),
    ("T07", "ABUK", "بدء تحويل قطار أبو قير إلى مترو في الإسكندرية.", D22, False),
    ("T08", "SWDY", "السويدي كابيتال تطلق شركة للتمويل الاستهلاكي.", D22, False),
    ("T09b", "GBCO", "افتتاح معرض AUTO SHOW للسيارات الشهر المقبل.", D22, False),
    ("T10", "ASCM", "ارتفع سهم أوراسكوم للتنمية مصر بنسبة 3%.", D22, False),
    ("T11", "MASR", "أعلنت مدينة مصر للإسكان والتعمير عن مشروع جديد.", D22, False),      # v0.7 validity overlay
    ("T12", "MASR", "أعلنت مدينة نصر للإسكان والتعمير عن مشروع جديد.", D22, True),
    ("T12b", "MASR", "أعلنت مدينة نصر للإسكان والتعمير عن مشروع جديد.", date(2024, 1, 10), False),
    ("T13b", "MASR", "افتتاح مستشفى جديد في حي مدينة نصر.", D22, False),
    ("T14", "HRHO", "المجموعة المالية هيرميس للحلول التمويلية توقع عقد تأجير.", D22, False),
    ("T14b", "COMI", "تصدرت التجاري الدولي للسمسرة تعاملات البورصة.", D22, False),
    ("T16", "EGAL", "ارتفع سهم الألومنيوم العربية بنسبة 4%.", D22, False),
    ("T17", "EAST", "حققت الشرقية – ايسترن كومباني أرباحا قياسية.", D22, True),
    ("T18", "SKPC", "سيدبك تتعاون مع ران جاس.", D22, True),
    ("T18c", "COMI", "أعلن CIB عن نتائج الربع الثالث.", D22, True),
    ("T19", "ETEL", "قدمت الحكومة دعما للمصرية للاتصالات.", D22, True),
    ("T20", "PHAR", "تعاقد مع شركة pharmdule morimatsu لبناء المصنع.", D22, False),
    ("T21", "ISPH", "افتتاح مستشفى ابن سينا التخصصي.", D22, False),
    # v0.7 post-evaluation refinements
    ("R1", "HRHO", "واصلت شهادة إيداع شركة هيرميس ارتفاعها في لندن.", D22, True),
    ("R1n", "HRHO", "قال رئيس قطاع البحوث في هيرميس إن السوق سيتراجع.", D22, False),
    ("R2", "MASR", "تراجع سهم حق اكتتاب شركة مدينة نصر بنسبة 6%.", D22, True),
    ("R2n", "MASR", "افتتاح فرع جديد في مدينة نصر.", D22, False),
    ("R3", "GBCO", "قالت شركة جي بي غبور وكلاء هيونداي إنها ستورد 280 سيارة.", D22, True),
    ("R3n", "GBCO", "قالت عائلة غبور إنها ستستثمر في قطاع جديد.", D22, False),
    ("R4", "COMI", "تصدرت التجاري الدولي للسمسرة السوق. واحتلت شركة التجاري الدولي المركز الأول.", D22, False),
    ("R4ok", "COMI", "ارتفع سهم البنك التجاري الدولي. وتصدرت التجاري الدولي للسمسرة السوق.", D22, True),
]


@pytest.mark.parametrize("sid,tk,text,d,exp", SCENARIOS, ids=[s[0] for s in SCENARIOS])
def test_controlled_mention_scenarios(ref, sid, tk, text, d, exp):
    assert ref.match(T[tk], "", text, d)["grounded"] is exp


def test_headline_location_and_audit_fields(ref):
    m = ref.match(T["ABUK"], "أبوقير للأسمدة تعلن نتائج أعمالها", "ارتفعت المبيعات بنسبة 20%.", D22)
    assert m["grounded"] and m["location"] == "headline" and m["alias_status"] == "verified_safe"
    assert m["matched_alias"] and m["alias_source"] and m["rule"] and m["historical_validity"] in ("valid", "no_window")


def test_unverified_and_rejected_never_ground():
    a = [MentionAlias("X", "شركة اختبار", "unverified_candidate"), MentionAlias("X", "اختبار ثان", "rejected"),
         MentionAlias("X", "اسم مؤكد")]
    m = MentionMatcher(a)
    assert not m.match("X", "", "شركة اختبار و اختبار ثان", D22)["grounded"]
    assert m.match("X", "", "قال اسم مؤكد", D22)["grounded"]


def test_shared_alias_is_ambiguous_and_never_grounds():
    m = MentionMatcher([MentionAlias("X", "البورصه"), MentionAlias("Y", "البورصه")])
    r = m.match("X", "", "ارتفعت مؤشرات البورصة", D22)
    assert not r["grounded"] and r["status"] == "ambiguous_only" and r["ambiguous"]


def test_no_substring_or_partial_matching():
    m = MentionMatcher([MentionAlias("X", "شرك"), MentionAlias("Y", "اسكوم")])
    assert not m.match("X", "", "أعلنت الشركة نتائجها", D22)["grounded"]
    assert not m.match("Y", "", "أوراسكوم للتنمية", D22)["grounded"]
    assert m.match("Y", "", "وأسكوم تعلن", D22)["grounded"]                     # one clitic is allowed


def test_reference_loader_legacy_and_overlay(tmp_path):
    p1 = tmp_path / "reg.csv"
    p1.write_text("company_id,alias\nX,ABCD\nX,شركة إكس للتجارة\n", encoding="utf-8")
    p2 = tmp_path / "corr.csv"
    p2.write_text("company_id,alias,verification_status,valid_from\nX,شركة إكس للتجارة,verified_safe,2023-01-01\n",
                  encoding="utf-8")
    m = load_aliases([p1, p2])
    assert not m.match("X", "", "قالت شركة إكس للتجارة", D22)["grounded"]          # overlay: valid from 2023
    assert m.match("X", "", "ارتفع سهم ABCD", D22)["grounded"]                    # legacy ticker: cue + upper case
    assert not m.match("X", "", "abcd و ABCD فقط", D22)["grounded"]               # ticker without a market cue
    bad = tmp_path / "bad.csv"
    bad.write_text("company_id,alias,verification_status\nX,اسم,maybe\n", encoding="utf-8")
    with pytest.raises(ValueError):
        load_aliases(bad)
    with pytest.raises(ValueError):
        MentionMatcher.from_csv(_no_alias_col(tmp_path))


def _no_alias_col(tmp_path):
    p = tmp_path / "x.csv"
    p.write_text("company_id,name\nX,abc\n", encoding="utf-8")
    return p


def test_fold_unifies_punctuation_and_letter_variants():
    assert fold("الشرقية – ايسترن كومباني") == fold("الشرقيه - ايسترن  كومباني")


# ------------------------------------------------------------------------------------------- G2 in the pipeline
def test_g2_mention_details_and_codes(cfg, ctx, ref):
    [ok] = run(cfg, ctx, packets_for(), company_aliases=ref)
    g2 = res(ok, "G2")
    assert ok.decision == Decision.PASS and g2.details["checks"]["entity_mention"] == "pass"
    assert {"matched_alias", "alias_source", "location", "rule", "historical_validity", "ambiguous"} <= set(
        g2.details["mention"])
    art = make_article(article_text="قطار أبو قير " + TEXT.split("\n\n")[1].replace("ابوقير للاسمدة والصناعات الكيماوية", "الشركة"))
    [bad] = run(cfg, ctx, packets_for(article=art, event=make_event(evidence_text="قطار أبو قير")),
                company_aliases=ref)
    assert "company_not_mentioned" in codes(bad, "G2") and bad.decision == Decision.REVIEW and not bad.enters_level2


def test_g2_matcher_built_once_per_run(cfg, ctx):
    ctx2 = {**ctx, "company_aliases": {CID: ["ابوقير للاسمده"]}}
    reps = evaluate_packets(packets_for() + packets_for(article=make_article(article_id="2")), cfg, ctx2)
    assert all(r.decision == Decision.PASS for r in reps)
    assert isinstance(ctx2["company_aliases"], dict)               # the caller's context is not modified


def test_g2_other_checks_preserved(cfg, ctx, ref):
    [rep] = run(cfg, ctx, packets_for(company=make_company(company_id="ABUK")), company_aliases=ref)
    assert "company_id_not_canonical" in codes(rep, "G2")
    [rep] = run(cfg, ctx, packets_for(article=make_article(company_ids=[T["EAST"]])), company_aliases=ref)
    assert "company_not_in_candidates" in codes(rep, "G2")


# ------------------------------------------------------------------------------------------- G1 duplicates
def _decisions(reps):
    return [(r.company_id, r.decision.value, sorted(codes(r))) for r in reps]


def test_identical_duplicates_first_kept_rest_rejected(cfg, ctx):
    ev = make_event(affected_companies=[make_company(), make_company(), make_company()])
    reps = run(cfg, ctx, packets_for(ev))
    assert [r.decision for r in reps] == [Decision.PASS, Decision.REJECT, Decision.REJECT]
    assert all(codes(r) == {"duplicate_company_record"} for r in reps[1:])
    assert len({r.packet_id for r in reps}) == 3 and sum(r.enters_level2 for r in reps) == 1


def test_conflicting_duplicates_all_review_other_companies_unaffected(cfg, ctx):
    other = make_company(company_id="EGXCO_EGS3E181C010")
    ev = make_event(affected_companies=[make_company(), other, make_company(sentiment_polarity="negative")])
    reps = run(cfg, ctx, packets_for(ev, article=make_article(company_ids=[CID, other["company_id"]])))
    by = [(r.company_id, r.decision) for r in reps]
    assert by[0] == (CID, Decision.REVIEW) and by[2] == (CID, Decision.REVIEW)
    assert "conflicting_company_records" in codes(reps[0]) and "conflicting_company_records" in codes(reps[2])
    assert "conflicting_company_records" not in codes(reps[1]) and "duplicate_company_record" not in codes(reps[1])
    assert not reps[0].enters_level2 and not reps[2].enters_level2


def test_conflict_plus_identical_copy(cfg, ctx):
    ev = make_event(affected_companies=[make_company(sentiment_intensity=0.3), make_company(),
                                        make_company(sentiment_intensity=0.3)])
    reps = run(cfg, ctx, packets_for(ev))
    assert [r.decision for r in reps] == [Decision.REVIEW, Decision.REVIEW, Decision.REJECT]
    assert codes(reps[2]) >= {"duplicate_company_record"}
    assert not any(r.enters_level2 for r in reps)


def test_duplicate_in_later_position_and_separate_events(cfg, ctx):
    other = make_company(company_id="EGXCO_EGS3E181C010")
    e1 = make_event(affected_companies=[other, make_company()])
    e2 = make_event(event_type="earnings", affected_companies=[make_company()])  # same company, another event: fine
    art = make_article(company_ids=[CID, other["company_id"]])
    reps = run(cfg, ctx, packets_for(output={"events": [e1, e2]}, article=art))
    assert not any("duplicate_company_record" in codes(r) or "conflicting_company_records" in codes(r) for r in reps)


def test_article_id_mismatch_stays_reject_and_out_of_level2(cfg, ctx):
    reps = run(cfg, ctx, packets_for(output={"article_id": "999999", "events": [make_event()]}))
    assert all(r.decision == Decision.REJECT and "article_id_mismatch" in codes(r) and not r.enters_level2
               for r in reps)


# G1-25 (unknown selected aggregation method): test_evidence_and_reliability.py::test_incorrect_laya_aggregation_metadata


# ------------------------------------------------------------------------------------------- record integration
@pytest.mark.parametrize("name,output,laya,has_out,exp_codes,kind", [
    ("empty_events_valid_laya", {"events": []}, "default", True, set(), "article_sentiment"),
    ("empty_events_missing_laya", {"events": []}, None, True, {"missing_laya_record"}, "article_sentiment"),
    ("missing_extraction_valid_laya", None, "default", True, {"missing_model_output"}, "event_company"),
    ("missing_extraction_missing_laya", None, None, True, {"missing_model_output"}, "event_company"),
    ("malformed_extraction_valid_laya", "{not json", "default", True, {"invalid_model_json"}, "event_company"),
    ("no_extraction_file_missing_laya", None, None, False, {"missing_laya_record"}, "article_sentiment"),
])
def test_missing_inputs_never_disappear(cfg, ctx, name, output, laya, has_out, exp_codes, kind):
    from egx_mi.nlp.evaluation_layer.adapters import build_packets
    lay = make_laya() if laya == "default" else laya
    ps = build_packets(make_article(), output, lay, {"model_name": "qwen3.5:9b"}, 0, has_llm_output=has_out)
    assert len(ps) == 1 and ps[0].record_kind == kind
    [rep] = run(cfg, ctx, ps)
    assert codes(rep) == exp_codes
    if exp_codes:
        assert rep.decision == Decision.REVIEW and not rep.enters_level2
    if laya is None:
        assert rep.vector_9d is None or rep.vector_9d["D7_positive_probability"] is None


def test_valid_events_missing_laya_g4_informational(cfg, ctx):
    [rep] = run(cfg, ctx, packets_for(laya=None))
    assert rep.decision == Decision.PASS and res(rep, "G4").status.value == "not_evaluated"


def test_valid_events_malformed_laya_review(cfg, ctx):
    [rep] = run(cfg, ctx, packets_for(laya=make_laya(pos=1.4)))
    assert "invalid_probability" in codes(rep, "G1") and rep.decision == Decision.REVIEW


# ------------------------------------------------------------------------------------------- G7
GAP = date(2022, 6, 30)            # Thursday without an observed session (not a declared holiday)


@pytest.fixture
def cal():
    d, s = date(2022, 6, 1), []
    while d <= date(2022, 7, 31):
        if d.weekday() in (6, 0, 1, 2, 3) and d != GAP:
            s.append(d)
        d += timedelta(days=1)
    return TradingCalendar(s, source="synthetic")


def test_after_cutoff_on_unverified_day_is_not_uncertain(cal):
    e = cal.get_effective_trade_date(datetime(2022, 6, 30, 18, 11, tzinfo=timezone.utc))      # 20:11 Cairo
    assert e.effective_trade_date == date(2022, 7, 3) and not e.uncertain and e.status == "resolved"


def test_before_cutoff_on_unverified_day_stays_uncertain(cal):
    e = cal.get_effective_trade_date(datetime(2022, 6, 30, 8, 0, tzinfo=timezone.utc))        # 10:00 Cairo
    assert e.uncertain and e.skipped_unverified_days == ["2022-06-30"]


def test_g7_no_flag_after_cutoff_and_lookahead_still_caught(cfg, ctx, cal):
    art = make_article(published_at="2022-06-30T20:11:38+02:00", effective_trade_date="2022-07-03")
    [rep] = run(cfg, ctx, packets_for(article=art), trading_calendar=cal)
    assert "calendar_uncertain" not in res(rep, "G7").flags and rep.decision == Decision.PASS
    art = make_article(published_at="2022-06-30T20:11:38+02:00", effective_trade_date="2022-06-30")
    [rep] = run(cfg, ctx, packets_for(article=art), trading_calendar=cal)
    assert "effective_date_lookahead" in codes(rep, "G7") and rep.decision == Decision.REJECT


# ------------------------------------------------------------------------------------------- G8
def _inputs(tmp_path):
    a, e = tmp_path / "a.jsonl", tmp_path / "e.jsonl"
    a.write_text(json.dumps(make_article(), ensure_ascii=False) + "\n", encoding="utf-8")
    e.write_text(json.dumps({"article_id": "17407", "output": {"events": [make_event()]}}, ensure_ascii=False) + "\n",
                 encoding="utf-8")
    return a, e


def test_output_directory_reuse_refused_and_overwrite_isolated(tmp_path):
    a, e = _inputs(tmp_path)
    r1 = evaluate_files(a, e, tmp_path / "out")
    with pytest.raises(OutputDirectoryInUse):
        evaluate_files(a, e, tmp_path / "out")
    r2 = evaluate_files(a, e, tmp_path / "out", overwrite=True)
    out = tmp_path / "out"
    ids = {json.loads(line)["run_id"] for line in (out / "audit_log.jsonl").read_text(encoding="utf-8").splitlines()}
    assert ids == {r2["run_meta"]["run_id"]} and r1["run_meta"]["run_id"] != r2["run_meta"]["run_id"]
    man = json.loads((out / "run_manifest.json").read_text(encoding="utf-8"))
    met = json.loads((out / "evaluation_metrics.json").read_text(encoding="utf-8"))
    l2 = [json.loads(x) for x in (out / "level2_input.jsonl").read_text(encoding="utf-8").splitlines()]
    assert man["run_id"] == met["run"]["run_id"] == r2["run_meta"]["run_id"]
    assert all(x["run_id"] == man["run_id"] for x in l2) and man["level2_records"] == len(l2)
