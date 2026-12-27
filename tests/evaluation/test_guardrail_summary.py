"""guardrail_run.summarise on an imported run: its own article ids, several units per article, ERROR status."""
import json

import pytest

from egx_mi.evaluation import guardrail_run as gr

LAYA = {"max_probability": 0.9, "top2_margin": 0.8,
        "method_predictions": {"equal_weighted_mean": "positive", "token_count_weighted_mean": "positive",
                               "majority_vote": "positive"}}


def _write(path, rows):
    path.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows), encoding="utf-8")


def _unit(article, unit, guardrail, status, codes=(), blocking=False):
    return {"article_id": article, "evaluation_unit_id": unit, "guardrail_id": guardrail, "status": status,
            "schema_version": "1.4", "metrics": {"laya": LAYA} if guardrail == "G4" else {},
            "findings": [{"code": c, "finding_type": "material_uncertainty", "blocking": blocking} for c in codes]}


def _imported_run(tmp_path, csv_rows=None):
    """Three articles numbered 900-902 by the run and 1-3 in the database, joined on URL.

    Article 1 has two event units: G2 passes one and fails the other, and G2 errors on a third.
    Article 2 has no event and an unconfirmed generation. Article 3 passes."""
    out, inputs = tmp_path / "run_dir", tmp_path / "inputs"
    (out / "run").mkdir(parents=True)
    inputs.mkdir()
    # Unit counts on purpose differ from article counts: summarise must not use them.
    (out / "run" / "run_manifest.json").write_text(json.dumps({
        "run_id": "imp1", "config_version": "v1.9", "schema_version": "c1.2", "laya_required": False,
        "company_alias_reference": {"usable_aliases": 3, "companies": 1, "companies_with_grounding_alias": 1,
                                    "status_defaulted": 0},
        "missing_reference_data": [], "decision_cutoff": None, "session_cutoff_local": "14:30",
        "market_timezone": "Africa/Cairo", "n_reports": 5, "level2_records": 2,
        "decisions": {"PASS": 3, "REVIEW": 2, "REJECT": 0},
        "external_outputs": {"nlp_level2_approved_output": {"records": 2, "articles": 1}}}), encoding="utf-8")
    _write(out / "run" / "guardrail_results.jsonl", [
        _unit("900", "900|e0|X", "G2", "PASSED"),
        _unit("900", "900|e1|X", "G2", "FAILED", ["company_not_mentioned"], blocking=True),
        _unit("900", "900|e1|X", "G2", "FAILED", ["company_not_mentioned"], blocking=True),  # same code again
        _unit("900", "900|e2|-", "G2", "ERROR", ["mandatory_guardrail_not_evaluated"], blocking=True),
        _unit("900", "900|e0|X", "G4", "WARNING", ["laya_llm_opposite_direction"]),
        _unit("900", "900|e1|X", "G4", "WARNING", ["laya_llm_opposite_direction"]),
        _unit("901", "901|-|-", "G1", "FAILED", ["generation_status_unverified"], blocking=True),
        _unit("901", "901|-|-", "G2", "NOT_APPLICABLE"),
        _unit("901", "901|-|-", "G4", "PASSED"),
        _unit("902", "902|e0|X", "G2", "PASSED"),
        _unit("902", "902|e0|X", "G4", "PASSED"),
    ])
    _write(out / "run" / "article_release.jsonl", [
        {"article_id": "900", "article_decision": "REVIEW", "generation_state": "success",
         "hold_reasons": [{"codes": ["company_not_mentioned"]}]},
        {"article_id": "901", "article_decision": "REVIEW", "generation_state": "empty_unverified",
         "hold_reasons": [{"codes": ["generation_status_unverified"]}]},
        {"article_id": "902", "article_decision": "PASS", "generation_state": "success", "hold_reasons": []},
    ])
    _write(out / "run" / "level2_input.jsonl", [
        {"article_id": 902, "versions": {"model_name": "jais3-7b-sft"}},
        {"article_id": 902, "versions": {"model_name": "jais3-7b-sft"}},
    ])
    rows = csv_rows or [("900", "u1"), ("901", "u2"), ("902", "u3")]
    (out / "article_decisions_by_url.csv").write_text(
        "\ufeffrun_article_id,url,decision,review_group,reason_codes\n" + "".join(f"{i},{u},,,\n" for i, u in rows),
        encoding="utf-8")
    _write(inputs / "articles.jsonl", [
        {"article_id": a, "url": f"u{a}", "source": "Al Mal", "published_at": f"2022-07-0{a}T08:00:00+00:00",
         "effective_trade_date": f"2022-07-0{a}", "company_ids": ["EGXCO_X"], "title": f"خبر {a}", "body": "نص"}
        for a in ("1", "2", "3")])
    _write(inputs / "laya.jsonl", [
        {"article_id": a, "predicted_sentiment": "positive", "sentiment_positive_probability": 0.8,
         "sentiment_neutral_probability": 0.1, "sentiment_negative_probability": 0.1} for a in ("1", "2", "3")])
    return out, inputs


def test_run_ids_are_joined_to_database_ids_on_url(tmp_path):
    out, inputs = _imported_run(tmp_path)
    summary, feed = gr.summarise({"EGXCO_X": "GBCO"}, out, inputs)
    assert sorted(r["id"] for r in feed) == ["1", "2", "3"]
    assert {h["id"] for h in summary["held"]} == {"1", "2"}
    assert next(r for r in feed if r["id"] == "3")["decision"] == "PASS"


def test_a_url_missing_from_the_database_stops_the_import(tmp_path):
    out, inputs = _imported_run(tmp_path, csv_rows=[("900", "u1"), ("901", "u2"), ("902", "elsewhere")])
    with pytest.raises(ValueError, match="URL"):
        gr.summarise({"EGXCO_X": "GBCO"}, out, inputs)


def test_counts_are_articles_not_units(tmp_path):
    out, inputs = _imported_run(tmp_path)
    summary, _ = gr.summarise({"EGXCO_X": "GBCO"}, out, inputs)
    assert summary["decisions"] == {"PASS": 1, "REVIEW": 2, "REJECT": 0}  # not the manifest's 3 / 2 units
    assert summary["units"] == {"total": 3, "articles": 3, "eventUnits": 4, "reports": 5}
    assert summary["reviewGroups"] == {"noEvent": 1, "problem": 1}
    assert summary["level2"] == 2 and summary["level2Articles"] == 1
    assert summary["run"]["eventModel"] == "jais3-7b-sft (2 records)"


def test_several_units_count_once_per_article_at_the_worst_status(tmp_path):
    out, inputs = _imported_run(tmp_path)
    summary, feed = gr.summarise({"EGXCO_X": "GBCO"}, out, inputs)
    g2 = next(g for g in summary["guardrails"] if g["id"] == "G2")
    # Article 1: passed, failed twice and errored -> error; article 2: not applicable; article 3: passed.
    assert g2["counts"]["error"] == 1 and g2["counts"]["passed"] == 1 and g2["counts"]["notApplicable"] == 1
    assert sum(g2["counts"].values()) == 3
    # The repeated failure counts one article, and G2's "not evaluated" (reported by G1) is not listed.
    assert [(f["code"], f["count"], f["holds"]) for f in g2["findings"]] == [("company_not_mentioned", 1, True)]
    g4 = next(g for g in summary["guardrails"] if g["id"] == "G4")
    assert g4["findings"][0]["count"] == 1
    article = next(r for r in feed if r["id"] == "1")
    assert article["flags"] == ["company_not_mentioned", "laya_llm_opposite_direction"]  # holds first, once each


def test_error_status_is_counted_and_an_unknown_status_is_refused(tmp_path):
    out, inputs = _imported_run(tmp_path)
    assert "ERROR" in gr.STATUS_KEYS
    results = out / "run" / "guardrail_results.jsonl"
    results.write_text(results.read_text(encoding="utf-8") + "\n" + json.dumps(_unit("902", "902|e0|X", "G3", "BROKEN")),
                       encoding="utf-8")
    with pytest.raises(ValueError, match="BROKEN"):
        gr.summarise({"EGXCO_X": "GBCO"}, out, inputs)


def test_api_returns_review_groups_and_filters_held_articles(tmp_path):
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient

    from egx_mi.api import news_analysis
    from egx_mi.api import risk_ranking as app_module

    summary, feed = gr.summarise({"EGXCO_X": "GBCO"}, *_imported_run(tmp_path))

    def client(rows):
        app = app_module.create_app(dsn="unused")

        class Result(list):
            def fetchone(self):
                return self[0] if self else None

        class Conn:
            def execute(self, *args):
                return Result(rows)

        app.dependency_overrides[app_module.connection] = lambda: Conn()
        return TestClient(app)

    body = client([{"guardrails": summary, "llm": "illustrative"}]).get("/v1/news-analysis/guardrails").json()["data"]
    assert body["decisions"] == {"PASS": 1, "REVIEW": 2, "REJECT": 0}
    assert body["reviewGroups"] == {"noEvent": 1, "problem": 1} and body["level2Articles"] == 1
    assert next(g for g in body["guardrails"] if g["id"] == "G2")["counts"]["error"] == 1

    news_analysis._FEED.clear()
    data = client([{"run_id": 8, "f": feed}]).get("/v1/news-analysis/feed", params={"held": True}).json()["data"]
    assert data["total"] == 2 and {r["decision"] for r in data["items"]} == {"REVIEW"}
    assert data["facets"]["held"] == 2 and {r["reviewGroup"] for r in data["items"]} == {"noEvent", "problem"}
