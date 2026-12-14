import json
import zipfile
from datetime import datetime, timezone

from egx_mi.ingestion.news.load_news_data import (
    ImportReport,
    extract_associations,
    read_snapshots,
)


def test_company_grouped_snapshot_preserves_snapshot_and_membership_periods(tmp_path):
    archive_path = tmp_path / "snapshot.zip"
    payload = {
        "window_start": "2025-08-03",
        "window_end": "2026-01-31",
        "companies": [
            {
                "issuer_id": "EGXCO_EGS65R01C015",
                "member_from": "2025-08-10",
                "member_to": "2026-01-31",
                "articles": [{"url": "https://example.com/article", "title": "Test"}],
            }
        ],
    }
    with zipfile.ZipFile(archive_path, "w") as archive:
        archive.writestr("Post_Aug_2025.json", json.dumps(payload))

    report = ImportReport()
    snapshots = read_snapshots(archive_path, report)
    record = snapshots[0][1][0]
    association = record["_snapshot_company"]

    assert record["_snapshot_period_start"] == "2025-08-03"
    assert record["_snapshot_period_end"] == "2026-01-31"
    assert association["period_start"] == "2025-08-03"
    assert association["period_end"] == "2026-01-31"
    assert association["member_from"] == "2025-08-10"
    assert association["member_to"] == "2026-01-31"
    assert association["period_start"] != association["member_from"]


def test_snapshot_window_is_used_for_association_period_validation():
    report = ImportReport()
    record = {
        "_snapshot_period_start": "2025-08-03",
        "_snapshot_period_end": "2026-01-31",
        "_snapshot_company": {
            "issuer_id": "EGXCO_EGS65R01C015",
            "company_id": "EGXCO_EGS65R01C015",
            "period_start": "2025-08-03",
            "period_end": "2026-01-31",
            "member_from": "2025-08-10",
            "member_to": "2026-01-31",
        },
    }

    associations = extract_associations(
        record,
        report,
        "https://example.com/article",
        datetime(2025, 8, 12, tzinfo=timezone.utc),
    )

    assert len(associations) == 1
    assert report.missing_snapshot_periods == []
    assert report.snapshot_period_mismatches == []
