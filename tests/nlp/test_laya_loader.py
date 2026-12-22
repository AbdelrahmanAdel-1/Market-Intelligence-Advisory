import json

import pytest

from egx_mi.nlp.laya.loader import load_json_articles


def record(article_id=1, **overrides):
    value = {
        "article_id": article_id,
        "company_ids": ["EGXCO_X"],
        "source": "Test",
        "url": "https://example.test/a",
        "published_at": "2022-02-01T00:51:31+00:00",
        "effective_trade_date": "2022-02-01",
        "language": "ar",
        "clean_title": "  عنوان\u200f  الخبر  ",
        "clean_body": "النص\u202a   المالي ١٠٪.",
        "quality_flags": [],
    }
    value.update(overrides)
    return value


def test_loads_metadata_and_preserves_original_text(tmp_path):
    path = tmp_path / "articles.json"
    path.write_text(json.dumps([record()], ensure_ascii=False), encoding="utf-8")
    articles, report = load_json_articles(path)
    assert report.total_records == report.valid_records == 1
    article = articles[0]
    assert article.article_id == 1
    assert article.metadata["published_at"] == "2022-02-01T00:51:31+00:00"
    assert article.original_title == "  عنوان\u200f  الخبر  "
    assert article.title == "عنوان الخبر"
    assert article.body == "النص المالي ١٠٪."


def test_reports_missing_and_duplicate_records(tmp_path):
    path = tmp_path / "articles.json"
    path.write_text(json.dumps([record(), record(), {"article_id": 3}], ensure_ascii=False), encoding="utf-8")
    articles, report = load_json_articles(path)
    assert [item.article_id for item in articles] == [1]
    assert report.invalid_records == 2
    assert report.duplicate_ids == [1]
    assert report.missing_required_fields[2] == ["published_at", "effective_trade_date", "clean_title", "clean_body"]


def test_json_lines_and_malformed_input(tmp_path):
    path = tmp_path / "articles.jsonl"
    path.write_text(json.dumps(record(), ensure_ascii=False) + "\n" + json.dumps(record(2), ensure_ascii=False), encoding="utf-8")
    articles, report = load_json_articles(path)
    assert report.total_records == 2
    assert len(articles) == 2
    bad = tmp_path / "bad.json"
    bad.write_text('{"article_id":', encoding="utf-8")
    with pytest.raises(ValueError, match="Malformed JSON"):
        load_json_articles(bad)


def test_accepts_utf8_bom(tmp_path):
    path = tmp_path / "bom.json"
    path.write_text(json.dumps([record()], ensure_ascii=False), encoding="utf-8-sig")
    articles, report = load_json_articles(path)
    assert report.valid_records == 1
    assert articles[0].article_id == 1
