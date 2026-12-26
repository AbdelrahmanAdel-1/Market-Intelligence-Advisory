"""Approved-article export for NLP Level 2: one row per released event-company unit (JSONL and flattened CSV).

The official contract is external_schemas.NLP_LEVEL2_APPROVED.
Three fields describe the evaluation: disagreement_flag, disagreement_type and evaluation_decision. Predictions are copied,
never changed, and several events of one article stay several rows. event_confidence is the originating model's
ARTICLE-level audit score (the name is kept for the downstream contract)."""
from __future__ import annotations

import csv
import json
import math
from collections import Counter
from pathlib import Path

from .adapters import article_text
from .external_schemas import problems
from .guardrails import classify_disagreement

SENTIMENTS = ("positive", "negative", "neutral")
BASE_FIELDS = ("article_id", "article_text", "source", "published_at", "effective_trade_date", "company_id",
               "company_name", "ticker", "event_id", "event_type", "event_status", "time_horizon", "impact_scope",
               "event_sentiment", "event_intensity", "event_confidence", "evidence", "article_sentiment",
               "article_sentiment_probabilities")
FIELDS = (*BASE_FIELDS, "disagreement_flag", "disagreement_type", "evaluation_decision")
JSONL_FILE, CSV_FILE = "level2_approved_articles.jsonl", "level2_approved_articles.csv"
CSV_FIELDS = tuple(c for f in FIELDS for c in
                   ([f"article_{s}_probability" for s in SENTIMENTS] if f == "article_sentiment_probabilities" else [f]))


def export_row(report: dict, article: dict, laya: dict, company_name: str, ticker: str) -> dict:
    """The row of one released PASS unit (report in dict form). Anything else is refused."""
    if report["decision"] != "PASS" or not report["enters_level2"] or report["record_kind"] != "event_company":
        raise ValueError(f"{report['packet_id']} is not a released PASS unit")
    if len(report["evidence"]) != 1:
        raise ValueError(f"{report['packet_id']} needs exactly one quote")
    v, e = report["vector_9d"], report["event"]
    kind = classify_disagreement(v["D1_sentiment_polarity"], laya["predicted_sentiment"])
    return {"article_id": str(report["article_id"]),
            **{k: article[k] for k in ("article_text", "source", "published_at", "effective_trade_date")},
            "company_id": report["company_id"], "company_name": company_name, "ticker": ticker,
            "event_id": "|".join(report["packet_id"].split("|")[:2]),
            **{k: e[k] for k in ("event_type", "event_status", "time_horizon", "impact_scope")},
            "event_sentiment": v["D1_sentiment_polarity"], "event_intensity": v["D2_sentiment_intensity"],
            "event_confidence": v["D6_confidence"], "evidence": report["evidence"][0],
            "article_sentiment": laya["predicted_sentiment"],
            "article_sentiment_probabilities": {"positive": v["D7_positive_probability"],
                                                "negative": v["D8_negative_probability"],
                                                "neutral": v["D9_neutral_probability"]},
            "disagreement_flag": kind != "none", "disagreement_type": kind,
            "evaluation_decision": report["decision"]}


def approved_rows(released: list[dict], articles: dict[str, dict], laya: dict[str, dict], names: dict[str, dict]) -> list[dict]:
    """The rows of a run, from its released Level 2 records (run.level2_record). Records without an event have no
    company and no row; order: article_id. ``names``: config.poc_company_reference."""
    out = []
    for r in released:
        if r["record_kind"] != "event_company" or r["decision"] != "PASS":
            continue
        aid, c = str(r["article_id"]), names[r["company_id"]]
        a = articles[aid]
        out.append(export_row({**r, "enters_level2": True}, {**a, "article_text": article_text(a)}, laya[aid],
                              c["company_name"], c["ticker"]))
    return sorted(out, key=lambda r: (0, int(r["article_id"]), "") if r["article_id"].isdecimal() else (1, 0, r["article_id"]))


def validate_rows(rows: list[dict], tolerance: float = 0.001) -> list[str]:
    """Problems of an export; empty when it is valid."""
    out = []
    for r in rows:
        key = f"{r.get('event_id')}|{r.get('company_id')}"
        if tuple(r) != FIELDS:
            out.append(f"{key}: fields differ from the schema")
            continue
        bad = problems(r, "nlp_level2_approved_output")
        if bad:
            out.append(f"{key}: {'; '.join(bad[:3])}")
        if not isinstance(r["article_sentiment_probabilities"], dict):
            continue
        p = r["article_sentiment_probabilities"]
        if any(r[k] is None or r[k] == "" for k in FIELDS):
            out.append(f"{key}: a field is empty")
        nums = [p.get(s) for s in SENTIMENTS]
        if set(p) != set(SENTIMENTS) or not all(type(x) in (int, float) and math.isfinite(x) and 0 <= x <= 1
                                                for x in nums) or abs(sum(nums) - 1) > tolerance:
            out.append(f"{key}: invalid probabilities")
        elif max(p, key=p.get) != r["article_sentiment"]:
            out.append(f"{key}: article_sentiment is not the most probable label")
        try:
            kind = classify_disagreement(r["event_sentiment"], r["article_sentiment"])
        except ValueError:
            out.append(f"{key}: invalid sentiment")
        else:
            if r["disagreement_type"] != kind or r["disagreement_flag"] is not (kind != "none"):
                out.append(f"{key}: wrong disagreement flag or type")
        if r["evaluation_decision"] != "PASS":
            out.append(f"{key}: not a PASS unit")
    out += [f"{k[0]}|{k[1]}: duplicate unit" for k, n in
            Counter((r.get("event_id"), r.get("company_id")) for r in rows).items() if n > 1]
    return out


def flatten(row: dict) -> dict:
    flat = {**{k: v for k, v in row.items() if k != "article_sentiment_probabilities"},
            **{f"article_{s}_probability": row["article_sentiment_probabilities"][s] for s in SENTIMENTS}}
    flat["disagreement_flag"] = "true" if row["disagreement_flag"] else "false"
    return {k: flat[k] for k in CSV_FIELDS}


def csv_problems(rows: list[dict], path: str | Path) -> list[str]:
    """Differences between the CSV file and the JSONL rows it must mirror; empty when they are equal."""
    csv.field_size_limit(10 ** 9)
    with Path(path).open(encoding="utf-8-sig", newline="") as fh:
        rd = csv.DictReader(fh)
        if tuple(rd.fieldnames or ()) != CSV_FIELDS:
            return ["CSV columns differ from the contract"]
        got = list(rd)
    if len(got) != len(rows):
        return [f"CSV has {len(got)} rows, JSONL {len(rows)}"]
    return [f"row {i + 1}: {k}" for i, (r, g) in enumerate(zip(rows, got, strict=True))
            for k, v in flatten(r).items() if g[k] != str(v)]


def write_export(rows: list[dict], out_dir: Path) -> None:
    """level2_approved_articles.jsonl and .csv. Invalid rows are never written and existing files never replaced."""
    problems = validate_rows(rows)
    if problems:
        raise ValueError("; ".join(problems[:5]))
    out_dir.mkdir(parents=True, exist_ok=True)
    with (out_dir / JSONL_FILE).open("x", encoding="utf-8", newline="\n") as fh:
        fh.writelines(json.dumps(r, ensure_ascii=False, allow_nan=False) + "\n" for r in rows)
    with (out_dir / CSV_FILE).open("x", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, CSV_FIELDS)
        w.writeheader()
        w.writerows(flatten(r) for r in rows)
