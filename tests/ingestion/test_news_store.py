import pytest

from egx_mi.ingestion.news.store import content_hash, validate


def test_timezone_is_required():
    with pytest.raises(ValueError):
        validate({"url": "u", "title": "t", "published_at": "2026-12-07T13:05:00"})
    ok = validate({"url": "u", "title": "t", "published_at": "2026-12-07T13:05:00+02:00"})
    assert ok["published_at"].utcoffset().total_seconds() == 7200


def test_missing_fields_rejected():
    with pytest.raises(ValueError):
        validate({"url": "u", "published_at": "2026-12-07T13:05:00+02:00"})


def test_same_story_same_hash():
    assert content_hash("عنوان", "نص  الخبر") == content_hash("عنوان ", "نص الخبر")
