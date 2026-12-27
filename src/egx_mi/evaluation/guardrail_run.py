"""
Run the Evaluation & Guardrail Layer (G1-G8) on the real POC news and Laya sentiment.

    python -X utf8 -m egx_mi.evaluation.guardrail_run [--out data/processed/nlp/evaluation_layer/poc_laya_v1]

Inputs, all real:
  articles   the 1,803 Direct POC articles (PostgreSQL direct_poc_article_news) for the 15 POC companies
  laya       data/processed/nlp/laya/final_article_sentiment.jsonl, joined by URL: Laya numbers its articles
             with an offset from the database ids, so its article_id is replaced with the database one
  aliases    company names and tickers of the 15 companies (PostgreSQL companies + company_aliases)
  calendar   observed EGX sessions (PostgreSQL trading_calendar)

This runs the layer on Laya's sentiment only (no event extraction is passed), one article-level unit per
article. Reads the database only; writes files to --out. The dashboard shows a different, imported run:
Evaluation Layer v1.9 on the real JAIS event output (SUMMARY_DIR, see summarise).
"""
from __future__ import annotations

import argparse
import csv
import json
from collections import Counter
from pathlib import Path

import pandas as pd

from egx_mi.config import ROOT
from egx_mi.evaluation import news_residuals as nr

OUT_DIR = ROOT / "data" / "processed" / "nlp" / "evaluation_layer" / "poc_laya_v1"


def export_inputs(work: Path) -> dict[str, Path]:
    from egx_mi.db import read_sql

    work.mkdir(parents=True, exist_ok=True)
    articles = read_sql("SELECT article_id, url, source, published_at, effective_trade_date, company_ids, "
                        "clean_title AS title, clean_body AS body, article_text FROM direct_poc_article_news "
                        "ORDER BY article_id")
    ids = articles.set_index("url")["article_id"].astype(str).to_dict()
    paths = {k: work / f for k, f in [("articles", "articles.jsonl"), ("laya", "laya.jsonl"),
                                      ("aliases", "aliases.csv"), ("calendar", "sessions.csv")]}
    with paths["articles"].open("w", encoding="utf-8") as fh:
        for a in articles.itertuples():
            fh.write(json.dumps({"article_id": str(a.article_id), "url": a.url, "source": a.source,
                                 "published_at": a.published_at.isoformat(),
                                 "effective_trade_date": str(a.effective_trade_date),
                                 "company_ids": list(a.company_ids), "title": a.title, "body": a.body,
                                 "article_text": a.article_text}, ensure_ascii=False) + "\n")

    laya = [json.loads(line) for line in nr.SENTIMENT_PATH.read_text(encoding="utf-8").splitlines() if line.strip()]
    missing = [r["url"] for r in laya if r["url"] not in ids]
    if missing or len(laya) != len(articles):
        raise ValueError(f"Laya and the POC articles do not match one to one ({len(laya)} vs {len(articles)}).")
    # The session date comes from the database (each session's real close, V26), not Laya's own copy.
    sessions_by_url = articles.set_index("url")["effective_trade_date"].astype(str).to_dict()
    with paths["laya"].open("w", encoding="utf-8") as fh:
        for r in laya:
            fh.write(json.dumps(r | {"article_id": ids[r["url"]], "effective_trade_date": sessions_by_url[r["url"]]},
                                ensure_ascii=False) + "\n")

    companies = sorted({c for cs in articles["company_ids"] for c in cs})
    names = read_sql("SELECT company_id, name_en, name_ar FROM companies WHERE company_id = ANY(%(ids)s)",
                     params={"ids": companies})
    aliases = read_sql("SELECT company_id, alias, alias_type, valid_from, valid_to FROM company_aliases "
                       "WHERE company_id = ANY(%(ids)s)", params={"ids": companies})
    rows = [(r.company_id, r.alias, r.alias_type, r.valid_from or "", r.valid_to or "") for r in aliases.itertuples()]
    for r in names.itertuples():
        rows += [(r.company_id, n, "name", "", "") for n in (r.name_en, r.name_ar) if n]
    with paths["aliases"].open("w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["company_id", "alias", "alias_type", "valid_from", "valid_to"])
        w.writerows(sorted(set(rows)))

    sessions = read_sql("SELECT trade_date FROM trading_calendar ORDER BY trade_date")
    sessions.to_csv(paths["calendar"], index=False)
    return paths


def run(out: Path = OUT_DIR) -> dict:
    from egx_mi.nlp.evaluation_layer.run import evaluate_files

    paths = export_inputs(out / "inputs")
    return evaluate_files(paths["articles"], None, out / "run", laya_path=paths["laya"],
                          aliases_path=[paths["aliases"]], trading_calendar_path=paths["calendar"], overwrite=True)


# ---------------------------------------------------------------- summary for the dashboard

# The run the dashboard shows: Evaluation Layer v1.9 on the real JAIS event output and Laya's sentiment
# (run d9c2afb6c4fe). It was run outside this repository and is imported as saved, not re-run: migration V26
# corrected 13 session dates after it, so a new run could give slightly different totals. Its files are shared
# privately and kept, git-ignored, in this folder. Article text, dates, companies and Laya's numbers still come
# from the database export in OUT_DIR/inputs.
SUMMARY_DIR = ROOT / "data" / "processed" / "nlp" / "evaluation_layer" / "poc_jais_v1.9"

GUARDRAILS = [
    # id, name, what it checks (plain words), what a failure does, which units it applies to
    ("G1", "Format and scope", ("Every required field is there and valid: Laya's three probabilities sum to 1 and its "
      "label is the most likely one; each LLM event has a valid category and at least one company; and the LLM run "
      "confirms its generation finished, so an article with no event really had none."), "blocks", "every"),
    ("G2", "Right company", ("The company an event is about is one of the 15 POC companies, is named in the article, and "
      "the quoted evidence is really about it: a quote that only lists it in a price ranking or an index report, or "
      "mentions it as a comparison, does not count."), "blocks", "events"),
    ("G3", "Quote is real", ("The evidence sentence the LLM quotes appears word for word in the article, and it "
      "contains a word that fits the event's label (for example \"capital\" for a capital increase)."),
     "blocks", "events"),
    ("G4", "Second opinion", ("Compares independent signals: Laya's three ways of combining an article's chunks, and the "
      "LLM's sentiment against Laya's. A disagreement is only a note, passed on to the next NLP stage; an event whose "
      "quoted figures contradict its own sentiment (profit fell, sentiment positive) is held."), "blocks", "every"),
    ("G5", "Financial logic", ("Whether the direction and strength of the sentiment make financial sense. Switched off "
      "for the POC (deferred)."), "disabled", "none"),
    ("G6", "Confidence", "The LLM's own confidence for the article is at least 0.5 (provisional, not calibrated).",
     "blocks", "events"),
    ("G7", "Timing and duplicates", ("The publication time is valid, the article maps to the first EGX session it can "
      "affect (cut-off 14:30 Cairo) with no look-ahead, it was not published after that session's own close (13:30 in "
      "Ramadan), and no article or event is counted twice."), "blocks", "every"),
    ("G8", "Audit trail", "Every result is written to the audit log with its run id.", "logs", "every"),
]
FINDING_LABELS = {
    # Codes that hold an article for review
    "generation_status_unverified": ("No event, generation unconfirmed",
                                     ("The LLM returned no event, and the run's metadata cannot confirm that its "
                                      "generation finished correctly, so \"no event\" cannot be trusted yet.")),
    "missing_affected_companies": ("Event names no company", "An extracted event lists no affected company."),
    "invalid_category": ("Unknown event category", "An event's category is not one of the schema's categories."),
    "evidence_target_unverified": ("Quote not shown to be about the company",
                                   ("The company is named in the article, but the quoted evidence cannot be tied to "
                                    "it.")),
    "company_not_mentioned": ("Company not named", "The company the event is about is not clearly named in the article."),
    "evidence_names_other_company": ("Quote is about another company",
                                     "The quoted evidence names a different company from the one the event is about."),
    "company_reference_ambiguous": ("Company name ambiguous",
                                    "The article only uses a name that could mean more than one company."),
    "event_label_unsupported": ("Quote doesn't support the label",
                                "The quote has no word that fits the event's label (for example \"capital\" for a "
                                "capital increase)."),
    "evidence_not_verbatim": ("Quote not in the article", "The quoted evidence does not appear word for word in the article."),
    "inconsistent_event_sentiment": ("Figures contradict the sentiment",
                                     "The quoted figures point one way and the event's sentiment the other (for "
                                     "example profit fell, sentiment positive)."),
    "low_confidence": ("Low LLM confidence", "The LLM's own confidence for the article is below 0.5."),
    "effective_date_after_close": ("Mapped to a closed session",
                                   ("Published after its session's own close (13:30 in Ramadan) but mapped to that "
                                    "session: a look-ahead. Corrected in the database by migration V26, after this "
                                    "run.")),
    # Notes that never hold an article
    "laya_aggregation_methods_disagree": ("Laya's combining methods disagree",
                                          ("Long articles are cut into chunks. The three ways of combining the chunk "
                                           "scores did not give the same label.")),
    "laya_llm_neutral_vs_directional": ("Laya and the LLM differ: neutral vs a direction",
                                        "One of the two called the article neutral, the other positive or negative."),
    "laya_llm_opposite_direction": ("Laya and the LLM point opposite ways",
                                    "One called the article positive, the other negative."),
    "cross_scope_disagreement_warning": ("Article and event sentiment differ",
                                         "The sentiment for the whole article differs from the sentiment of an event in it."),
    "evidence_from_headline": ("Quote taken from the headline", "The evidence is the headline rather than the body."),
    "company_not_named_in_evidence": ("Company not named in the quote",
                                      "The company is named in the article but not inside the quoted sentence."),
    "same_story_other_article": ("Same story in another article", "Another article tells the same story; it is counted once."),
    "calendar_uncertain": ("Session day unverified",
                           ("The article falls on a weekday with no observed session that is not on a verified holiday "
                            "list, so its session mapping could shift.")),
    "published_after_session_close": ("Published after the close",
                                      ("Published after that day's session had closed, before the 14:30 cut-off.")),
    "effective_date_later_than_calendar": ("Moved to the next session",
                                           ("Published after that day's early close (13:30 in Ramadan), so it counts "
                                            "for the next session: later than the regular 14:30 rule gives. Later is "
                                            "safe, with no look-ahead.")),
}
# One story, one note: an article held for a code does not also show the plain note that code comes with.
SUPERSEDES = {"effective_date_after_close": "published_after_session_close",
              "effective_date_later_than_calendar": "published_after_session_close"}
# Not shown: an internal note on every article, and G2's "could not be evaluated" for events without a company,
# which G1 already reports as missing_affected_companies (the same articles; counting both would double them).
HIDDEN = {"mandatory_guardrail_not_evaluated"}
HIDDEN_PREFIXES = ("legacy_",)
# Who fixes each held code, in the layer's correction loop (Loop 1).
FIXED_BY = {"effective_date_after_close": "the news data step",
            "generation_status_unverified": "the LLM step (re-run with its generation metadata)"}
FIXED_BY_DEFAULT = "the LLM extraction step"
STATUS_KEYS = {"PASSED": "passed", "WARNING": "warning", "FAILED": "failed", "NOT_APPLICABLE": "notApplicable",
               "SKIPPED": "skipped", "NOT_EVALUATED": "notEvaluated", "ERROR": "error"}
# An article can have several units (one per event and company); it counts once per guardrail, at its worst status.
SEVERITY = ["ERROR", "FAILED", "NOT_EVALUATED", "WARNING", "PASSED", "NOT_APPLICABLE", "SKIPPED"]
REVIEW_GROUPS = {"empty_unverified": "noEvent"}  # generation_state -> group; every other held article: "problem"
CONFIDENCE_BINS = [0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0001]


def _max_attempts() -> int | None:
    """Correction attempts an article gets before a REVIEW becomes REJECT (decision.max_correction_attempts)."""
    import yaml

    path = ROOT / "config" / "nlp" / "evaluation_layer.yaml"
    if not path.exists():
        return None
    return (yaml.safe_load(path.read_text(encoding="utf-8")).get("decision") or {}).get("max_correction_attempts")


def _records(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _excerpt(text: str | None, n: int = 220) -> str:
    text = " ".join((text or "").split())
    return text if len(text) <= n else text[:n].rsplit(" ", 1)[0] + "…"


def _shown(code: str) -> bool:
    return code not in HIDDEN and not code.startswith(HIDDEN_PREFIXES)


def run_ids_to_db(out: Path, articles: dict[str, dict]) -> dict[str, str]:
    """The run's article ids -> database ids. A run made outside this repository numbers articles its own way,
    so its ids are joined on URL through article_decisions_by_url.csv; a run made here already uses database ids."""
    path = out / "article_decisions_by_url.csv"
    if not path.exists():
        return {a: a for a in articles}
    by_url = {a["url"]: aid for aid, a in articles.items()}
    with path.open(encoding="utf-8-sig", newline="") as fh:
        rows = list(csv.DictReader(fh))
    missing = [r["url"] for r in rows if r["url"] not in by_url]
    if missing or len(rows) != len(articles):
        raise ValueError(f"The run's articles do not match the database one to one by URL "
                         f"({len(rows)} rows, {len(articles)} articles, {len(missing)} URLs not found).")
    return {r["run_article_id"]: by_url[r["url"]] for r in rows}


def run_event_companies(out: Path = SUMMARY_DIR) -> dict[str, set[str]]:
    """The companies each article's event units name, in the run's own article ids."""
    found: dict[str, set[str]] = {}
    with (out / "run" / "guardrail_results.jsonl").open(encoding="utf-8") as fh:
        for line in fh:
            row = json.loads(line)
            parts = str(row["evaluation_unit_id"]).split("|")
            found.setdefault(str(row["article_id"]), set())
            if len(parts) > 2 and parts[1].startswith("e") and parts[2].startswith("EGXCO_"):
                found[str(row["article_id"])].add(parts[2])
    return found


def run_decisions(out: Path = SUMMARY_DIR) -> dict[str, str]:
    """Each article's decision, in the run's own article ids."""
    with (out / "run" / "article_release.jsonl").open(encoding="utf-8") as fh:
        return {str(r["article_id"]): r["article_decision"] for r in map(json.loads, fh) if r}


def summarise(tickers: dict[str, str], out: Path = SUMMARY_DIR,
              inputs: Path | None = None) -> tuple[dict, list[dict]]:
    """The run's outcome for the NLP quality page, and one feed row per article for the News page.

    Everything is counted in articles, never in units: a unit is one event-company pair (or the whole article when
    it has no event), and one article can have several."""
    run_dir = out / "run"
    # A run made here keeps its database export beside it; an imported run uses the Laya run's export.
    inputs = inputs or (out / "inputs" if (out / "inputs" / "articles.jsonl").exists() else OUT_DIR / "inputs")
    manifest = json.loads((run_dir / "run_manifest.json").read_text(encoding="utf-8"))
    articles = {a["article_id"]: a for a in _records(inputs / "articles.jsonl")}
    laya = {r["article_id"]: r for r in _records(inputs / "laya.jsonl")}
    to_db = run_ids_to_db(out, articles)
    results = [r | {"article_id": to_db[str(r["article_id"])]} for r in _records(run_dir / "guardrail_results.jsonl")]
    release = {to_db[str(r["article_id"])]: r for r in _records(run_dir / "article_release.jsonl")}
    if set(release) != set(articles):
        raise ValueError(f"The run decided {len(release)} articles, the database has {len(articles)}.")
    level2_path = run_dir / "level2_input.jsonl"
    level2 = _records(level2_path) if level2_path.exists() else []

    worst: dict[tuple[str, str], str] = {}
    codes: dict[str, dict[str, set[str]]] = {a: {} for a in articles}  # article -> guardrail -> codes
    blocking: set[str] = set()
    diag: dict[str, dict] = {}
    closes: dict[str, str] = {}
    event_units = set()
    for r in results:
        aid, gid, status = r["article_id"], r["guardrail_id"], r["status"]
        if status not in STATUS_KEYS:
            raise ValueError(f"Unknown guardrail status {status!r}.")
        key = (aid, gid)
        if key not in worst or SEVERITY.index(status) < SEVERITY.index(worst[key]):
            worst[key] = status
        if "|e" in str(r.get("evaluation_unit_id", "")):
            event_units.add(r["evaluation_unit_id"])
        for f in r["findings"]:
            if _shown(f["code"]):
                codes[aid].setdefault(gid, set()).add(f["code"])
                if f.get("blocking"):
                    blocking.add(f["code"])
        if gid == "G7" and (r.get("metrics") or {}).get("calendar", {}).get("session_close"):
            closes[aid] = r["metrics"]["calendar"]["session_close"]
        if gid == "G4" and aid not in diag and (r.get("metrics") or {}).get("laya"):
            diag[aid] = r["metrics"]["laya"]
    for by_g in codes.values():
        for cs in by_g.values():
            for code, plain in SUPERSEDES.items():
                if code in cs:
                    cs.discard(plain)

    counts = {g[0]: {k: 0 for k in STATUS_KEYS.values()} for g in GUARDRAILS}
    for (_, gid), status in worst.items():
        counts[gid][STATUS_KEYS[status]] += 1
    findings: dict[tuple[str, str], int] = {}
    for by_g in codes.values():
        for gid, cs in by_g.items():
            for c in cs:
                findings[(gid, c)] = findings.get((gid, c), 0) + 1
    guardrails = [{"id": gid, "name": name, "checks": checks, "role": role, "appliesTo": applies,
                   "counts": counts[gid],
                   "findings": [{"code": code, "label": FINDING_LABELS.get(code, (code, ""))[0],
                                 "meaning": FINDING_LABELS.get(code, ("", ""))[1], "count": n,
                                 "holds": code in blocking}
                                for (g, code), n in sorted(findings.items(), key=lambda kv: (-kv[1], kv[0])) if g == gid]}
                  for gid, name, checks, role, applies in GUARDRAILS]

    def flags_of(aid: str) -> list[str]:
        """Holding reasons first, then notes; each code once."""
        cs = {c for by in codes[aid].values() for c in by if c in FINDING_LABELS}
        return sorted(cs, key=lambda c: (c not in blocking, c))

    def g7(aid: str) -> bool:
        return bool(codes[aid].get("G7"))

    feed, companies, monthly = [], {}, {}
    for aid, a in articles.items():
        lr, rel = laya[aid], release[aid]
        ticks = sorted(tickers[c] for c in a["company_ids"] if c in tickers)
        decision = rel["article_decision"]
        group = None if decision == "PASS" else REVIEW_GROUPS.get(rel.get("generation_state"), "problem")
        row = {"id": aid, "date": a["effective_trade_date"], "publishedAt": a["published_at"], "source": a["source"],
               "title": a["title"], "excerpt": _excerpt(a["body"]), "url": a["url"], "tickers": ticks,
               "sentiment": lr["predicted_sentiment"], "positive": lr["sentiment_positive_probability"],
               "neutral": lr["sentiment_neutral_probability"], "negative": lr["sentiment_negative_probability"],
               "decision": decision, "reviewGroup": group, "flags": flags_of(aid)}
        feed.append(row)
        disagree = "laya_aggregation_methods_disagree" in row["flags"]
        for t in ticks:
            c = companies.setdefault(t, {"ticker": t, "articles": 0, "positive": 0, "neutral": 0, "negative": 0,
                                         "pass": 0, "review": 0, "methodsDisagree": 0, "timing": 0})
            c["articles"] += 1
            c[row["sentiment"]] += 1
            c["pass"] += decision == "PASS"
            c["review"] += decision != "PASS"
            c["methodsDisagree"] += disagree
            c["timing"] += g7(aid)
        m = monthly.setdefault(row["date"][:7], {"month": row["date"][:7], "articles": 0, "pass": 0, "review": 0,
                                                 "methodsDisagree": 0, "timing": 0})
        m["articles"] += 1
        m["pass"] += decision == "PASS"
        m["review"] += decision != "PASS"
        m["methodsDisagree"] += disagree
        m["timing"] += g7(aid)
    feed.sort(key=lambda r: (r["publishedAt"], r["id"]), reverse=True)

    top = [d.get("max_probability") for d in diag.values() if d.get("max_probability") is not None]
    margin = sorted(d["top2_margin"] for d in diag.values() if d.get("top2_margin") is not None)
    bins = [{"from": lo, "to": min(hi, 1.0), "count": sum(lo <= v < hi for v in top)}
            for lo, hi in zip(CONFIDENCE_BINS, CONFIDENCE_BINS[1:], strict=False)]
    methods = ("equal_weighted_mean", "token_count_weighted_mean", "majority_vote")

    def example(row: dict, code: str) -> dict:
        d = diag.get(row["id"], {})
        return {k: row[k] for k in ("id", "date", "title", "url", "tickers", "sentiment")} | {
            "code": code, "methods": {m: (d.get("method_predictions") or {}).get(m) for m in methods},
            "topProbability": d.get("max_probability")}

    held = []
    for row in feed:
        if row["decision"] == "PASS":
            continue
        rel = release[row["id"]]
        reasons = sorted({c for h in rel.get("hold_reasons") or [] for c in h.get("codes", []) if _shown(c)})
        held.append({k: row[k] for k in ("id", "date", "publishedAt", "title", "url", "tickers", "sentiment", "decision",
                                         "reviewGroup")}
                    | {"codes": reasons, "labels": [FINDING_LABELS.get(c, (c, ""))[0] for c in reasons],
                       "sessionClose": closes.get(row["id"]),
                       "fixedBy": next((FIXED_BY[c] for c in reasons if c in FIXED_BY), FIXED_BY_DEFAULT)})
    held.sort(key=lambda r: (r["publishedAt"], r["id"]), reverse=True)

    decisions = {k: sum(r["decision"] == k for r in feed) for k in ("PASS", "REVIEW", "REJECT")}
    groups = {"noEvent": sum(h["reviewGroup"] == "noEvent" for h in held),
              "problem": sum(h["reviewGroup"] == "problem" for h in held)}
    approved = manifest.get("external_outputs", {}).get("nlp_level2_approved_output", {})
    # The run mixes model builds; name each with its record count, most used first.
    models = Counter((r.get("versions") or {}).get("model_name") for r in level2 if (r.get("versions") or {}).get("model_name"))
    summary = {
        "run": {"runId": manifest["run_id"], "configVersion": manifest["config_version"],
                "schemaVersion": manifest["schema_version"], "unifiedOutput": results[0]["schema_version"],
                "layaRequired": manifest["laya_required"],
                "calendar": str(manifest.get("trading_calendar") or "PostgreSQL trading_calendar (observed sessions)"),
                "aliases": {k: manifest["company_alias_reference"][k] for k in
                            ("usable_aliases", "companies", "companies_with_grounding_alias", "status_defaulted")},
                "missingReference": manifest["missing_reference_data"], "decisionCutoff": manifest["decision_cutoff"],
                "sessionCutoff": manifest["session_cutoff_local"], "timezone": manifest["market_timezone"],
                "eventModel": "; ".join(f"{name} ({n} records)" for name, n in models.most_common()) or None},
        "units": {"total": len(articles), "articles": len(articles), "eventUnits": len(event_units),
                  "reports": manifest.get("n_reports", len(articles))},
        "decisions": decisions, "reviewGroups": groups,
        "level2": manifest["level2_records"],
        "level2Articles": approved.get("articles", len({r["article_id"] for r in level2}) or decisions["PASS"]),
        "guardrails": guardrails,
        "laya": {"labels": {s: sum(r["sentiment"] == s for r in feed) for s in ("positive", "neutral", "negative")},
                 "methodsAgree": sum("laya_aggregation_methods_disagree" not in r["flags"] for r in feed),
                 "confidence": bins, "medianTop": float(pd.Series(top).median()) if top else None,
                 "medianMargin": margin[len(margin) // 2] if margin else None,
                 "closeCalls": sum(v < 0.1 for v in margin)},
        "companies": sorted(companies.values(), key=lambda c: -c["articles"]),
        "monthly": sorted(monthly.values(), key=lambda m: m["month"]),
        "examples": {"methods": [example(r, "laya_aggregation_methods_disagree") for r in feed
                                 if "laya_aggregation_methods_disagree" in r["flags"]][:8],
                     "timing": [example(r, next(iter(sorted(codes[r["id"]]["G7"]))))
                                for r in feed if g7(r["id"])][:8]},
        "held": held,
        "maxCorrectionAttempts": _max_attempts(),
    }
    return summary, feed


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", type=Path, default=OUT_DIR)
    args = parser.parse_args()
    res = run(args.out)
    manifest = res.get("manifest") or {}
    print(json.dumps({"run_id": manifest.get("run_id"), "config": manifest.get("config_version"),
                      "decisions": manifest.get("decisions")}, default=str))


if __name__ == "__main__":
    main()
