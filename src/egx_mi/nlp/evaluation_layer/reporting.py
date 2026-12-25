"""
Write the Guardrail Evaluation Reports and metrics as JSON, CSV, Excel and Markdown.

All numbers come from the reports of this run; nothing is typed in by hand. A failure in one
format is recorded in the returned dict and the other formats are still written.
"""
from __future__ import annotations

import csv
import json
import logging
from pathlib import Path
from typing import Optional

from egx_mi.nlp.evaluation_layer.contracts import GuardrailEvaluationReport

log = logging.getLogger("egx_mi.nlp.evaluation_layer")

CSV_COLUMNS = ["packet_id", "article_id", "record_kind", "company_id", "canonical_company_id", "event_index",
               "event_type", "event_status", "time_horizon", "impact_scope", "evidence_match_level", "decision",
               "reason_type", "decision_reason", "enters_level2", "severity", "correctable", "attempt_count",
               "raw_confidence", "article_decision", "level2_status", "finding_types", "evidence_attribution", "G1", "G2", "G3", "G4", "G5", "G6", "G7", "G8", "g4_cross_model_agreement",
               "g4_laya_aggregation_agreement", "temporal_classification", "error_codes", "flags",
               "llm_laya_comparison", "laya_methods_agree", "laya_top2_margin", "laya_normalized_entropy",
               "input_provenance", "model_name", "model_version", "prompt_version", "processing_ms",
               "D1_sentiment_polarity", "D2_sentiment_intensity", "D3_event_type", "D4_impact_subject",
               "D5_time_horizon", "D6_confidence", "D7_positive_probability", "D8_negative_probability",
               "D9_neutral_probability"]

GUARDRAIL_DOC = [
    ("G1 Schema + scope boundary", "LLM JSON (events), Laya record, article/extraction metadata",
     "official Direct contract: required fields, enums, numeric ranges, polarity-intensity, truncation, Laya "
     "probabilities/aggregation; non-Direct records rejected (unsupported_news_scope)",
     "mandatory: errors -> REVIEW / REJECT"),
    ("G2 Company/entity grounding", "company_id, Entity Layer candidates, Company Master, resolver, aliases",
     "canonical EGXCO_<ISIN>, resolution as of publication for tickers/aliases (never guessed), candidates, "
     "master, name in article", "mandatory: REVIEW"),
    ("G3 Evidence", "evidence_text, article text", "exact / normalized pass; loose, segmented, approximate, "
     "not found -> recoverable error", "mandatory: REVIEW"),
    ("G4 Independent signals", "LLM company polarity, Laya record", "cross-model agreement where comparable; "
     "Laya aggregation agreement (reported separately)", "never blocks (flags)"),
    ("G5 Financial logic", "-", "DISABLED (deferred): not executed", "none"),
    ("G6 Confidence", "article-level LLM confidence, Laya diagnostics", "provisional threshold 0.5 on raw confidence; "
     "diagnostics informational; calibration deferred", "mandatory threshold: REVIEW"),
    ("G7 Temporal & duplicates", "published_at, effective_trade_date, trading calendar, decision cutoff",
     "routing, look-ahead, availability, session validity, duplicate article / event / event-company",
     "mandatory: temporal and duplicate errors -> REJECT"),
    ("G8 Audit", "every result", "JSON Lines audit log", "logging only"),
]


def flat_row(r: GuardrailEvaluationReport) -> dict:
    diag = r.diagnostics or {}
    laya = diag.get("laya") or {}
    by = {g.guardrail: g for g in r.results}
    g4sub = (by["G4"].details.get("subchecks") or {}) if "G4" in by else {}
    prov = (r.versions or {}).get("input_provenance")
    row = {"packet_id": r.packet_id, "article_id": r.article_id, "record_kind": r.record_kind,
           "company_id": r.company_id, "canonical_company_id": r.canonical_company_id, "event_index": r.event_index, "decision": r.decision.value,
           "reason_type": r.reason_type, "decision_reason": r.decision_reason, "enters_level2": r.enters_level2,
           "severity": r.severity, "correctable": r.correctable, "attempt_count": r.attempt_count,
           "raw_confidence": r.raw_confidence,
           "error_codes": ";".join(e.code for e in r.errors), "flags": ";".join(r.conflict_flags),
           "llm_laya_comparison": diag.get("llm_laya_comparison"),
           "laya_methods_agree": laya.get("methods_agree_recomputed"), "laya_top2_margin": laya.get("top2_margin"),
           "laya_normalized_entropy": laya.get("normalized_entropy"),
           "g4_cross_model_agreement": g4sub.get("cross_model_agreement"),
           "g4_laya_aggregation_agreement": g4sub.get("laya_aggregation_agreement"),
           "temporal_classification": by["G7"].details.get("temporal_classification") if "G7" in by else None,
           "input_provenance": prov.get("kind") if isinstance(prov, dict) else "real",
           "processing_ms": r.processing_ms}
    rel = r.article_release or {}
    row["article_decision"] = rel.get("article_decision")
    row["level2_status"] = "released" if r.enters_level2 else "held" if r.decision.value == "PASS" else "not_released"
    row["finding_types"] = ";".join(sorted({e.finding_type for e in r.errors}))
    row["evidence_attribution"] = (by["G2"].details.get("evidence_attribution") or {}).get("class") if "G2" in by else None
    for k in ("model_name", "model_version", "prompt_version"):
        row[k] = (r.versions or {}).get(k)
    for k in ("event_type", "event_status", "time_horizon", "impact_scope", "evidence_match_level"):
        row[k] = (r.event or {}).get(k)
    for g in r.results:
        row[g.guardrail] = g.status.value
    for k, v in (r.vector_9d or {}).items():
        if k in CSV_COLUMNS:
            row[k] = ";".join(v) if isinstance(v, list) else v
    return row


def _fmt(x) -> str:
    if x is None:
        return "n/a"
    if isinstance(x, float):
        return f"{x:.3f}"
    return str(x)


def _table(title, d):
    lines = ["", f"### {title}", "", "| Value | PASS | REVIEW | REJECT |", "|---|---:|---:|---:|"]
    for k, v in d.items():
        lines.append(f"| {k} | {v.get('PASS', 0)} | {v.get('REVIEW', 0)} | {v.get('REJECT', 0)} |")
    return lines


def markdown_summary(metrics: dict, run_meta: dict) -> str:
    lf = metrics["label_free"]
    lines = ["# Evaluation Layer run report (Direct-only PoC)", "",
             f"- Run id: `{run_meta.get('run_id')}`",
             f"- Config: `{run_meta.get('config_version')}` (hash `{run_meta.get('config_hash')}`), "
             f"schema profile `{run_meta.get('schema_profile')}`",
             f"- Input articles: {_fmt(lf.get('n_input_articles'))}; evaluation units: {lf['n_packets']} "
             f"({lf['packets_by_kind']}); events {lf['n_events']}; by input provenance "
             f"{lf['units_by_input_provenance']}; outside the Direct-only scope {lf['out_of_scope_units']}",
             "", "**G5 Financial Logic is DISABLED (deferred).** Financial semantic correctness (direction and "
             "intensity of sentiment) is NOT verified by this layer. G6 confidence is raw and uncalibrated "
             "(P08 deferred). Label-free results describe guardrail outcomes; they are not accuracy.", "",
             "| Decision | Count | Share |", "|---|---:|---:|"]
    for d in ("PASS", "REVIEW", "REJECT"):
        lines.append(f"| {d} | {lf['decisions'][d]} | {_fmt(lf[d.lower() + '_rate'])} |")
    lo = lf["llm_outputs"]
    ev = lf["evidence_grounding"]
    eg, pg = lf["entity_grounding"], lf["per_guardrail"]
    tv, cr = lf["company_target_validation"], lf["company_id_resolution"]
    g4s = lf["g4_subchecks"]
    ld = lf["laya_diagnostics"]

    def ne(d):
        return f"{d['evaluated']} evaluated (not evaluated: {d['not_evaluated']})"

    rows = [("JSON parse success", lo["json_parse_success_rate"],
             f"{lo['articles_with_llm_output']} articles with LLM output"),
            ("Truncation rate", lo["truncation_rate"], "same"),
            ("Schema validity (G1)", lf["schema_validity_rate"], f"{pg['G1']['evaluated']} G1-evaluated units"),
            ("Record integration success", lf["record_integration_success_rate"],
             f"{lf['n_articles_with_packets']} articles"),
            ("Company ID resolution", cr["rate"], f"{cr['attempted']} resolver attempts"),
            ("Company target validation (G2 overall)", tv["rate"], ne(tv)),
            ("Canonical company-ID format", eg["company_id_format"]["rate"],
             f"{eg['company_id_format']['evaluated']} evaluated"),
            ("Company among Entity-Layer candidates", eg["entity_layer_candidates"]["rate"],
             ne(eg["entity_layer_candidates"])),
            ("Company named in article", eg["entity_mention"]["rate"], ne(eg["entity_mention"])),
            ("Evidence grounding (G3)", ev["grounding_rate"], f"{ev['evaluated']} evaluated; levels {ev['levels']}"),
            ("G4 cross-model agreement", g4s["cross_model_agreement"]["agreement_rate"],
             f"{g4s['cross_model_agreement']['executed']} executed; not applicable "
             f"{g4s['cross_model_agreement']['not_applicable']}, not evaluated "
             f"{g4s['cross_model_agreement']['not_evaluated']}"),
            ("G4 Laya aggregation agreement", g4s["laya_aggregation_agreement"]["agreement_rate"],
             f"{g4s['laya_aggregation_agreement']['executed']} executed units; {ld['articles']} articles"),
            ("Temporal violation rate", lf["temporal_violation_rate"], f"{pg['G7']['evaluated']} G7-evaluated"),
            ("Event coverage (>= 1 PASS)", lf["coverage"]["event_coverage"], f"{lf['n_events']} events")]
    lines += ["", "| Metric | Value | Denominator |", "|---|---:|---|"]
    lines += [f"| {name} | {_fmt(val)} | {den} |" for name, val, den in rows]
    lines.append(f"| Level-2 records | {lf['level2_records']} | |")
    ar = lf["article_release"]
    lines += ["", (f"- Article decisions: {ar['article_decisions']}; Level 2 status of articles: {ar['level2_status']}; "
                   f"PASS units held by the article-level protection: {ar['held_pass_units']}"),
              (f"- Generation states: {ar['generation_states']}; articles without a metadata field: "
               f"{ar['articles_missing_metadata']}"),
              (f"- Findings by type: {lf['finding_types']}; compatibility notes (aggregated, no effect): "
               f"{sum(lf['compatibility_notes'].values())}")]
    lines += ["", "## Guardrails", "",
              "| Guardrail | Eligible | Evaluated | Passed | Failed | Not evaluated | Not applicable | Disabled |",
              "|---|---:|---:|---:|---:|---:|---:|---:|"]
    for g, v in lf["per_guardrail"].items():
        lines.append(f"| {g} | {v['eligible']} | {v['evaluated']} | {v['passed']} | {v['failed']} | "
                     f"{v['not_evaluated']} | {v['not_applicable']} | {v['disabled']} |")
    lines += ["", "| Guardrail | Inputs | Rules | Effect on decision |", "|---|---|---|---|"]
    lines += [f"| {a} | {b} | {c} | {d} |" for a, b, c, d in GUARDRAIL_DOC]
    lines += ["", "## Breakdowns"]
    for title, key in (("By record kind", "by_record_kind"), ("By company", "by_company"),
                       ("By event type", "by_event_type"), ("By event status", "by_event_status"),
                       ("By time horizon", "by_time_horizon"), ("By model version", "by_model_version"),
                       ("By input provenance (real vs simulated)", "by_input_provenance"),
                       ("By temporal classification", "by_temporal_classification")):
        lines += _table(title, lf["breakdowns"][key])
    lines += ["", "## Most common errors", ""]
    lines += [f"- `{c}`: {n}" for c, n in list(lf["error_codes"].items())[:20]] or ["- none"]
    lines += ["", "## Flags", ""] + ([f"- `{c}`: {n}" for c, n in list(lf["flags"].items())[:20]] or ["- none"])
    lb = metrics.get("label_based", {})
    lines += ["", "## Label-based metrics", ""]
    if not lb.get("available"):
        lines.append(f"Not computed: {lb.get('reason')}.")
    else:
        for sc in ("all_packets", "pass_only"):
            s_ = lb[sc]
            sent = s_.get("sentiment") or {}
            lines.append(f"- {sc}: matched {s_['n_matched_packets']}, company precision "
                         f"{_fmt(s_['company_identification_precision'])}, sentiment accuracy "
                         f"{_fmt(sent.get('accuracy'))}, macro-F1 {_fmt(sent.get('macro_f1'))}, "
                         f"event-type accuracy {_fmt(s_['event_type_accuracy'])}, ECE {_fmt(s_['confidence_ece'])}")
    lines += ["", f"Correction success and overcorrection rates: not applicable ({lf['feedback_metrics_note']}).", ""]
    return "\n".join(lines)


def write_reports(reports: list[GuardrailEvaluationReport], metrics: dict, out_dir: str | Path,
                  formats=("json", "csv", "xlsx", "md"), run_meta: Optional[dict] = None) -> dict:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    run_meta = run_meta or {}
    written, failed = {}, {}
    rows = [flat_row(r) for r in reports]

    def attempt(fmt, fn):
        try:
            written[fmt] = str(fn())
        except Exception as exc:  # one broken format must not lose the others
            failed[fmt] = f"{type(exc).__name__}: {exc}"
            log.error("report format %s failed: %s", fmt, exc)

    def _json():
        p = out / "evaluation_reports.json"
        p.write_text(json.dumps({"run": run_meta, "metrics": metrics, "reports": [r.to_dict() for r in reports]},
                                ensure_ascii=False, indent=2, default=str), encoding="utf-8")
        (out / "evaluation_metrics.json").write_text(json.dumps({"run": run_meta, "metrics": metrics},
                                                                ensure_ascii=False, indent=2, default=str),
                                                     encoding="utf-8")
        return p

    def _csv():
        p = out / "evaluation_reports.csv"
        with p.open("w", encoding="utf-8-sig", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=CSV_COLUMNS, extrasaction="ignore")
            w.writeheader()
            w.writerows(rows)
        return p

    def _xlsx():
        import pandas as pd
        p = out / "evaluation_reports.xlsx"
        errs = [{"packet_id": r.packet_id, "guardrail": e.guardrail, "code": e.code, "class": e.error_class,
                 "field": e.field, "severity": e.severity, "correctable": e.correctable, "message": e.message}
                for r in reports for e in r.errors]
        lf = metrics["label_free"]
        summary = [{"metric": k, "value": v} for k, v in lf.items() if not isinstance(v, (dict, list))]
        with pd.ExcelWriter(p) as xw:   # needs openpyxl; failure is reported, not raised
            pd.DataFrame(summary).to_excel(xw, sheet_name="summary", index=False)
            pd.DataFrame(rows, columns=CSV_COLUMNS).to_excel(xw, sheet_name="packets", index=False)
            pd.DataFrame(errs, columns=["packet_id", "guardrail", "code", "class", "field", "severity",
                                        "correctable", "message"]).to_excel(xw, sheet_name="errors", index=False)
        return p

    def _md():
        p = out / "evaluation_report.md"
        p.write_text(markdown_summary(metrics, run_meta), encoding="utf-8")
        return p

    for fmt, fn in (("json", _json), ("csv", _csv), ("xlsx", _xlsx), ("md", _md)):
        if fmt in formats:
            attempt(fmt, fn)
    return {"written": written, "failed": failed}
