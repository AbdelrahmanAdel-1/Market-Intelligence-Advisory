"""
Run the Direct-only Evaluation & Guardrail Layer on files produced by NLP Level 1.

    python -m egx_mi.nlp.evaluation_layer.run \
        --articles articles.jsonl --extractions events.jsonl [--laya final_article_sentiment.jsonl] \
        [--labels human_labels.csv] [--company-master companies.csv] [--aliases aliases.csv ...] \
        [--decision-cutoff 2026-12-01T14:30:00+02:00] [--trading-calendar sessions.csv] \
        [--official-holidays verified_holidays.csv] \
        [--resolver-aliases company_aliases.csv [--resolver-companies companies.csv] | --resolver-from-settings] \
        --out reports/run1

Inputs (JSON array or JSON Lines):
  articles     Direct Financial News: article_id, article_text | title + body, published_at,
               effective_trade_date, collected_at, source, url, content_hash, company_ids (historical metadata, not used)
  extractions  article_id, output (raw {"events": [...]} or normalized {"article_id", "events"}, string or
               object), model_name, model_version, prompt_version, architecture_id, architecture_version,
               attempt_count, latency_s, provenance, done_reason / eval_count / num_predict
               (done_reason == "length" -> truncated)
  laya         Laya final_article_sentiment.jsonl records (docs/nlp/laya/output_schema.md)
  trading-calendar  CSV of observed EGX sessions (trade_date or date column), e.g. an export of
               PostgreSQL trading_calendar; overrides config trading_calendar
  official-holidays CSV of verified EGX holidays (date column); overrides trading_calendar.official_holidays_csv.
               Weekdays without a session that are not listed stay "unverified" (never assumed holidays)
  resolver-*   company master for canonical IDs (export of companies/company_aliases, or the
               15 PoC companies in config/settings.yaml)
  aliases      G2 company-mention reference, one or more CSV files (company_mentions.py): a plain Company
               Master export (company_id, alias) and/or curated rows with verification_status, validity and
               context rules. Later files override earlier rows for the same company and alias. Required for
               company grounding: without it every company-targeted record is REVIEW
               (company_mention_not_verifiable); a file without usable aliases is refused.

Records of another news type (Indirect) are rejected by G1 (unsupported_news_scope), never converted.
Outputs in --out: evaluation_reports.{json,csv,xlsx}, evaluation_metrics.json, evaluation_report.md,
level2_input.jsonl (PASS company-targeted units and PASS article-level Laya records), audit_log.jsonl,
run_manifest.json. One run per output directory: a directory that already holds run outputs is refused unless
--overwrite is given (then the previous run's files are removed first), so audit records, reports, metrics and
Level 2 records of different runs can never be mixed. Every file carries the same run_id.
Reads files only: no database writes.
"""
from __future__ import annotations

import argparse
import csv
import json
import logging
import sys
from datetime import date
from pathlib import Path
from typing import Optional

from egx_mi.nlp.evaluation_layer.adapters import (
    build_packets,
    index_by_article,
    read_json_records,
)
from egx_mi.nlp.evaluation_layer.audit import AuditLogger
from egx_mi.nlp.evaluation_layer.company_identifiers import CompanyResolver
from egx_mi.nlp.evaluation_layer.company_mentions import MentionMatcher
from egx_mi.nlp.evaluation_layer.config import ConfigError, active_profile, load_config
from egx_mi.nlp.evaluation_layer.contracts import SCHEMA_VERSION
from egx_mi.nlp.evaluation_layer.error_analysis import _uid
from egx_mi.nlp.evaluation_layer.feedback import lineage_id
from egx_mi.nlp.evaluation_layer.guardrails import parse_timestamp
from egx_mi.nlp.evaluation_layer.metrics import label_based_metrics, label_free_metrics
from egx_mi.nlp.evaluation_layer.pipeline import evaluate_packets
from egx_mi.nlp.evaluation_layer.reporting import write_reports
from egx_mi.nlp.evaluation_layer.trading_calendar import TradingCalendar, _common_kwargs
from egx_mi.nlp.evaluation_layer.unified_feedback import (
    article_evaluation_id,
    guardrail_outputs,
)

log = logging.getLogger("egx_mi.nlp.evaluation_layer")
# Every file a run writes into its output directory (G8 run isolation).
RUN_OUTPUT_FILES = ("audit_log.jsonl", "evaluation_reports.json", "evaluation_reports.csv", "evaluation_reports.xlsx",
                    "evaluation_metrics.json", "evaluation_report.md", "level2_input.jsonl", "run_manifest.json",
                    "feedback_summary.json", "article_release.jsonl", "guardrail_results.jsonl",
                    # official external outputs (external_schemas.py)
                    "level2_approved_articles.jsonl", "level2_approved_articles.csv",
                    "nlp_level1_correction_feedback.json", "nlp_level1_correction_config.json")


class OutputDirectoryInUse(ValueError):
    """The output directory already holds the outputs of another run."""


def prepare_output_dir(out_dir, overwrite: bool = False) -> Path:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    found = [n for n in RUN_OUTPUT_FILES if (out / n).exists()]
    if found:
        if not overwrite:
            raise OutputDirectoryInUse(f"{out} already contains run outputs {found}; use a new directory per run or "
                                       "pass overwrite=True / --overwrite to replace them")
        for n in found:
            (out / n).unlink()
    return out
# Extraction provenance carried into versions (recorded only; no rule depends on a model or architecture).
VERSION_KEYS = ("model_name", "model_version", "prompt_version", "codebook_version", "architecture_id",
                "architecture_version")


def read_csv(path: str | Path) -> list[dict]:
    with Path(path).open(encoding="utf-8-sig", newline="") as fh:
        return list(csv.DictReader(fh))


def load_aliases(paths, cfg: Optional[dict] = None) -> MentionMatcher:
    """G2 alias reference (one CSV path or several) -> MentionMatcher, built once per run."""
    mm = ((cfg or {}).get("guardrails", {}).get("G2_target_grounding", {}).get("mention_matching") or {})
    kw = {}
    if mm.get("ticker_market_cues"):
        kw["cues"] = mm["ticker_market_cues"]
    if mm.get("ticker_cue_window_chars"):
        kw["cue_window"] = mm["ticker_cue_window_chars"]
    matcher = MentionMatcher.from_csv(paths, **kw)
    if not matcher.by_company:
        raise ValueError(f"alias reference {paths} contains no usable aliases: company grounding cannot run")
    return matcher


def load_holiday_dates(path: str | Path) -> set:
    """Verified official holidays: a CSV with a date column (one holiday per row)."""
    return set(TradingCalendar.from_csv(path, coverage_start=date.min, coverage_end=date.max).sessions)


def load_labels(path: str | Path) -> list[dict]:
    rows = read_csv(path) if str(path).lower().endswith(".csv") else read_json_records(path)
    for r in rows:
        v = r.get("is_relevant")
        if isinstance(v, str):
            r["is_relevant"] = {"true": True, "1": True, "yes": True, "false": False, "0": False,
                                "no": False}.get(v.strip().lower())
    return rows


def build_context(cfg: dict, *, laya_supplied: bool | None = None, trading_calendar_path=None, trading_calendar=None,
                  official_holidays_path=None, resolver=None, company_exposures=None, company_master_path=None,
                  aliases_path=None, decision_cutoff: str | None = None) -> dict:
    """Reference data of the guardrails. One implementation for the batch run and the HTTP service, so that equal
    inputs and equal reference files give equal decisions."""
    ctx: dict = {} if laya_supplied is None else {"laya_supplied": laya_supplied}
    cal_cfg = dict(cfg.get("trading_calendar") or {})
    if official_holidays_path:
        if trading_calendar is not None:
            raise ValueError("official holidays cannot be added to a calendar object passed in: build it with "
                             "holidays=... instead")
        cal_cfg["official_holidays_csv"] = str(official_holidays_path)
    holidays_source = cal_cfg.get("official_holidays_csv")
    if trading_calendar is None and trading_calendar_path:
        hol = load_holiday_dates(holidays_source) if holidays_source else set()
        trading_calendar = TradingCalendar.from_csv(trading_calendar_path, cal_cfg.get("date_column"),
                                                    **_common_kwargs(cal_cfg), holidays=hol)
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
        ctx["company_aliases"] = load_aliases(aliases_path, cfg)
    if decision_cutoff:
        tz = cfg["guardrails"]["G7_temporal_and_duplicates"]["assume_timezone_if_missing"]
        cut = parse_timestamp(decision_cutoff, tz)
        if cut is None:
            raise ValueError(f"--decision-cutoff {decision_cutoff!r} is not ISO-8601")
        ctx["decision_cutoff"] = cut
    return ctx


def level2_record(r: dict, run_id: str, correction: dict | None = None) -> dict:
    """One Level 2 input row from a report (dict form). ``correction`` is present only on an accepted Loop 1
    correction: where the row comes from and which original evaluation it replaces."""
    row = {"run_id": run_id, "packet_id": r["packet_id"], "article_id": r["article_id"],
           "record_kind": r["record_kind"], "company_id": r["company_id"],
           "canonical_company_id": r["canonical_company_id"], "event": r["event"],
           "decision": r["decision"], "vector_9d": r["vector_9d"],
           # v0.8: D6 is the article confidence; D2 is UNSIGNED, the direction is D1 only
           # (never apply the sign twice); D5 may be "unclear" (no duration).
           "confidence_scope": r["confidence_scope"], "intensity_convention": "unsigned",
           "evidence": r["evidence"], "versions": r["versions"]}
    # v1.2: an article_sentiment row (no event) states that "no event" was verified, not assumed
    row["generation_state"] = (r.get("article_release") or {}).get("generation_state")
    return {**row, "correction": correction} if correction else row


def corrected_level2_records(outcome: dict, run_id: str, initial_reports: list[dict]) -> list[dict]:
    """Level 2 rows Loop 1 makes available: units an accepted same-model correction turned into PASS, and original PASS
    units released because their article is now resolved (original prediction, no ``correction``)."""
    first = {r["packet_id"].rsplit("|a", 1)[0]: r.get("evaluation_id") for r in initial_reports}
    return [{**level2_record(c["report"], run_id), "released_after_article_resolution": {
        "lineage_id": outcome["lineage_id"], "request_id": c["request_id"]}} if c.get("held_original") else
        level2_record(c["report"], run_id, {
        "lineage_id": outcome["lineage_id"], "request_id": c["request_id"], "attempt": c["attempt"],
        "evaluation_id": c["report"].get("evaluation_id"), "original_evaluation_id": first.get(c["unit_key"])})
        for c in outcome.get("corrected_units") or []]


def write_guardrail_results(path: Path, reports: list, articles: list, extractions: dict, cfg: dict) -> None:
    """Schema 01 of the run: one line per guardrail and evaluation unit, with the evaluation_id the Feedback Repository
    and the API give the same article."""
    from egx_mi.nlp.evaluation_layer.loop1 import input_fingerprint
    first = {str(a.get("article_id")): a for a in reversed(articles) if isinstance(a, dict)}
    groups: dict = {}
    for r in reports:
        d = r.to_dict()
        dup = any(e["code"] == "duplicate_article" for e in d["errors"])
        groups.setdefault((str(r.article_id), d["evaluation_id"] if dup else None), []).append(d)
    with path.open("w", encoding="utf-8") as fh:
        for (aid, dup_id), reps in groups.items():
            eid = "ev-" + _uid(reps[0]["article_id"], dup_id) if dup_id else article_evaluation_id(
                aid, input_fingerprint(first.get(aid) or {}, extractions.get(aid) or {}, reps, cfg))
            for d in reps:
                for o in guardrail_outputs(d, cfg, eid):
                    fh.write(json.dumps(o, ensure_ascii=False, default=str) + "\n")


def write_external_outputs(out: Path, cfg: dict, articles: list, laya: dict, released: list[dict],
                           tickets: list[dict] | None) -> dict:
    """The two official external outputs of a run, always through their serializers. An output that would break its
    contract is not written and the reason is reported: never a partial or non-conforming file."""
    from .config import poc_company_reference
    from .feedback_export import feedback_packet, write_feedback
    from .level2_export import CSV_FILE, JSONL_FILE, approved_rows, write_export

    def approved(names):
        first = {str(a.get("article_id")): a for a in reversed(articles) if isinstance(a, dict)}
        rows = approved_rows(released, first, laya, names)
        write_export(rows, out)
        return {"files": [JSONL_FILE, CSV_FILE], "records": len(rows), "articles": len({r["article_id"] for r in rows})}

    def feedback(names):
        if tickets is None:
            return {"status": "not_written", "reason": "the Feedback Layer did not run (no feedback repository)"}
        packets = [feedback_packet(e, names) for e in tickets]
        return {"files": write_feedback(packets, out, cfg), "articles": len(packets),
                "findings": sum(len(p["feedback"]) for p in packets)}

    res = {}
    for name, fn in (("nlp_level2_approved_output", approved), ("nlp_level1_feedback", feedback)):
        try:
            res[name] = {"status": "written", **fn(poc_company_reference(cfg))}
        except (KeyError, ValueError) as exc:
            reason = f"missing input {exc}" if isinstance(exc, KeyError) else str(exc)
            log.error("external output %s not written: %s", name, reason)
            res[name] = {"status": "not_written", "reason": reason}
    return res


def evaluate_files(articles_path, extractions_path, out_dir, laya_path=None, labels_path=None,
                   company_master_path=None, aliases_path=None, decision_cutoff: Optional[str] = None,
                   config_path=None, overrides: Optional[dict] = None,
                   trading_calendar_path=None, resolver: Optional[CompanyResolver] = None,
                   trading_calendar: Optional[TradingCalendar] = None,
                   company_exposures: Optional[dict] = None, overwrite: bool = False,
                   run_id: Optional[str] = None, official_holidays_path=None,
                   feedback_repository_path=None, correction_queue_path=None,
                   correction_responses_path=None, correction_tickets_path=None) -> dict:
    cfg = load_config(config_path, overrides)
    out = prepare_output_dir(out_dir, overwrite)
    audit = AuditLogger(out / "audit_log.jsonl", run_id=run_id,
                        redact_keys=cfg.get("reporting", {}).get("redact_keys") or ())
    articles = read_json_records(articles_path)
    extractions: dict = {}
    for r in (read_json_records(extractions_path) if extractions_path else []):
        if isinstance(r, dict) and r.get("article_id") not in (None, ""):
            extractions.setdefault(str(r["article_id"]), r)
    laya = index_by_article(read_json_records(laya_path)) if laya_path else {}
    ctx = build_context(cfg, laya_supplied=bool(laya_path), trading_calendar_path=trading_calendar_path,
                        trading_calendar=trading_calendar, official_holidays_path=official_holidays_path,
                        resolver=resolver, company_exposures=company_exposures,
                        company_master_path=company_master_path, aliases_path=aliases_path,
                        decision_cutoff=decision_cutoff)
    trading_calendar = ctx.get("trading_calendar")
    holidays_source = official_holidays_path or (cfg.get("trading_calendar") or {}).get("official_holidays_csv")
    packets, latencies, no_event = [], [], 0
    convention = active_profile(cfg).get("input_intensity_convention", "signed")
    for art in articles:
        aid = str(art.get("article_id")) if isinstance(art, dict) else None
        ext = extractions.get(aid) if aid else None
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
                           envelope={k: v for k, v in ext.items() if k != "output"} if ext else None,
                           intensity_convention=convention) \
            if (extractions_path or laya_path) else []
        if not ps:
            no_event += 1
        packets.extend(ps)
    reports = evaluate_packets(packets, cfg, ctx, audit)
    labels = load_labels(labels_path) if labels_path else None
    metrics = {"label_free": label_free_metrics(reports, len(articles), latencies),
               "label_based": label_based_metrics(reports, labels)}
    metrics["label_free"]["articles_without_packets"] = no_event
    g7 = cfg["guardrails"]["G7_temporal_and_duplicates"]
    matcher = ctx.get("company_aliases")
    run_meta = {"run_id": audit.run_id, "config_version": cfg["config_version"], "config_hash": cfg["_config_hash"],
                "schema_version": SCHEMA_VERSION, "schema_profile": cfg["active_schema_profile"], "inputs": {
                    "articles": str(articles_path), "extractions": str(extractions_path), "laya": str(laya_path),
                    "labels": str(labels_path)},
                "decision_cutoff": ctx["decision_cutoff"].isoformat() if "decision_cutoff" in ctx else None,
                "session_cutoff_local": g7["session_cutoff_local"], "market_timezone": g7["market_timezone"],
                "trading_calendar": trading_calendar.source if trading_calendar else None,
                "official_holidays": (str(holidays_source) if trading_calendar is not None and holidays_source
                                      else None),
                "company_resolver": resolver.source if resolver else None,
                "company_master": str(company_master_path) if company_master_path else None,
                "company_alias_reference": matcher.summary() if matcher is not None else None,
                "laya_required": bool(cfg["guardrails"]["G1_schema"].get("laya_required"))}
    # Reference dependencies that were not supplied: recorded, never silently assumed.
    run_meta["missing_reference_data"] = [k for k, v in (("company_alias_reference", matcher),
                                                         ("trading_calendar", trading_calendar),
                                                         ("company_resolver", resolver),
                                                         ("company_master", company_master_path)) if v is None]
    if matcher is None and extractions_path:
        log.warning("no --aliases reference: company-targeted records cannot be grounded and will be REVIEW")
    feedback, corrected, releases, open_tickets = None, [], {}, None
    if feedback_repository_path:
        # Feedback Layer: B, D and Loop 1 on this run's reports, BEFORE Level 2 is written, so that an accepted
        # correction is delivered. Corrections without a recorded response stay pending_external and out of Level 2.
        from egx_mi.nlp.evaluation_layer.service import FeedbackService, run_loop1_batch
        try:
            svc = FeedbackService(cfg, repository_path=feedback_repository_path, queue_path=correction_queue_path,
                                  responses_path=correction_responses_path, context=ctx,
                                  tickets_path=correction_tickets_path)
            feedback = run_loop1_batch(svc, [a for a in articles if isinstance(a, dict)], extractions, laya,
                                       [r.to_dict() for r in reports], run_id=audit.run_id)
            corrected = feedback.pop("level2_records")
            releases = feedback.pop("article_releases")
            known = {str(a.get("article_id")) for a in articles if isinstance(a, dict)}
            open_tickets = [svc.tickets.get(t["ticket_id"]) for t in svc.tickets.tickets(status="PENDING")
                            if t["article_id"] in known and t["lineage_id"] == lineage_id(
                                t["article_id"], (extractions.get(t["article_id"]) or {}).get("model_name"))]
        except OSError as exc:                       # explicit; the evaluation itself is still delivered
            log.error("feedback step stopped: %s", exc)
            feedback = {"status": "storage_failed", "error": str(exc)}
        (out / "feedback_summary.json").write_text(json.dumps(feedback, ensure_ascii=False, indent=2), encoding="utf-8")
    # Level 2 receives PASS units only (REVIEW only if decision.allow_review_to_level2). Direct-only: every record is
    # a company-targeted event unit or an article-level Laya record (no company signal is fabricated for it).
    l2_name = "level2_input.jsonl"
    written_ids: set = set()                         # units (packet_id without the attempt): never two rows per unit
    n_corrected, released = 0, []
    with (out / l2_name).open("w", encoding="utf-8") as fh:
        for row in [level2_record(r.to_dict(), audit.run_id) for r in reports if r.enters_level2] + corrected:
            unit = row["packet_id"].rsplit("|a", 1)[0]
            if unit in written_ids:
                continue
            written_ids.add(unit)
            released.append(row)
            fh.write(json.dumps(row, ensure_ascii=False, default=str) + "\n")
            if row.get("correction"):
                n_corrected += 1
                audit.log("level2_corrected_release", packet_id=row["packet_id"], **row["correction"])
    # one row per article: Level 2 can tell a held or failed article from one without events
    final_release: dict = {}
    for r in reports:
        final_release.setdefault(str(r.article_id), releases.get(str(r.article_id)) or r.article_release)
    with (out / "article_release.jsonl").open("w", encoding="utf-8") as fh:
        for aid, rel in final_release.items():
            fh.write(json.dumps({"run_id": audit.run_id, "article_id": aid, **rel}, ensure_ascii=False) + "\n")
    write_guardrail_results(out / "guardrail_results.jsonl", reports, articles, extractions, cfg)
    external = write_external_outputs(out, cfg, articles, laya, released, open_tickets)
    rep = write_reports(reports, metrics, out, cfg.get("reporting", {}).get("formats") or ("json", "csv", "md"),
                        run_meta)
    audit.log("reports_written", **rep)
    manifest = {**run_meta, "files": sorted(n for n in RUN_OUTPUT_FILES if (out / n).exists()) + ["run_manifest.json"],
                "level2_file": l2_name, "level2_records": len(written_ids),
                "external_outputs": external, "level2_corrected_records": n_corrected, "n_reports": len(reports),
                "decisions": metrics["label_free"]["decisions"]}
    (out / "run_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2, default=str),
                                           encoding="utf-8")
    return {"reports": reports, "metrics": metrics, "written": rep, "run_meta": run_meta, "manifest": manifest,
            "feedback": feedback}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--articles", required=True)
    ap.add_argument("--extractions")
    ap.add_argument("--laya")
    ap.add_argument("--labels")
    ap.add_argument("--company-master")
    ap.add_argument("--aliases", action="append", help="G2 alias reference CSV (repeatable)")
    ap.add_argument("--decision-cutoff")
    ap.add_argument("--config")
    ap.add_argument("--profile", help="override active_schema_profile")
    ap.add_argument("--trading-calendar")
    ap.add_argument("--official-holidays", help="CSV of verified EGX holidays (date column)")
    ap.add_argument("--resolver-aliases")
    ap.add_argument("--resolver-companies")
    ap.add_argument("--resolver-from-settings", action="store_true",
                    help="canonical IDs of the 15 PoC companies from config/settings.yaml")
    ap.add_argument("--out", required=True, help="output directory; one run per directory")
    ap.add_argument("--overwrite", action="store_true", help="replace the outputs of a previous run in --out")
    ap.add_argument("--feedback-repository", help="Feedback Repository JSONL: run Error Analysis, routing and Loop 1")
    ap.add_argument("--correction-queue", help="JSONL queue of Loop 1 requests for the model owner (no inference here)")
    ap.add_argument("--correction-tickets", help="JSONL store of the tickets for NLP Level 1, article text included "
                                                   "(default: <feedback repository>.tickets.jsonl)")
    ap.add_argument("--correction-responses", help="JSONL of genuine correction responses recorded by the model owner")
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
                             a.trading_calendar, resolver, overwrite=a.overwrite,
                             official_holidays_path=a.official_holidays,
                             feedback_repository_path=a.feedback_repository, correction_queue_path=a.correction_queue,
                             correction_responses_path=a.correction_responses,
                             correction_tickets_path=a.correction_tickets)
    except (ConfigError, ValueError, OSError) as exc:
        log.error("%s", exc)
        return 2
    lf = res["metrics"]["label_free"]
    print(json.dumps({"decisions": lf["decisions"], "written": res["written"],
                      "external_outputs": res["manifest"]["external_outputs"]}, ensure_ascii=False, indent=2))
    return 1 if res["written"]["failed"] or (res["feedback"] or {}).get("status") == "storage_failed" else 0


if __name__ == "__main__":
    sys.exit(main())
