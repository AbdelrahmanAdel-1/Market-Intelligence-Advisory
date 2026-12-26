"""G4 v1.6: a JAIS-Laya disagreement never blocks; actual errors still do. Synthetic records only."""
import copy
import csv
import json

import pytest
from el_helpers import CID, base_cfg, cfg, ctx  # noqa: F401
from test_evaluation_layer import agreeing_laya, full_laya
from test_g4_cross_signal import E1, E2, E3, PALM, codes, ev, evaluate, g4
from test_g4_policies import FLAT, one, run

from egx_mi.nlp.evaluation_layer.guardrails import classify_disagreement
from egx_mi.nlp.evaluation_layer.level2_export import (
    BASE_FIELDS,
    CSV_FIELDS,
    FIELDS,
    export_row,
    validate_rows,
    write_export,
)

LABELS = ("positive", "negative", "neutral")
TYPES = {"none": None, "neutral_vs_directional": "laya_llm_neutral_vs_directional",
         "opposite_direction": "laya_llm_opposite_direction"}
NINE = [(p, a, "none" if p == a else "neutral_vs_directional" if "neutral" in (p, a) else "opposite_direction")
        for p in LABELS for a in LABELS]
ART = {"article_text": "نص", "source": "s", "published_at": "2021-09-01T10:00:00+02:00",
       "effective_trade_date": "2021-09-01"}


def rows_of(reps, laya):
    out = []
    for r in reps:
        d = r.to_dict()
        d["event"] = {**d["event"], "impact_scope": "company"}
        out.append(export_row(d, ART, laya, "Company", "TICK"))
    return out


@pytest.mark.parametrize("pol,lab,kind", NINE)
def test_all_nine_pairs_pass_with_the_right_flag(cfg, ctx, pol, lab, kind):
    laya = agreeing_laya(lab)
    r = one(cfg, ctx, FLAT, pol, laya)
    assert r.decision.value == "PASS" and r.enters_level2 and not r.errors
    assert g4(r).details["disagreement_type"] == classify_disagreement(pol, lab) == kind
    assert {f for f in r.conflict_flags if f.startswith("laya_llm")} == ({TYPES[kind]} if TYPES[kind] else set())
    [row] = rows_of([r], laya)
    assert (row["disagreement_flag"], row["disagreement_type"], row["evaluation_decision"]) == (kind != "none", kind, "PASS")
    assert (row["event_sentiment"], row["article_sentiment"]) == (pol, lab)


@pytest.mark.parametrize("bad", [None, "", "mixed"])
def test_an_invalid_label_has_no_disagreement_type(bad):
    with pytest.raises(ValueError):
        classify_disagreement(bad, "positive")


@pytest.mark.parametrize("lab", LABELS)
def test_each_unit_of_a_mixed_article_gets_its_own_flag(cfg, ctx, lab):
    pols = ("positive", "neutral", "negative")
    laya = agreeing_laya(lab)
    reps = evaluate(cfg, ctx, [ev(q, (CID, p)) for q, p in zip((E1, E2, E3), pols, strict=True)], laya)
    assert all(r.enters_level2 for r in reps)
    rows = rows_of(reps, laya)
    assert [r["disagreement_type"] for r in rows] == [classify_disagreement(p, lab) for p in pols]
    assert [r["event_sentiment"] for r in rows] == list(pols) and len({r["event_id"] for r in rows}) == 3
    assert validate_rows(rows) == []


@pytest.mark.parametrize("lab", LABELS)
def test_a_quote_that_contradicts_its_sentiment_blocks_whatever_laya_says(cfg, ctx, lab):
    r = one(cfg, ctx, E1, "negative", agreeing_laya(lab))              # profits rose
    assert codes(r) == {"event_sentiment_contradicted_by_quote"} and r.decision.value == "REVIEW"


@pytest.mark.parametrize("change,code", [
    ({"sentiment_positive_probability": 0.9}, None), ({"article_id": "9"}, "article_id_mismatch"),
    ({"sentiment_neutral_probability": None}, None)])
@pytest.mark.parametrize("pol", ["positive", "negative"])
def test_bad_laya_records_still_block(cfg, ctx, change, code, pol):
    [r] = evaluate(cfg, ctx, [ev(E2, (CID, pol))], {**agreeing_laya("positive"), **change})
    assert not r.enters_level2 and r.errors and (code is None or code in codes(r))


def test_missing_laya_unknown_company_and_unsupported_event_still_block(cfg, ctx):
    lay = agreeing_laya("negative")
    assert codes(evaluate(cfg, ctx, [ev(E2, (CID, "positive"))], None)[0]) == {"missing_laya_record"}
    assert not evaluate(cfg, ctx, [ev(E2, ("EGXCO_NONE", "positive"))], lay)[0].enters_level2
    assert not evaluate(cfg, ctx, [ev(E2, (PALM, "positive"))], lay)[0].enters_level2           # quote names another company
    assert not evaluate(cfg, ctx, [ev("جملة غير موجودة في نص المقال إطلاقا", (CID, "positive"))], lay)[0].enters_level2
    [r] = run(cfg, ctx, ({"article_text": "ابوقير للاسمدة\n\n" + FLAT},
                         [ev(FLAT, (CID, "neutral"), event_type="capital_increase")], lay))
    assert codes(r) == {"event_label_unsupported"}


def unstable_laya(**kw):
    """The official label (token-weighted) is positive; the equal-weight mean and the vote say negative."""
    lay = full_laya()
    lay["aggregation_results"]["equal_weighted_mean"].update(
        sentiment_positive_probability=0.4, sentiment_negative_probability=0.5, predicted_sentiment="negative")
    return {**lay, **kw}


@pytest.mark.parametrize("pol", LABELS)
def test_laya_aggregation_instability_is_a_diagnostic_only(cfg, ctx, pol):
    lay = unstable_laya()
    r = one(cfg, ctx, FLAT, pol, lay)
    assert not codes(r) and r.decision.value == "PASS" and r.enters_level2
    g4 = next(x for x in r.results if x.guardrail == "G4")
    assert g4.details["laya"]["methods_agree_recomputed"] is False                 # still recorded
    assert "laya_aggregation_methods_disagree" in r.conflict_flags
    [row] = rows_of([r], lay)
    assert tuple(row) == FIELDS and row["article_sentiment"] == "positive"         # the official label, no new field
    assert row["disagreement_flag"] is (pol != "positive")
    assert "aggregation" not in json.dumps({k: v for k, v in row.items() if k != "article_text"})


@pytest.mark.parametrize("bad,code", [
    ({"article_id": "9"}, "article_id_mismatch"),
    ({"predicted_sentiment": "negative"}, "label_probability_mismatch"),
    ({"predicted_sentiment": None}, "missing_required_field"),
    ({"sentiment_positive_probability": None}, "missing_probability"),
    ({"sentiment_positive_probability": 1.2}, "invalid_probability"),
    ({"sentiment_positive_probability": 0.7}, "probabilities_do_not_sum_to_one")])
def test_official_laya_output_is_still_validated_when_the_methods_differ(cfg, ctx, bad, code):
    r = one(cfg, ctx, FLAT, "positive", unstable_laya(**bad))
    assert code in codes(r) and "unstable_article_sentiment" not in codes(r) and not r.enters_level2


def test_one_actual_error_holds_the_article_but_a_disagreement_does_not(cfg, ctx):
    lay = agreeing_laya("negative")
    good = [ev(E1, (CID, "positive")), ev(E2, (CID, "neutral"))]
    assert all(r.enters_level2 for r in evaluate(cfg, ctx, copy.deepcopy(good), lay))
    reps = evaluate(cfg, ctx, [*good, ev("جملة غير موجودة في نص المقال إطلاقا", (CID, "positive"))], lay)
    assert [r.decision.value == "PASS" for r in reps] == [True, True, False]
    assert not any(r.enters_level2 for r in reps)
    with pytest.raises(ValueError):
        rows_of(reps[:1], lay)                                        # a held PASS unit is not exported


def test_schema_and_equal_files(cfg, ctx, tmp_path):
    lay = agreeing_laya("positive")
    rows = rows_of(evaluate(cfg, ctx, [ev(E1, (CID, "positive")), ev(E3, (CID, "negative"))], lay), lay)
    assert len(BASE_FIELDS) == 19 and len(FIELDS) == 22 and len(CSV_FIELDS) == 24
    assert FIELDS[19:] == ("disagreement_flag", "disagreement_type", "evaluation_decision")
    write_export(rows, tmp_path)
    back = [json.loads(x) for x in (tmp_path / "level2_approved_articles.jsonl").read_text("utf-8").splitlines()]
    with (tmp_path / "level2_approved_articles.csv").open(encoding="utf-8-sig", newline="") as fh:
        flat = list(csv.DictReader(fh))
    assert back == rows and tuple(flat[0]) == CSV_FIELDS
    assert [f["disagreement_flag"] for f in flat] == ["false", "true"]
    assert [float(f["article_positive_probability"]) for f in flat] == [
        r["article_sentiment_probabilities"]["positive"] for r in rows]
    with pytest.raises(FileExistsError):
        write_export(rows, tmp_path)


@pytest.mark.parametrize("change,text", [
    ({"disagreement_flag": True}, "wrong disagreement"), ({"disagreement_type": "opposite_direction"}, "wrong disagreement"),
    ({"evaluation_decision": "REVIEW"}, "not a PASS"), ({"source": ""}, "empty"), ({"event_sentiment": "x"}, "invalid sentiment"),
    ({"article_sentiment_probabilities": {"positive": 0.9, "negative": 0.9, "neutral": 0}}, "probabilities"),
    ({"extra": 1}, "schema")])
def test_validation_finds_bad_rows(cfg, ctx, tmp_path, change, text):
    lay = agreeing_laya("positive")
    [row] = rows_of(evaluate(cfg, ctx, [ev(E1, (CID, "positive"))], lay), lay)
    assert validate_rows([row]) == [] and "duplicate" in validate_rows([row, row])[0]
    assert any(text in x for x in validate_rows([{**row, **change}]))
    with pytest.raises(ValueError):
        write_export([{**row, **change}], tmp_path)
