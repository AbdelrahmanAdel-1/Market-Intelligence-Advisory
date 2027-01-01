import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient

from egx_mi.api import risk_ranking as api


class FakeResult(list):
    def fetchone(self):
        return self[0] if self else None


def _client(rows):
    app = api.create_app(dsn="unused")

    class Conn:
        def execute(self, *args):
            return FakeResult(rows)

    app.dependency_overrides[api.connection] = lambda: Conn()
    return TestClient(app)


INTERVAL = {"difference": 0.3, "low": 0.01, "high": 0.58, "p": 0.04, "nA": 10, "nB": 20}
AGREEMENT = {"labels": ["positive", "neutral", "negative"], "matrix": [[1, 0, 0], [0, 1, 0], [0, 0, 1]],
             "pairs": 3, "rate": 1.0}
COMPANY = {"ticker": "GBCO", "companyId": "EGXCO_X", "nameEn": None, "nameAr": "جي بي", "latestRank": 1,
           "articles": 2, "newsDays": 1, "negativeShare": 0.5, "pendingEvents": 1, "riskSignals": 0}
RESEARCH = {"period": {"first": "2021-10-27", "last": "2022-07-31", "scoredDates": 183},
            "horizons": [{"sessions": 1, "label": "Next session", "newsVsNoNews": INTERVAL,
                          "negativeVsOtherNews": INTERVAL, "layaBeyondRank": {"r2": -0.01, "low": -0.02, "high": 0.0},
                          "rankBaselineR2": 0.25}],
            "tests": [{"test": "h1_news_minus_no_news", "p": 0.04, "holmP": 0.35}], "smallestHolmP": 0.35,
            "calmHalfNextDay": INTERVAL | {"riskiest3WithNews": 0.1, "riskiest3WithoutNews": 0.07},
            "nextDayStability": {"firstHalf": 0.4, "secondHalf": 0.2, "development": 0.3, "finalTest": 0.3,
                                 "leaveOneCompanyOut": [0.2, 0.38]}}
OVERVIEW = {
    "dates": ["2022-07-31"], "llm": "illustrative",
    "pulse": {"articles": 2, "links": 2, "labelCounts": {"positive": 1, "neutral": 0, "negative": 1},
              "weeks": [{"week": "2022-07-24", "positive": 1, "neutral": 0, "negative": 1}],
              "companies": [{"ticker": "GBCO", "articles": 2, "negativeShare": 0.5, "positiveShare": 0.5, "netSentiment": 0.0}],
              "coverage": {"months": ["2022-07"], "rows": [{"ticker": "GBCO", "counts": [2]}]}},
    "events": {"eventRows": 1, "types": [{"type": "dividends", "label": "Dividends", "count": 1}],
               "statuses": [{"status": "proposed", "count": 1}], "agreement": AGREEMENT, "pending": [],
               "monthly": {"series": [{"key": "dividends", "label": "Dividends"}], "months": [{"month": "2022-07", "dividends": 1}]},
               "disagreements": []},
    "companies": [COMPANY],
}
DETAIL = {"days": [{"date": "2022-07-31", "rank": 1, "actualRank": None, "nextDayRank": None, "articles": 0,
                    "netSentiment": None, "events": 0, "eventSentiment": None, "pending": 0, "riskSignals": 0}],
          "articles": [], "profile": {"articles": 2, "newsDays": 1, "negativeShare": 0.5, "events": 1, "pendingEvents": 1,
                                      "riskSignals": 0, "eventTypes": [], "agreement": AGREEMENT, "calmNewsDays": 0,
                                      "calmNewsNextDayRiskiest3": None, "calmQuietNextDayRiskiest3": None}}


def test_overview_labels_each_block():
    body = _client([OVERVIEW]).get("/v1/news-analysis").json()
    assert body["provenance"]["kind"] == "mixed"
    blocks = body["data"]["blocks"]
    assert (blocks["research"]["kind"], blocks["pulse"]["kind"], blocks["events"]["kind"]) == ("real", "real", "illustrative")
    assert body["data"]["coverage"]["rows"][0]["ticker"] == "GBCO"


def test_real_llm_output_is_labelled_real():
    body = _client([OVERVIEW | {"llm": "real"}]).get("/v1/news-analysis").json()
    assert body["data"]["blocks"]["events"]["kind"] == "real"


def test_value_and_context():
    value = {"research": RESEARCH, "llmResidual": [], "ablation": {"rule": "r", "runs": []},
             "screening": {"from": "2022-06-26", "to": "2022-07-31", "sessions": 20, "thresholds": {"pending": 3},
                           "rows": []}}
    body = _client([{"value": value, "llm": "illustrative"}]).get("/v1/news-analysis/value").json()
    assert body["data"]["screening"]["from"] == "2022-06-26"
    ctx = {"GBCO": {"articles5": 0, "net5": None, "latestEvent": None}}
    body = _client([{"c": ctx, "llm": "illustrative"}]).get("/v1/news-analysis/context/2022-07-31").json()
    assert body["data"]["companies"]["GBCO"]["net5"] is None
    assert _client([{"c": None, "llm": "x"}]).get("/v1/news-analysis/context/2022-07-31").status_code == 404


def test_company_detail_and_missing_data():
    row = {"d": DETAIL, "companies": [COMPANY], "llm": "illustrative"}
    body = _client([row]).get("/v1/news-analysis/companies/gbco").json()
    assert body["data"]["company"]["ticker"] == "GBCO"
    assert body["data"]["days"][0]["netSentiment"] is None   # no news stays missing, never 0
    assert _client([row | {"d": None}]).get("/v1/news-analysis/companies/XXXX").status_code == 404
    assert _client([]).get("/v1/news-analysis").status_code == 404


def test_ablation_arm_labels():
    from egx_mi.models.news_analysis import arm_added

    assert arm_added("M0", []) is None
    assert arm_added("M1_fixed", []) == "Net tone"  # older summaries list no features
    assert arm_added("M3_fixed", ["net_sentiment", "negative_sentiment", "news_intensity"]) == "Number of articles"
    assert arm_added("X1_fixed", ["news_intensity", "news_x_quiet"]) == "Only: Number of articles, News on calm companies"


def test_model_comparison():
    period = {"key": "final_test", "label": "Unseen test", "first": "2022-04-17", "last": "2022-06-22", "dates": 42,
              "randomScore": 0.35, "priceScore": 0.74, "newsScore": 0.71, "difference": -0.03, "low": -0.06,
              "high": -0.01, "daysBetter": 0.02, "daysSame": 0.71, "daysWorse": 0.26, "top3Changed": 0.19,
              "meanRankChange": 0.41}
    summary = {"arm": "M6", "features": ["Net sentiment"], "dates": ["2022-06-22"], "periods": [period]}
    body = _client([{"c": summary}]).get("/v1/news-analysis/compare").json()
    assert body["provenance"]["kind"] == "real" and body["data"]["periods"][0]["newsScore"] == 0.71
    rows = [{"ticker": "GBCO", "rank": 1, "priceRank": 2, "actualRank": None, "hadNews": True, "period": "final_test"}]
    body = _client([{"d": rows}]).get("/v1/news-analysis/compare/2022-06-22").json()
    assert body["data"]["rows"][0]["priceRank"] == 2 and body["data"]["rows"][0]["actualRank"] is None
    assert _client([{"d": None}]).get("/v1/news-analysis/compare/2022-07-31").status_code == 404
    assert _client([{"c": None}]).get("/v1/news-analysis/compare").status_code == 404


def test_compare_section_reads_saved_experiment(tmp_path):
    import json

    from egx_mi.models.news_analysis import model_compare_section

    assert model_compare_section(tmp_path) is None   # nothing saved: no section, no crash
    cols = "trade_date,period,instrument,had_news,actual_rank,rank_M0,rank_M6_fixed\n"
    (tmp_path / "rank_by_rank.csv").write_text(cols + "2022-06-22,final_test,AAA,True,,1,2\n"
                                               "2022-06-22,final_test,BBB,False,1.0,2,1\n", encoding="utf-8")
    vs = {"ndcg_at_3": {"mean_difference": 0.1, "ci95": [0.0, 0.2], "days_better": 1.0, "days_equal": 0.0,
                        "days_worse": 0.0}, "share_days_top3_changed": 1.0, "mean_abs_rank_change": 1.0}
    block = {"first": "2022-06-22", "last": "2022-06-22", "test_dates": 1, "random_ndcg_at_3": 0.35,
             "arms": {"M0": {"ndcg_at_3": 0.6}, "M6_fixed": {"ndcg_at_3": 0.7}}, "vs_M0": {"M6_fixed": vs}}
    (tmp_path / "summary.json").write_text(json.dumps({"periods": {"final_test": block}}), encoding="utf-8")
    out = model_compare_section(tmp_path)
    day = out["days"]["2022-06-22"]
    assert [r["ticker"] for r in day] == ["BBB", "AAA"]          # sorted by the news model's rank
    assert day[1]["actualRank"] is None and day[0]["priceRank"] == 2
    assert out["periods"][0]["label"] == "Unseen test" and len(out["features"]) == 6


def _guardrail_run(tmp_path):
    """A two-article Evaluation Layer run in the files guardrail_run.summarise reads."""
    import json

    run, inputs = tmp_path / "run", tmp_path / "inputs"
    run.mkdir()
    inputs.mkdir()
    (run / "run_manifest.json").write_text(json.dumps({
        "run_id": "r1", "config_version": "cfg", "schema_version": "c1.2", "laya_required": False,
        "company_alias_reference": {"usable_aliases": 3, "companies": 1, "companies_with_grounding_alias": 1,
                                    "status_defaulted": 3},
        "missing_reference_data": ["company_master"], "decision_cutoff": None, "session_cutoff_local": "14:30",
        "market_timezone": "Africa/Cairo", "n_reports": 2, "level2_records": 2,
        "decisions": {"PASS": 2, "REVIEW": 0, "REJECT": 0}}), encoding="utf-8")
    laya = {"max_probability": 0.55, "top2_margin": 0.05,
            "method_predictions": {"equal_weighted_mean": "positive", "token_count_weighted_mean": "negative",
                                   "majority_vote": "neutral"}}
    results = [{"article_id": "1", "guardrail_id": "G4", "status": "WARNING", "schema_version": "1.3",
                "findings": [{"code": "laya_aggregation_methods_disagree", "finding_type": "observation"}],
                "metrics": {"laya": laya}},
               {"article_id": "2", "guardrail_id": "G4", "status": "PASSED", "schema_version": "1.3", "findings": [],
                "metrics": {"laya": laya | {"max_probability": 0.95, "top2_margin": 0.9}}},
               {"article_id": "1", "guardrail_id": "G2", "status": "NOT_APPLICABLE", "schema_version": "1.3",
                "findings": [], "metrics": {}}]
    write = lambda path, rows: path.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows),
                                               encoding="utf-8")
    write(run / "guardrail_results.jsonl", results)
    write(run / "article_release.jsonl", [{"article_id": a, "article_decision": "PASS"} for a in ("1", "2")])
    write(inputs / "articles.jsonl", [
        {"article_id": a, "url": f"u{a}", "source": "Al Mal", "published_at": f"2022-07-0{a}T08:00:00+00:00",
         "effective_trade_date": f"2022-07-0{a}", "company_ids": ["EGXCO_X"], "title": f"خبر {a}",
         "body": "نص " * 200} for a in ("1", "2")])
    write(inputs / "laya.jsonl", [
        {"article_id": a, "predicted_sentiment": s, "sentiment_positive_probability": p,
         "sentiment_neutral_probability": 0.1, "sentiment_negative_probability": 0.9 - p}
        for a, s, p in (("1", "negative", 0.3), ("2", "positive", 0.8))])
    return tmp_path


def test_guardrail_summary_and_feed(tmp_path):
    from egx_mi.api import news_analysis
    from egx_mi.evaluation import guardrail_run as gr

    summary, feed = gr.summarise({"EGXCO_X": "GBCO"}, _guardrail_run(tmp_path))
    assert [r["id"] for r in feed] == ["2", "1"]  # newest first
    assert feed[1]["flags"] == ["laya_aggregation_methods_disagree"] and feed[0]["flags"] == []
    assert feed[0]["excerpt"].endswith("…") and len(feed[0]["excerpt"]) <= 221
    g4 = next(g for g in summary["guardrails"] if g["id"] == "G4")
    assert g4["counts"]["warning"] == 1 and g4["findings"][0]["count"] == 1
    assert summary["laya"]["methodsAgree"] == 1 and summary["laya"]["closeCalls"] == 1
    assert summary["companies"][0] | {"articles": 2, "negative": 1, "methodsDisagree": 1} == summary["companies"][0]

    body = _client([{"guardrails": summary, "llm": "illustrative"}]).get("/v1/news-analysis/guardrails").json()
    assert body["provenance"]["kind"] == "real" and body["data"]["decisions"]["PASS"] == 2
    assert body["data"]["laya"]["confidence"][0]["from"] == 0.3  # alias kept on the way out

    news_analysis._FEED.clear()
    client = _client([{"run_id": 7, "f": feed}])
    data = client.get("/v1/news-analysis/feed", params={"sentiment": "negative"}).json()["data"]
    assert data["total"] == 1 and data["items"][0]["id"] == "1"
    # Each facet ignores its own filter, so the other choices still show their counts.
    assert data["facets"]["sentiment"] == {"positive": 1, "neutral": 0, "negative": 1}
    assert client.get("/v1/news-analysis/feed", params={"flagged": True}).json()["data"]["total"] == 1
    assert client.get("/v1/news-analysis/feed", params={"company": "COMI"}).json()["data"]["total"] == 0
    assert client.get("/v1/news-analysis/feed", params={"from": "2022-07-02"}).json()["data"]["total"] == 1
    assert client.get("/v1/news-analysis/feed", params={"sentiment": "bullish"}).status_code == 422



def test_guardrail_summary_lists_held_articles(tmp_path):
    """v1.9: an article published after its session's own close is held (REVIEW), with why and who fixes it."""
    import json

    from egx_mi.api import news_analysis
    from egx_mi.evaluation import guardrail_run as gr

    root = _guardrail_run(tmp_path)
    run = root / "run"
    manifest = json.loads((run / "run_manifest.json").read_text(encoding="utf-8"))
    manifest |= {"decisions": {"PASS": 1, "REVIEW": 1, "REJECT": 0}, "level2_records": 1}
    (run / "run_manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    close = "2022-07-02T13:30:00+02:00"
    g7 = {"article_id": "2", "guardrail_id": "G7", "status": "FAILED", "schema_version": "1.3",
          "findings": [{"code": "effective_date_after_close", "blocking": True},
                       {"code": "published_after_session_close", "blocking": False}],
          "metrics": {"calendar": {"session_close": close}}}
    with (run / "guardrail_results.jsonl").open("a", encoding="utf-8") as fh:
        fh.write("\n" + json.dumps(g7))
    (run / "article_release.jsonl").write_text("\n".join(json.dumps(r) for r in [
        {"article_id": "1", "article_decision": "PASS"},
        {"article_id": "2", "article_decision": "REVIEW",
         "hold_reasons": [{"unit_key": "2|-|-", "codes": ["effective_date_after_close"]}]}]), encoding="utf-8")

    summary, feed = gr.summarise({"EGXCO_X": "GBCO"}, root)
    # The held code replaces the plain note it came with, in the feed and the timing examples.
    assert next(r for r in feed if r["id"] == "2")["flags"] == ["effective_date_after_close"]
    assert [e["code"] for e in summary["examples"]["timing"]] == ["effective_date_after_close"]
    g7_findings = {f["code"]: f["holds"] for f in next(g for g in summary["guardrails"] if g["id"] == "G7")["findings"]}
    assert g7_findings == {"effective_date_after_close": True}  # the plain note is counted under the held code
    [held] = summary["held"]
    assert held["id"] == "2" and held["decision"] == "REVIEW" and held["codes"] == ["effective_date_after_close"]
    assert held["sessionClose"] == close and held["fixedBy"] == "the news data step"
    assert summary["maxCorrectionAttempts"] == 2

    body = _client([{"guardrails": summary, "llm": "illustrative"}]).get("/v1/news-analysis/guardrails").json()
    assert body["data"]["held"][0]["labels"] == ["Mapped to a closed session"]
    assert body["data"]["guardrails"][6]["findings"][0]["holds"] is True
    news_analysis._FEED.clear()


def test_moved_past_an_early_close_is_one_note(tmp_path):
    """After V26 an article published after a Ramadan close counts for the next session: one note, not two."""
    import json

    from egx_mi.evaluation import guardrail_run as gr

    root = _guardrail_run(tmp_path)
    g7 = {"article_id": "2", "guardrail_id": "G7", "status": "WARNING", "schema_version": "1.3",
          "findings": [{"code": "published_after_session_close", "blocking": False},
                       {"code": "effective_date_later_than_calendar", "blocking": False}], "metrics": {}}
    with (root / "run" / "guardrail_results.jsonl").open("a", encoding="utf-8") as fh:
        fh.write("\n" + json.dumps(g7))

    summary, feed = gr.summarise({"EGXCO_X": "GBCO"}, root)
    assert next(r for r in feed if r["id"] == "2")["flags"] == ["effective_date_later_than_calendar"]
    g7_findings = next(g for g in summary["guardrails"] if g["id"] == "G7")["findings"]
    assert [(f["label"], f["holds"]) for f in g7_findings] == [("Moved to the next session", False)]
    assert summary["held"] == []
