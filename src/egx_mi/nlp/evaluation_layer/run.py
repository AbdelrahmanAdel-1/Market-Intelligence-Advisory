"""
Run the Evaluation & Guardrail Layer on files produced by NLP Level 1.

    python -m egx_mi.nlp.evaluation_layer.run \
        --articles articles.jsonl --extractions qwen_events.jsonl [--laya final_article_sentiment.jsonl] \
        [--labels human_labels.csv] [--company-master companies.csv] [--aliases aliases.csv] \
        [--decision-cutoff 2026-12-01T14:30:00+02:00] [--indirect-upstream qwen_relevance_scope.jsonl] \
        [--trading-calendar sessions.csv] [--resolver-aliases company_aliases.csv \
        [--resolver-companies companies.csv] | --resolver-from-settings] --out reports/run1

Inputs (JSON array or JSON Lines):
  articles     article_id, article_text | title + body, published_at, effective_trade_date,
               collected_at, source, url, content_hash, company_ids (Entity Layer candidates),
               optional news_origin (direct | indirect)
  extractions  article_id, output (raw LLM string or object, {"events": [...]}), model_name,
               model_version, prompt_version, attempt_count, latency_s, optional news_origin and
               done_reason / eval_count / num_predict (done_reason == "length" -> truncated)
  laya         Laya final_article_sentiment.jsonl records (docs/nlp/laya/output_schema.md)
  indirect-upstream  Qwen Indirect classification: article_id, relevance_score, scope, provenance

news_origin (Record Integration, deterministic): the article's own news_origin field; otherwise
"indirect" when the article is in --indirect-upstream; otherwise --default-news-origin (default
"direct": the --articles file is the Direct pipeline's dataset). Models never set it.
  trading-calendar  CSV of observed EGX sessions (trade_date or date column), e.g. an export of
               PostgreSQL trading_calendar; overrides config trading_calendar
  resolver-*   company master for canonical IDs (export of companies/company_aliases, or the
               15 PoC companies in config/settings.yaml)

Outputs in --out: evaluation_reports.{json,csv,xlsx}, evaluation_metrics.json,
evaluation_report.md, level2_input.jsonl (ONE unified file: Direct and Indirect records that may
enter Level 2, each with news_origin and target), audit_log.jsonl.
Reads files only: no database writes.
"""
from __future__ import annotations

import argparse
import csv
import json
import logging
import sys
from pathlib import Path
from typing import Optional

from egx_mi.nlp.entity_linking import normalize as normalize_arabic
from egx_mi.nlp.evaluation_layer.adapters import NEWS_ORIGINS, build_packets, index_by_article, read_json_records
from egx_mi.nlp.evaluation_layer.audit import AuditLogger
from egx_mi.nlp.evaluation_layer.company_identifiers import CompanyResolver
from egx_mi.nlp.evaluation_layer.config import ConfigError, active_profile, is_simulation_run, load_config
from egx_mi.nlp.evaluation_layer.guardrails import parse_timestamp
from egx_mi.nlp.evaluation_layer.metrics import label_based_metrics, label_free_metrics
from egx_mi.nlp.evaluation_layer.pipeline import evaluate_packets
from egx_mi.nlp.evaluation_layer.reporting import write_reports
from egx_mi.nlp.evaluation_layer.trading_calendar import TradingCalendar, _common_kwargs

log = logging.getLogger("egx_mi.nlp.evaluation_layer")
VERSION_KEYS = ("model_name", "model_version", "prompt_version", "codebook_version")


def read_csv(path: str | Path) -> list[dict]:
    with Path(path).open(encoding="utf-8-sig", newline="") as fh:
        return list(csv.DictReader(fh))


def load_aliases(path: str | Path) -> dict[str, list[str]]:
    """CSV with company_id and alias columns -> {company_id: [normalised aliases]} (same rule as entity_linking)."""
    out: dict[str, list[str]] = {}
    for row in read_csv(path):
        cid, alias = (row.get("company_id") or "").strip(), (row.get("alias") or "").strip()
        if cid and alias:
            n = normalize_arabic(alias)
            if len(n) >= 3:
                out.setdefault(cid, []).append(n)
    return out


def load_labels(path: str | Path) -> list[dict]:
    rows = read_csv(path) if str(path).lower().endswith(".csv") else read_json_records(path)
    for r in rows:
        v = r.get("is_relevant")
        if isinstance(v, str):
            r["is_relevant"] = {"true": True, "1": True, "yes": True, "false": False, "0": False,
                                "no": False}.get(v.strip().lower())
    return rows


def evaluate_files(articles_path, extractions_path, out_dir, laya_path=None, labels_path=None,
                   company_master_path=None, aliases_path=None, decision_cutoff: Optional[str] = None,
                   config_path=None, overrides: Optional[dict] = None, indirect_upstream_path=None,
                   trading_calendar_path=None, resolver: Optional[CompanyResolver] = None,
                   trading_calendar: Optional[TradingCalendar] = None,
                   company_exposures: Optional[dict] = None, default_news_origin: Optional[str] = "direct") -> dict:
    cfg = load_config(config_path, overrides)
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    audit = AuditLogger(out / "audit_log.jsonl", redact_keys=cfg.get("reporting", {}).get("redact_keys") or ())
    articles = read_json_records(articles_path)
    extractions: dict = {}
    for r in (read_json_records(extractions_path) if extractions_path else []):
        if isinstance(r, dict) and r.get("article_id") not in (None, ""):
            extractions.setdefault((str(r["article_id"]), r.get("news_origin")), r)
    laya = index_by_article(read_json_records(laya_path)) if laya_path else {}
    upstream = index_by_article(read_json_records(indirect_upstream_path)) if indirect_upstream_path else {}
    ctx = {}
    cal_cfg = cfg.get("trading_calendar") or {}
    if trading_calendar is None and trading_calendar_path:
        trading_calendar = TradingCalendar.from_csv(trading_calendar_path, cal_cfg.get("date_column"),
                                                    **_common_kwargs(cal_cfg))
    if trading_calendar is None:
        trading_calendar = TradingCalendar.from_config(cal_cfg)
    if trading_calendar is not None:
        ctx["trading_calendar"] = trading_calendar
    if resolver is not None:
        ctx["company_resolver"] = resolver
    if company_exposures:
        ctx["company_exposures"] = company_exposures
    if company_master_path:
        ctx["company_master"] = {r.get("company_id", "").strip() for r in read_csv(company_master_path)} - {""}
    if aliases_path:
        ctx["company_aliases"] = load_aliases(aliases_path)
    if decision_cutoff:
        tz = cfg["guardrails"]["G7_temporal_and_duplicates"]["assume_timezone_if_missing"]
        cut = parse_timestamp(decision_cutoff, tz)
        if cut is None:
            raise ValueError(f"--decision-cutoff {decision_cutoff!r} is not ISO-8601")
        ctx["decision_cutoff"] = cut
    packets, latencies, no_event = [], [], 0
    normalized_input = bool(active_profile(cfg).get("normalized_input"))
    simulation = is_simulation_run(cfg)
    for art in articles:
        aid = str(art.get("article_id")) if isinstance(art, dict) else None
        origin = art.get("news_origin") if isinstance(art, dict) and art.get("news_origin") else (
            "indirect" if aid in upstream else default_news_origin)
        ext = (extractions.get((aid, origin)) or extractions.get((aid, None))) if aid else None
        versions = {k: ext.get(k) for k in VERSION_KEYS if ext and ext.get(k) is not None}
        if ext and isinstance(ext.get("provenance"), dict):      # envelope metadata, never the model output
            versions["input_provenance"] = ext["provenance"]
        if ext and isinstance(ext.get("latency_s"), (int, float)):
            latencies.append(float(ext["latency_s"]))
        attempt = ext.get("attempt_count", 0) if ext else 0
        attempt = attempt if isinstance(attempt, int) and not isinstance(attempt, bool) and attempt >= 0 else 0
        gen = {k: ext.get(k) for k in ("done_reason", "eval_count", "num_predict") if ext and k in ext}
        ps = build_packets(art, ext.get("output") if ext else None, laya.get(aid) if aid else None, versions,
                           attempt, has_llm_output=bool(extractions_path), generation=gen,
                           news_origin=origin, upstream=upstream.get(aid) if origin == "indirect" else None,
                           normalized_input=normalized_input) if (extractions_path or laya_path) else []
        if not ps:
            no_event += 1
        packets.extend(ps)
    reports = evaluate_packets(packets, cfg, ctx, audit)
    labels = load_labels(labels_path) if labels_path else None
    metrics = {"label_free": label_free_metrics(reports, len(articles), latencies),
               "label_based": label_based_metrics(reports, labels)}
    metrics["label_free"]["articles_without_packets"] = no_event
    run_meta = {"run_id": audit.run_id, "config_version": cfg["config_version"], "config_hash": cfg["_config_hash"],
                "schema_profile": cfg["active_schema_profile"], "inputs": {
                    "articles": str(articles_path), "extractions": str(extractions_path), "laya": str(laya_path),
                    "indirect_upstream": str(indirect_upstream_path), "labels": str(labels_path)},
                "simulation_test": simulation,
                "trading_calendar": trading_calendar.source if trading_calendar else None,
                "company_resolver": resolver.source if resolver else None}
    # One unified Level-2 file. Direct and Indirect records keep news_origin and their target; the upstream
    # relevance score is metadata, never sentiment intensity or confidence.
    # A simulation testing run never writes the production file name, and marks every record.
    l2_name = "level2_input.SIMULATION_TEST_ONLY.jsonl" if simulation else "level2_input.jsonl"
    with (out / l2_name).open("w", encoding="utf-8") as fh:
        for r in reports:
            if r.enters_level2:
                fh.write(json.dumps({"packet_id": r.packet_id, "article_id": r.article_id, "news_origin": r.news_origin,
                                     "record_kind": r.record_kind, "target_type": r.target_type,
                                     "company_id": r.company_id, "canonical_company_id": r.canonical_company_id,
                                     "financial_scope": r.financial_scope, "event": r.event,
                                     "upstream": r.upstream, "decision": r.decision.value, "vector_9d": r.vector_9d,
                                     "evidence": r.evidence, "versions": r.versions,
                                     **({"simulation_test": True} if simulation else {})},
                                    ensure_ascii=False, default=str) + "\n")
    rep = write_reports(reports, metrics, out, cfg.get("reporting", {}).get("formats") or ("json", "csv", "md"),
                        run_meta)
    audit.log("reports_written", **rep)
    return {"reports": reports, "metrics": metrics, "written": rep, "run_meta": run_meta}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--articles", required=True)
    ap.add_argument("--extractions")
    ap.add_argument("--laya")
    ap.add_argument("--labels")
    ap.add_argument("--company-master")
    ap.add_argument("--aliases")
    ap.add_argument("--decision-cutoff")
    ap.add_argument("--config")
    ap.add_argument("--profile", help="override active_schema_profile")
    ap.add_argument("--indirect-upstream", help="Qwen Indirect classification (relevance_score, scope)")
    ap.add_argument("--default-news-origin", default="direct", choices=NEWS_ORIGINS)
    ap.add_argument("--trading-calendar")
    ap.add_argument("--resolver-aliases")
    ap.add_argument("--resolver-companies")
    ap.add_argument("--resolver-from-settings", action="store_true",
                    help="canonical IDs of the 15 PoC companies from config/settings.yaml")
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    try:
        resolver = None
        if a.resolver_aliases:
            resolver = CompanyResolver.from_csv(a.resolver_aliases, a.resolver_companies)
        elif a.resolver_from_settings:
            from egx_mi.config import SETTINGS
            resolver = CompanyResolver.from_settings(SETTINGS)
        res = evaluate_files(a.articles, a.extractions, a.out, a.laya, a.labels, a.company_master, a.aliases,
                             a.decision_cutoff, a.config, {"active_schema_profile": a.profile} if a.profile else None,
                             a.indirect_upstream, a.trading_calendar, resolver,
                             default_news_origin=a.default_news_origin)
    except (ConfigError, ValueError, OSError) as exc:
        log.error("%s", exc)
        return 2
    lf = res["metrics"]["label_free"]
    print(json.dumps({"decisions": lf["decisions"], "written": res["written"]}, ensure_ascii=False, indent=2))
    return 1 if res["written"]["failed"] else 0


if __name__ == "__main__":
    sys.exit(main())
