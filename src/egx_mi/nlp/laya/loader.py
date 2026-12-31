"""Input loading and article-level text preparation for Laya."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterator

from .chunking import normalize_text

REQUIRED_FIELDS = ("article_id", "published_at", "effective_trade_date", "clean_title", "clean_body")

@dataclass(frozen=True)
class ArticleRecord:
    article_id: str | int
    metadata: dict[str, Any]
    original_title: str
    original_body: str
    title: str
    body: str

    @property
    def text(self) -> str:
        return f"{self.title}\n\n{self.body}" if self.title and self.body else self.title or self.body

@dataclass(frozen=True)
class ValidationIssue:
    record_index: int
    article_id: Any
    reasons: tuple[str, ...]

@dataclass
class ValidationReport:
    total_records: int = 0
    valid_records: int = 0
    invalid_records: int = 0
    duplicate_ids: list[Any] = field(default_factory=list)
    missing_required_fields: dict[int, list[str]] = field(default_factory=dict)
    issues: list[ValidationIssue] = field(default_factory=list)

def _read_records(path: Path) -> Iterator[tuple[int, Any]]:
    try:
        raw = path.read_text(encoding="utf-8-sig")
    except OSError as exc:
        raise ValueError(f"Unable to read JSON input {path}: {exc}") from exc
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        records = []
        for line_number, line in enumerate(raw.splitlines(), 1):
            if not line.strip():
                continue
            try:
                records.append(json.loads(line))
            except json.JSONDecodeError as exc:
                raise ValueError(f"Malformed JSON on line {line_number}: {exc}") from exc
        yield from enumerate(records)
        return
    if not isinstance(parsed, list):
        raise ValueError("JSON input must be an array or JSON Lines document")
    yield from enumerate(parsed)

def _validate_record(index: int, raw: Any, seen: set[Any]) -> tuple[ArticleRecord | None, ValidationIssue | None]:
    if not isinstance(raw, dict):
        return None, ValidationIssue(index, None, ("record is not an object",))
    article_id = raw.get("article_id")
    reasons: list[str] = []
    missing = [name for name in REQUIRED_FIELDS if name not in raw]
    if missing:
        reasons.append("missing required fields: " + ", ".join(missing))
    if article_id is None:
        reasons.append("article_id is missing or null")
    elif article_id in seen:
        reasons.append("duplicate article_id")
    for name in ("clean_title", "clean_body"):
        if name in raw and raw[name] is not None and not isinstance(raw[name], str):
            reasons.append(f"{name} must be a string or null")
    if reasons:
        return None, ValidationIssue(index, article_id, tuple(reasons))
    seen.add(article_id)
    original_title, original_body = raw["clean_title"] or "", raw["clean_body"] or ""
    metadata = {key: value for key, value in raw.items() if key not in {"clean_title", "clean_body"}}
    return ArticleRecord(article_id, metadata, original_title, original_body, normalize_text(original_title), normalize_text(original_body)), None

def load_json_articles(path: str | Path) -> tuple[list[ArticleRecord], ValidationReport]:
    """Load an array or JSON Lines file, returning valid records and a report."""
    report, articles, seen = ValidationReport(), [], set()
    for index, raw in _read_records(Path(path)):
        report.total_records += 1
        article, issue = _validate_record(index, raw, seen)
        if issue:
            report.invalid_records += 1
            report.issues.append(issue)
            missing = [name for name in REQUIRED_FIELDS if isinstance(raw, dict) and name not in raw]
            if missing:
                report.missing_required_fields[index] = missing
            if "duplicate article_id" in issue.reasons and issue.article_id not in report.duplicate_ids:
                report.duplicate_ids.append(issue.article_id)
        else:
            report.valid_records += 1
            articles.append(article)
    return articles, report
