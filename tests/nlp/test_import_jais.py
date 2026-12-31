import csv

import pytest

from egx_mi.nlp.events.import_jais import normalise, run_to_db_ids


def _event(polarity, intensity, companies=True):
    return {"event_type": "earnings", "event_status": "announced", "time_horizon": "short", "impact_scope": "firm_level",
            "evidence_text": "x", "affected_companies": [{"company_id": "EGXCO_A", "sentiment_polarity": polarity,
                                                           "sentiment_intensity": intensity}] if companies else []}


def test_ids_join_on_url(tmp_path):
    path = tmp_path / "map.csv"
    with path.open("w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["run_article_id", "url"])
        w.writerows([["900", "u1"], ["901", "u2"]])
    assert run_to_db_ids(path, {"u1": "1", "u2": "2"}) == {"900": "1", "901": "2"}
    with pytest.raises(ValueError, match="URL"):
        run_to_db_ids(path, {"u1": "1", "u3": "3"})


def test_sign_fixed_and_companyless_events_dropped():
    raw = [{"article_id": 900, "news_type": "direct", "confidence": 0.8,
            "events": [_event("negative", 0.3), _event("positive", 0.6), _event("neutral", 0, companies=False)]},
           {"article_id": "901", "news_type": "direct", "confidence": 0.5, "events": []}]
    out, report = normalise(raw, {"900": "1", "901": "2"}, "f.json")
    assert [r["article_id"] for r in out] == ["1", "2"]
    intensities = [c["sentiment_intensity"] for e in out[0]["events"] for c in e["affected_companies"]]
    assert intensities == [-0.3, 0.6]
    assert report["negative_intensity_signed"] == 1 and report["events_without_company_dropped"] == 1
    assert out[0]["provenance"] == {"kind": "real", "source": "f.json", "source_article_id": "900"}


def test_unmatched_article_refused():
    raw = [{"article_id": 999, "news_type": "direct", "confidence": 0.5, "events": []}]
    with pytest.raises(ValueError):
        normalise(raw, {"900": "1"}, "f.json")
