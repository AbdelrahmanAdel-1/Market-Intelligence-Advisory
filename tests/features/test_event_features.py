import numpy as np
import pandas as pd
import pytest

from egx_mi.features import event_features as ef
from egx_mi.nlp.events.illustrative_output import illustrative_records
from egx_mi.nlp.events.llm_schema import validate_record

A, B = "EGXCO_EGS38191C010", "EGXCO_EGS69101C011"


def record(article="1", events=None, confidence=0.8):
    return {"article_id": article, "news_type": "direct", "confidence": confidence, "events": events or []}


def event(company=A, polarity="negative", intensity=-0.7, status="announced", kind="financing"):
    return {"event_type": kind, "event_status": status, "evidence_text": "نص", "impact_scope": "firm_level",
            "time_horizon": "short",
            "affected_companies": [{"company_id": company, "sentiment_polarity": polarity, "sentiment_intensity": intensity}]}


ARTICLES = pd.DataFrame({"article_id": ["1", "2", "3"], "trade_date": ["2022-01-03", "2022-01-03", "2022-01-04"]})


def test_the_users_sample_record_is_valid():
    sample = {"article_id": "17407", "news_type": "direct", "confidence": 0.7, "events": [{
        "event_type": "dividends", "event_status": "proposed", "evidence_text": "اقترح مجلس إدارة شركة ابوقير",
        "impact_scope": "firm_level", "time_horizon": "short",
        "affected_companies": [{"company_id": "EGXCO_EGS38191C010", "sentiment_polarity": "neutral",
                                "sentiment_intensity": 0}]}]}
    assert validate_record(sample) == []


@pytest.mark.parametrize("change, message", [
    (lambda r: r["events"][0].update(event_type="dividend"), "event_type"),
    (lambda r: r["events"][0]["affected_companies"][0].update(sentiment_intensity=0.4), "does not match"),
    (lambda r: r["events"][0]["affected_companies"][0].update(sentiment_intensity=1.5), "[-1, 1]"),
    (lambda r: r.update(confidence=None), "confidence"),
    (lambda r: r.update(news_type="indirect"), "direct news only"),
])
def test_contract_violations_are_reported(change, message):
    r = record(events=[event()])
    change(r)
    assert any(message in p for p in validate_record(r))


def test_event_rows_flags():
    rows = ef.event_company_rows([
        record("1", [event(intensity=-0.7), event(polarity="negative", intensity=-0.2, status="completed")]),
        record("2", [event(polarity="negative", intensity=-0.2, status="cancelled", kind="acquisition")]),
        record("3", [event(company=B, polarity="positive", intensity=0.9, status="proposed")]),
    ], ARTICLES)
    assert rows["pending"].tolist() == [True, False, False, True]
    assert rows["risk_signal"].tolist() == [True, False, True, False]
    assert rows["trade_date"].dt.strftime("%Y-%m-%d").tolist() == ["2022-01-03"] * 3 + ["2022-01-04"]


def test_invalid_records_are_refused():
    with pytest.raises(ValueError, match="Article 1"):
        ef.event_company_rows([record("1", [event(intensity=0.5)])], ARTICLES)


def test_daily_features_keep_no_events_missing_and_weight_by_confidence():
    rows = ef.event_company_rows([
        record("1", [event(intensity=-0.6)], confidence=0.9),
        record("2", [event(polarity="positive", intensity=0.3)], confidence=0.3),
    ], ARTICLES)
    dates = pd.to_datetime(["2022-01-03", "2022-01-04"])
    daily = ef.daily_event_features(rows, [A, B], dates).set_index(["company_id", "trade_date"])
    day = daily.loc[(A, pd.Timestamp("2022-01-03"))]
    assert day["event_count"] == 2 and day["positive_events"] == 1 and day["negative_events"] == 1
    assert day["net_event_sentiment"] == pytest.approx((-0.6 * 0.9 + 0.3 * 0.3) / 1.2)
    quiet = daily.loc[(B, pd.Timestamp("2022-01-04"))]
    assert quiet["event_count"] == 0 and np.isnan(quiet["net_event_sentiment"])


def test_daily_features_refuse_dates_outside_calendar():
    rows = ef.event_company_rows([record("3", [event()])], ARTICLES)
    with pytest.raises(ValueError, match="outside"):
        ef.daily_event_features(rows, [A], pd.to_datetime(["2022-01-03"]))


def test_article_view_and_agreement():
    rows = ef.event_company_rows([
        record("1", [event(intensity=-0.6), event(polarity="positive", intensity=0.2)]),
        record("2", [event(polarity="neutral", intensity=0)]),
    ], ARTICLES)
    view = ef.article_company_view(rows)
    assert view.set_index("article_id")["llm_polarity"].to_dict() == {"1": "negative", "2": "neutral"}
    laya = pd.DataFrame({"article_id": ["1", "2"], "company_id": [A, A], "laya_label": ["negative", "positive"]})
    table = ef.agreement_table(laya, view)
    assert table.loc["negative", "negative"] == 1 and table.loc["positive", "neutral"] == 1
    assert table.to_numpy().sum() == 2


def test_illustrative_generator_is_valid_and_deterministic():
    articles = pd.DataFrame({"article_id": [5, 6, 7], "company_ids": [[A], [A, B], [B]],
                             "title": ["عنوان", "عنوان ثان", "عنوان ثالث"],
                             "predicted_sentiment": ["negative", "positive", "neutral"]})
    first, second = illustrative_records(articles), illustrative_records(articles)
    assert first == second
    assert all(validate_record(r) == [] for r in first)
    assert all(r["model_name"].startswith("simulated") for r in first)
