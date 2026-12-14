"""Prepare the REAL news data for the web app.

Reads   data/raw/EGX_News_100MB_Sample.json   (never shipped to the browser)
Writes  data/processed/
          articles-index.json      slim index of every unique article (< 5 MB)
          articles/YYYY-MM.json    per-month shards: {id: {excerpt, url}}
          companies.json           company index (ticker, names, canonical id, coverage)
          coverage-monthly.json    article counts per month by source and company
          prep-report.json         counts, de-duplication stats and data-quality flags

Rules applied (see CLAUDE.md):
  * Both source schemas are normalised into one slim format.
  * Stringified fields are parsed; Al Mal re-scrapes are merged by URL (companies are
    unioned, keeping each ticker's best match level), then exact duplicates are removed
    by body SHA-256.
  * Every article is mapped to the first EGX session it can affect: sessions run Sun-Thu;
    anything published after 14:30 Africa/Cairo, or on Fri/Sat, goes to the next session.
    No holiday calendar is available, so only weekends are skipped.
  * Amwal Al Ghad has no company tags. Titles + excerpts are matched against an alias
    dictionary built from Al Mal's real association queries, and every such link is
    marked match_level="alias_derived_unverified" so it is never mistaken for a verified tag.

Usage:  python -X utf8 scripts/prepare_data.py [--raw PATH] [--out DIR]
"""

from __future__ import annotations

import argparse
import ast
import collections
import hashlib
import html
import json
import re
from datetime import datetime, time, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
CAIRO = ZoneInfo("Africa/Cairo")
SESSION_CUTOFF = time(14, 30)
TRADING_WEEKDAYS = {6, 0, 1, 2, 3}  # Python weekday(): Sun=6, Mon=0 … Thu=3
EXCERPT_CHARS = 240

SOURCE_AMWAL = "Amwal Al Ghad"
SOURCE_ALMAL = "Al Mal"
SOURCE_CODE = {SOURCE_AMWAL: "amwal", SOURCE_ALMAL: "almal"}

# Lower rank = stronger evidence that the article is about the company.
MATCH_LEVEL_RANK = {
    "tag_archive_heading_verified": 0,
    "title_match": 1,
    "title_match_candidate_review": 2,
    "body_mention_boundary_unconfirmed_review": 3,
    "alias_derived_unverified": 4,
}
# Aliases that are ordinary Arabic words/phrases and would create false links.
ALIAS_STOPLIST = {"فوري", "شركة مدينة"}
MIN_ALIAS_CHARS = 4
# Short codes used in the slim index (keeps articles-index.json under 5 MB).
MATCH_LEVEL_CODE = {
    "tag_archive_heading_verified": "verified",
    "title_match": "title",
    "title_match_candidate_review": "title_review",
    "body_mention_boundary_unconfirmed_review": "body_review",
    "alias_derived_unverified": "alias",
}
QUALITY_FLAG_CODE = {
    "article_end_boundary_not_observed": "no_end_boundary",
    "body_under_150_words_review": "under_150_words",
    "short_body_under_100_words": "under_100_words",
    "high_link_density_review": "high_link_density",
    "trafilatura_fallback_review": "fallback_extractor",
    "related_section_separated": "related_separated",
}

AR_RANGE = "؀-ۿ"
_DIACRITICS = re.compile("[ً-ْٰـ]")
_TAGS = re.compile(r"<[^>]+>")
_WS = re.compile(r"\s+")
_ALMAL_TITLE_SUFFIX = re.compile(r"\s*[-–|]\s*جريدة المال\s*$")
_ALMAL_ID = re.compile(r"almalnews\.com/(\d+)/")


# ── text helpers ──────────────────────────────────────────────────────────────
def clean_text(value: str | None) -> str:
    if not value:
        return ""
    return _WS.sub(" ", html.unescape(_TAGS.sub(" ", value))).strip()


def excerpt_of(text: str) -> str:
    text = clean_text(text)
    if len(text) <= EXCERPT_CHARS:
        return text
    cut = text[:EXCERPT_CHARS]
    return cut[: cut.rfind(" ")].rstrip("،,.؛ ") + "…" if " " in cut else cut + "…"


def normalize_ar(text: str) -> str:
    """Normalise Arabic for matching: strip diacritics/tatweel, unify alef/ya/ta-marbuta."""
    text = _DIACRITICS.sub("", text)
    text = re.sub("[إأآٱ]", "ا", text)
    return text.replace("ى", "ي").replace("ة", "ه").lower()


def is_arabic(text: str) -> bool:
    return any("؀" <= ch <= "ۿ" for ch in text)


def parse_list(value):
    """company_associations / flags may be real lists or stringified lists."""
    if value is None or value == "":
        return []
    if isinstance(value, list):
        return value
    try:
        return json.loads(value)
    except (TypeError, ValueError):
        return ast.literal_eval(value)


# ── time helpers ──────────────────────────────────────────────────────────────
def to_utc(value: str, assume_utc: bool) -> datetime:
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc if assume_utc else CAIRO)
    return dt.astimezone(timezone.utc)


def next_session(published_utc: datetime) -> str:
    """First EGX session whose price an article published at `published_utc` can affect."""
    local = published_utc.astimezone(CAIRO)
    day = local.date()
    if day.weekday() in TRADING_WEEKDAYS and local.time() <= SESSION_CUTOFF:
        return day.isoformat()
    day += timedelta(days=1)
    while day.weekday() not in TRADING_WEEKDAYS:
        day += timedelta(days=1)
    return day.isoformat()


def iso_z(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


# ── normalisation ─────────────────────────────────────────────────────────────
def normalize_almal(rec: dict) -> dict | None:
    if not rec.get("page_published_datetime"):
        return None
    url = rec["article_url"].strip()
    m = _ALMAL_ID.search(url)
    published = to_utc(rec["page_published_datetime"], assume_utc=False)
    companies = {}
    for c in parse_list(rec.get("company_associations")):
        cid = c.get("canonical_company_id") or c.get("ticker")
        level = c.get("association_match_level") or "title_match_candidate_review"
        prev = companies.get(cid)
        if prev is None or MATCH_LEVEL_RANK.get(level, 9) < MATCH_LEVEL_RANK.get(prev["match_level"], 9):
            companies[cid] = {
                "ticker": c["ticker"].removesuffix(".CA"),
                "name": (c.get("company") or "").split("|")[0].strip(),
                "id": cid,
                "match_level": level,
            }
    body = rec.get("body") or ""
    return {
        "id": f"al-{m.group(1)}" if m else "al-" + hashlib.sha1(url.encode()).hexdigest()[:10],
        "source": SOURCE_ALMAL,
        "title": _ALMAL_TITLE_SUFFIX.sub("", clean_text(rec.get("page_title"))),
        "excerpt": excerpt_of(body),
        "published_at_utc": iso_z(published),
        "url": url,
        "companies": companies,
        "quality_flags": sorted(set(parse_list(rec.get("extraction_quality_flags")))),
        "body_status": rec.get("body_status"),
        "_body_hash": rec.get("body_sha256") or hashlib.sha256(body.strip().encode()).hexdigest(),
        "_has_body": bool(body.strip()),
        "_published": published,
    }


def normalize_amwal(rec: dict) -> dict:
    published = to_utc(rec["published_at_utc"], assume_utc=True)
    body = rec.get("body") or ""
    return {
        "id": f"am-{rec['id']}",
        "source": SOURCE_AMWAL,
        "title": clean_text(rec.get("title")),
        "excerpt": excerpt_of(rec.get("excerpt") or body),
        "published_at_utc": iso_z(published),
        "url": rec["url"].strip(),
        "companies": {},
        "quality_flags": [],
        "body_status": None,
        "_body_hash": hashlib.sha256(body.strip().encode()).hexdigest(),
        "_has_body": bool(body.strip()),
        "_published": published,
    }


def merge_companies(target: dict, extra: dict) -> None:
    for cid, c in extra.items():
        prev = target.get(cid)
        if prev is None or MATCH_LEVEL_RANK[c["match_level"]] < MATCH_LEVEL_RANK[prev["match_level"]]:
            target[cid] = c


# ── alias tagging for untagged sources ────────────────────────────────────────
def build_alias_index(articles: list[dict], raw_almal: list[dict]):
    alias_to_company: dict[str, dict] = {}
    ambiguous: set[str] = set()
    companies_by_id = {cid: c for a in articles for cid, c in a["companies"].items()}
    for rec in raw_almal:
        for c in parse_list(rec.get("company_associations")):
            cid = c.get("canonical_company_id")
            for alias in (c.get("association_query") or "").split("|"):
                alias = alias.strip()
                if len(alias) < MIN_ALIAS_CHARS or alias in ALIAS_STOPLIST:
                    continue
                key = normalize_ar(alias)
                if key in alias_to_company and alias_to_company[key]["id"] != cid:
                    ambiguous.add(key)
                alias_to_company.setdefault(key, companies_by_id.get(cid) or {
                    "ticker": c["ticker"].removesuffix(".CA"), "name": c.get("company", ""), "id": cid})
    for key in ambiguous:
        alias_to_company.pop(key, None)
    # Longest aliases first so that "فوري لتكنولوجيا…" wins over shorter forms.
    keys = sorted(alias_to_company, key=len, reverse=True)
    pattern = re.compile(
        rf"(?<![{AR_RANGE}\w])(?:و|ب|ل)?({'|'.join(re.escape(k) for k in keys)})(?![{AR_RANGE}\w])"
    )
    return pattern, alias_to_company, len(ambiguous)


# ── main ──────────────────────────────────────────────────────────────────────
def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw", default=ROOT / "data/raw/EGX_News_100MB_Sample.json", type=Path)
    ap.add_argument("--out", default=ROOT / "data/processed", type=Path)
    args = ap.parse_args()

    with args.raw.open(encoding="utf-8") as fh:
        raw = json.load(fh)

    report = collections.OrderedDict()
    report["raw_records"] = len(raw)
    report["raw_by_source"] = dict(collections.Counter(r.get("_source") for r in raw))

    raw_almal = [r for r in raw if r.get("_source") == SOURCE_ALMAL]
    body_status = collections.Counter(r.get("body_status") for r in raw_almal)

    # 1) normalise + merge duplicates by URL
    by_url: dict[str, dict] = {}
    dropped_no_date = 0
    url_duplicates = 0
    for rec in raw:
        art = normalize_almal(rec) if rec.get("_source") == SOURCE_ALMAL else normalize_amwal(rec)
        if art is None:
            dropped_no_date += 1
            continue
        prev = by_url.get(art["url"])
        if prev:
            url_duplicates += 1
            merge_companies(prev["companies"], art["companies"])
            prev["quality_flags"] = sorted(set(prev["quality_flags"]) | set(art["quality_flags"]))
        else:
            by_url[art["url"]] = art

    # 2) remove exact duplicates by body hash (empty bodies are never treated as duplicates)
    by_hash: dict[str, dict] = {}
    articles: list[dict] = []
    body_duplicates = 0
    for art in sorted(by_url.values(), key=lambda a: a["_published"]):
        if art["_has_body"]:
            keep = by_hash.get(art["_body_hash"])
            if keep:
                body_duplicates += 1
                merge_companies(keep["companies"], art["companies"])
                continue
            by_hash[art["_body_hash"]] = art
        articles.append(art)

    # 3) alias tagging for articles without company tags (Amwal Al Ghad)
    pattern, alias_map, n_ambiguous = build_alias_index(articles, raw_almal)
    derived_links = 0
    derived_articles = 0
    for art in articles:
        if art["companies"]:
            continue
        hits = pattern.findall(normalize_ar(f"{art['title']} {art['excerpt']}"))
        for key in dict.fromkeys(hits):
            c = alias_map[key]
            if c["id"] not in art["companies"]:
                art["companies"][c["id"]] = {**c, "match_level": "alias_derived_unverified"}
                derived_links += 1
        derived_articles += bool(hits)

    # 4) session mapping
    for art in articles:
        art["session_date"] = next_session(art["_published"])

    # 5) outputs
    out = args.out
    (out / "articles").mkdir(parents=True, exist_ok=True)
    for old in (out / "articles").glob("*.json"):
        old.unlink()

    index, shards = [], collections.defaultdict(dict)
    for art in sorted(articles, key=lambda a: a["published_at_utc"], reverse=True):
        companies = sorted(art["companies"].values(), key=lambda c: (MATCH_LEVEL_RANK[c["match_level"]], c["ticker"]))
        row = {
            "id": art["id"],
            "source": SOURCE_CODE[art["source"]],
            "title": art["title"],
            "published_at_utc": art["published_at_utc"],
            "session_date": art["session_date"],
        }
        if companies:  # omitted = no company tag (never "neutral")
            row["companies"] = [{"ticker": c["ticker"], "id": c["id"], "match": MATCH_LEVEL_CODE[c["match_level"]]} for c in companies]
        flags = [QUALITY_FLAG_CODE.get(f, f) for f in art["quality_flags"] if f != "article_end_boundary_not_observed"]
        if flags:
            row["flags"] = flags
        index.append(row)
        shards[art["published_at_utc"][:7]][art["id"]] = {"excerpt": art["excerpt"], "url": art["url"]}

    write_json(out / "articles-index.json", index)
    for month, rows in shards.items():
        write_json(out / "articles" / f"{month}.json", rows)

    # companies
    comp: dict[str, dict] = {}
    names_ar: dict[str, collections.Counter] = collections.defaultdict(collections.Counter)
    names_en: dict[str, collections.Counter] = collections.defaultdict(collections.Counter)
    snapshots: dict[str, set] = collections.defaultdict(set)
    # Index-review snapshots the Al Mal tagger matched against. A ticker appears in a
    # snapshot only if it was tagged in that period, so this is a lower bound on membership.
    reviews: dict[str, dict] = {}
    for rec in raw_almal:
        for c in parse_list(rec.get("company_associations")):
            cid = c["canonical_company_id"]
            for n in [c.get("company", "")] + (c.get("association_query") or "").split("|"):
                for part in n.split("|"):
                    part = part.strip()
                    if part:
                        (names_ar if is_arabic(part) else names_en)[cid][part] += 1
            if c.get("snapshot_label"):
                snapshots[cid].add(c["snapshot_label"])
                review = reviews.setdefault(c["snapshot_label"], {
                    "label": c["snapshot_label"], "period_start": c.get("period_start"),
                    "period_end": c.get("period_end"), "tickers": set()})
                review["tickers"].add(c["ticker"].removesuffix(".CA"))
    for art in articles:
        for c in art["companies"].values():
            e = comp.setdefault(c["id"], {
                "id": c["id"], "ticker": c["ticker"],
                "isin": c["id"].removeprefix("EGXCO_") if c["id"].startswith("EGXCO_") else None,
                "articles_total": 0, "articles_verified": 0, "articles_alias_derived": 0,
                "by_source": collections.Counter(),  # keyed by source code
                "first": art["published_at_utc"], "last": art["published_at_utc"],
            })
            e["articles_total"] += 1
            e["articles_alias_derived" if c["match_level"] == "alias_derived_unverified" else "articles_verified"] += 1
            e["by_source"][SOURCE_CODE[art["source"]]] += 1
            e["first"] = min(e["first"], art["published_at_utc"])
            e["last"] = max(e["last"], art["published_at_utc"])
    companies_out = []
    for cid, e in comp.items():
        en = [n for n, _ in names_en[cid].most_common() if n.upper() != e["ticker"] and len(n) > 3]
        ar = [n for n, _ in names_ar[cid].most_common()]
        companies_out.append({
            **e,
            "name_en": en[0] if en else None,
            "name_ar": ar[0] if ar else None,
            "by_source": dict(e["by_source"]),
            "index_snapshots": sorted(snapshots[cid]),
        })
    companies_out.sort(key=lambda c: -c["articles_total"])
    write_json(out / "companies.json", companies_out)
    write_json(out / "index-reviews.json", [
        {**r, "tickers": sorted(r["tickers"])}
        for r in sorted(reviews.values(), key=lambda r: r["period_start"] or "")
    ], indent=2)

    # monthly coverage
    months = month_range(min(a["published_at_utc"] for a in articles), max(a["published_at_utc"] for a in articles))
    mi = {m: i for i, m in enumerate(months)}
    by_source = {code: [0] * len(months) for code in SOURCE_CODE.values()}
    by_company: dict[str, dict] = {}
    for art in articles:
        i = mi[art["published_at_utc"][:7]]
        by_source[SOURCE_CODE[art["source"]]][i] += 1
        for c in art["companies"].values():
            row = by_company.setdefault(c["ticker"], {"verified": [0] * len(months), "alias_derived": [0] * len(months)})
            row["alias_derived" if c["match_level"] == "alias_derived_unverified" else "verified"][i] += 1
    write_json(out / "coverage-monthly.json", {"months": months, "by_source": by_source, "by_company": by_company})

    match_levels = collections.Counter(c["match_level"] for a in articles for c in a["companies"].values())
    report.update({
        "dropped_missing_date": dropped_no_date,
        "url_duplicates_merged": url_duplicates,
        "body_hash_duplicates_removed": body_duplicates,
        "unique_articles": len(articles),
        "unique_by_source": dict(collections.Counter(a["source"] for a in articles)),
        "empty_body_articles": sum(1 for a in articles if not a["_has_body"]),
        "date_range_utc": [articles[0]["published_at_utc"], articles[-1]["published_at_utc"]],
        "months": len(months),
        "articles_with_companies": sum(1 for a in articles if a["companies"]),
        "articles_alias_tagged": derived_articles,
        "alias_links_added": derived_links,
        "alias_dictionary_size": len(alias_map),
        "alias_ambiguous_dropped": n_ambiguous,
        "alias_stoplist": sorted(ALIAS_STOPLIST),
        "company_links_by_match_level": dict(match_levels),
        "distinct_companies": len(companies_out),
        "almal_body_status": dict(body_status),
        "almal_quality_flags": dict(collections.Counter(f for a in articles for f in a["quality_flags"])),
        "session_rule": "Sun-Thu sessions; published after 14:30 Africa/Cairo or on Fri/Sat -> next session; no holiday calendar",
        "rights_note": "Al Mal pages: bulk_reuse_permission_not_confirmed - show title, excerpt and link only",
        "index_bytes": (out / "articles-index.json").stat().st_size,
        "generated_at_utc": iso_z(datetime.now(timezone.utc)),
    })
    write_json(out / "prep-report.json", report, indent=2)

    print(json.dumps({k: v for k, v in report.items() if k not in ("alias_stoplist",)}, ensure_ascii=False, indent=2))


def month_range(first: str, last: str) -> list[str]:
    y, m = int(first[:4]), int(first[5:7])
    out = []
    while f"{y:04d}-{m:02d}" <= last[:7]:
        out.append(f"{y:04d}-{m:02d}")
        m += 1
        if m == 13:
            y, m = y + 1, 1
    return out


def write_json(path: Path, obj, indent: int | None = None) -> None:
    with path.open("w", encoding="utf-8", newline="\n") as fh:
        json.dump(obj, fh, ensure_ascii=False, indent=indent, separators=None if indent else (",", ":"))


if __name__ == "__main__":
    main()
