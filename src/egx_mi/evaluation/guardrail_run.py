"""
Run the Evaluation & Guardrail Layer (G1-G8) on the real POC news and Laya sentiment.

    python -X utf8 -m egx_mi.evaluation.guardrail_run [--out data/processed/nlp/evaluation_layer/poc_laya_v1]

Inputs, all real:
  articles   the 1,803 Direct POC articles (PostgreSQL direct_poc_article_news) for the 15 POC companies
  laya       data/processed/nlp/laya/final_article_sentiment.jsonl, joined by URL: Laya numbers its articles
             with an offset from the database ids, so its article_id is replaced with the database one
  aliases    company names and tickers of the 15 companies (PostgreSQL companies + company_aliases)
  calendar   observed EGX sessions (PostgreSQL trading_calendar)

No financial-event extraction is passed: the real LLM output has not arrived, so every article is evaluated as
one article-level sentiment unit. The illustrative LLM records are never fed in (the layer rejects non-real
model output). Reads the database only; writes files to --out.
"""
from __future__ import annotations

import argparse
import csv
import json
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
    with paths["laya"].open("w", encoding="utf-8") as fh:
        for r in laya:
            fh.write(json.dumps(r | {"article_id": ids[r["url"]]}, ensure_ascii=False) + "\n")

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

GUARDRAILS = [
    # id, name, what it checks (plain words), what a failure does, which units it applies to
    ("G1", "Format and scope", ("Every required field is there and valid: Laya's three probabilities sum to 1, its "
      "label is the most likely one, the three ways of combining chunks are reported, and the article is Direct news."),
     "blocks", "every"),
    ("G2", "Right company", ("The company an event is about is one of the 15, is named in the article and is "
      "supported by the quoted evidence."), "blocks", "events"),
    ("G3", "Quote is real", "The evidence sentence the LLM quotes appears word for word in the article.",
     "blocks", "events"),
    ("G4", "Second opinion", ("Compares independent signals: Laya's three ways of combining an article's chunks, and "
      "later the LLM's sentiment against Laya's. Disagreement is flagged, never blocked."), "flags", "every"),
    ("G5", "Financial logic", ("Whether the direction and strength of the sentiment make financial sense. Switched off "
      "for the POC (deferred)."), "disabled", "none"),
    ("G6", "Confidence", "The LLM's own confidence for the article is at least 0.5 (provisional, not calibrated).",
     "blocks", "events"),
    ("G7", "Timing and duplicates", ("The publication time is valid, the article maps to the first EGX session it can "
      "affect (cut-off 14:30 Cairo) with no look-ahead, and no article or event is counted twice."), "blocks", "every"),
    ("G8", "Audit trail", "Every result is written to the audit log with its run id.", "logs", "every"),
]
FINDING_LABELS = {
    "laya_aggregation_methods_disagree": ("Laya's combining methods disagree",
                                          ("Long articles are cut into chunks. The three ways of combining the chunk "
                                           "scores did not give the same label.")),
    "calendar_uncertain": ("Session day unverified",
                           ("The article falls on a weekday with no observed session that is not on a verified holiday "
                            "list, so its session mapping could shift.")),
    "published_after_session_close": ("Published after the close",
                                      ("Published after the market closed but before the 14:30 cut-off; it keeps "
                                       "that day's session.")),
}
STATUS_KEYS = {"PASSED": "passed", "WARNING": "warning", "FAILED": "failed", "NOT_APPLICABLE": "notApplicable",
               "SKIPPED": "skipped", "NOT_EVALUATED": "notEvaluated"}
CONFIDENCE_BINS = [0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0001]


def _records(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _excerpt(text: str | None, n: int = 220) -> str:
    text = " ".join((text or "").split())
    return text if len(text) <= n else text[:n].rsplit(" ", 1)[0] + "…"


def summarise(tickers: dict[str, str], out: Path = OUT_DIR) -> tuple[dict, list[dict]]:
    """The run's outcome for the NLP quality page, and one feed row per article for the News page."""
    run_dir, inputs = out / "run", out / "inputs"
    manifest = json.loads((run_dir / "run_manifest.json").read_text(encoding="utf-8"))
    results = _records(run_dir / "guardrail_results.jsonl")
    release = {r["article_id"]: r for r in _records(run_dir / "article_release.jsonl")}
    articles = {a["article_id"]: a for a in _records(inputs / "articles.jsonl")}
    laya = {r["article_id"]: r for r in _records(inputs / "laya.jsonl")}

    counts: dict[str, dict[str, int]] = {g[0]: {k: 0 for k in STATUS_KEYS.values()} for g in GUARDRAILS}
    findings: dict[tuple[str, str], int] = {}
    flags: dict[str, list[str]] = {a: [] for a in articles}
    diag: dict[str, dict] = {}
    for r in results:
        counts[r["guardrail_id"]][STATUS_KEYS[r["status"]]] += 1
        for f in r["findings"]:
            findings[(r["guardrail_id"], f["code"])] = findings.get((r["guardrail_id"], f["code"]), 0) + 1
            if f["code"] in FINDING_LABELS:
                flags[r["article_id"]].append(f["code"])
        if r["guardrail_id"] == "G4":
            diag[r["article_id"]] = r["metrics"].get("laya") or {}

    guardrails = [{"id": gid, "name": name, "checks": checks, "role": role, "appliesTo": applies,
                   "counts": counts[gid],
                   "findings": [{"code": code, "label": FINDING_LABELS.get(code, (code, ""))[0],
                                 "meaning": FINDING_LABELS.get(code, ("", ""))[1], "count": n}
                                for (g, code), n in sorted(findings.items(), key=lambda kv: -kv[1]) if g == gid]}
                  for gid, name, checks, role, applies in GUARDRAILS]

    feed, companies, monthly = [], {}, {}
    for aid, a in articles.items():
        lr = laya[aid]
        ticks = sorted(tickers[c] for c in a["company_ids"] if c in tickers)
        decision = release[aid]["article_decision"]
        row = {"id": aid, "date": a["effective_trade_date"], "publishedAt": a["published_at"], "source": a["source"],
               "title": a["title"], "excerpt": _excerpt(a["body"]), "url": a["url"], "tickers": ticks,
               "sentiment": lr["predicted_sentiment"], "positive": lr["sentiment_positive_probability"],
               "neutral": lr["sentiment_neutral_probability"], "negative": lr["sentiment_negative_probability"],
               "decision": decision, "flags": flags[aid]}
        feed.append(row)
        for t in ticks:
            c = companies.setdefault(t, {"ticker": t, "articles": 0, "positive": 0, "neutral": 0, "negative": 0,
                                         "pass": 0, "methodsDisagree": 0, "timing": 0})
            c["articles"] += 1
            c[row["sentiment"]] += 1
            c["pass"] += decision == "PASS"
            c["methodsDisagree"] += "laya_aggregation_methods_disagree" in row["flags"]
            c["timing"] += any(f != "laya_aggregation_methods_disagree" for f in row["flags"])
        m = monthly.setdefault(row["date"][:7], {"month": row["date"][:7], "articles": 0, "pass": 0,
                                                 "methodsDisagree": 0, "timing": 0})
        m["articles"] += 1
        m["pass"] += decision == "PASS"
        m["methodsDisagree"] += "laya_aggregation_methods_disagree" in row["flags"]
        m["timing"] += any(f != "laya_aggregation_methods_disagree" for f in row["flags"])
    feed.sort(key=lambda r: (r["publishedAt"], r["id"]), reverse=True)

    top = [d.get("max_probability") for d in diag.values() if d.get("max_probability") is not None]
    margin = sorted(d["top2_margin"] for d in diag.values() if d.get("top2_margin") is not None)
    bins = [{"from": lo, "to": min(hi, 1.0), "count": sum(lo <= v < hi for v in top)}
            for lo, hi in zip(CONFIDENCE_BINS, CONFIDENCE_BINS[1:])]
    methods = ("equal_weighted_mean", "token_count_weighted_mean", "majority_vote")

    def example(row: dict, code: str) -> dict:
        d = diag.get(row["id"], {})
        return {k: row[k] for k in ("id", "date", "title", "url", "tickers", "sentiment")} | {
            "code": code, "methods": {m: (d.get("method_predictions") or {}).get(m) for m in methods},
            "topProbability": d.get("max_probability")}

    decisions = manifest["decisions"]
    summary = {
        "run": {"runId": manifest["run_id"], "configVersion": manifest["config_version"],
                "schemaVersion": manifest["schema_version"], "unifiedOutput": results[0]["schema_version"],
                "layaRequired": manifest["laya_required"], "calendar": "PostgreSQL trading_calendar (observed sessions)",
                "aliases": {k: manifest["company_alias_reference"][k] for k in
                            ("usable_aliases", "companies", "companies_with_grounding_alias", "status_defaulted")},
                "missingReference": manifest["missing_reference_data"], "decisionCutoff": manifest["decision_cutoff"],
                "sessionCutoff": manifest["session_cutoff_local"], "timezone": manifest["market_timezone"]},
        "units": {"total": manifest["n_reports"], "articles": len(articles), "eventUnits": 0},
        "decisions": decisions, "level2": manifest["level2_records"],
        "guardrails": guardrails,
        "laya": {"labels": {s: sum(r["sentiment"] == s for r in feed) for s in ("positive", "neutral", "negative")},
                 "methodsAgree": sum(not any(f == "laya_aggregation_methods_disagree" for f in r["flags"])
                                     for r in feed),
                 "confidence": bins, "medianTop": float(pd.Series(top).median()) if top else None,
                 "medianMargin": margin[len(margin) // 2] if margin else None,
                 "closeCalls": sum(v < 0.1 for v in margin)},
        "companies": sorted(companies.values(), key=lambda c: -c["articles"]),
        "monthly": sorted(monthly.values(), key=lambda m: m["month"]),
        "examples": {"methods": [example(r, "laya_aggregation_methods_disagree") for r in feed
                                 if "laya_aggregation_methods_disagree" in r["flags"]][:8],
                     "timing": [example(r, f) for r in feed for f in r["flags"]
                                if f != "laya_aggregation_methods_disagree"][:8]},
    }
    return summary, feed


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", type=Path, default=OUT_DIR)
    args = parser.parse_args()
    res = run(args.out)
    print(json.dumps({"run_id": res.get("run_id"), "decisions": res.get("decisions")}, default=str))


if __name__ == "__main__":
    main()
