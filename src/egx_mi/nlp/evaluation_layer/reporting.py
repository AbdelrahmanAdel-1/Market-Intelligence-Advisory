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

CSV_COLUMNS = ["packet_id", "article_id", "company_id", "event_index", "record_kind", "decision", "reason_type",
               "decision_reason", "enters_level2", "severity", "correctable", "attempt_count", "raw_confidence",
               "G1", "G2", "G3", "G4", "G5", "G6", "G7", "G8", "error_codes", "flags",
               "D1_sentiment_polarity", "D2_sentiment_intensity", "D3_event_type", "D4_impact_subject",
               "D5_time_horizon", "D6_confidence", "D7_positive_probability", "D8_negative_probability",
               "D9_neutral_probability"]


def flat_row(r: GuardrailEvaluationReport) -> dict:
    row = {"packet_id": r.packet_id, "article_id": r.article_id, "company_id": r.company_id,
           "event_index": r.event_index, "record_kind": r.record_kind, "decision": r.decision.value,
           "reason_type": r.reason_type, "decision_reason": r.decision_reason, "enters_level2": r.enters_level2,
           "severity": r.severity, "correctable": r.correctable, "attempt_count": r.attempt_count,
           "raw_confidence": r.raw_confidence,
           "error_codes": ";".join(e.code for e in r.errors), "flags": ";".join(r.conflict_flags)}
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


def markdown_summary(metrics: dict, run_meta: dict) -> str:
    lf = metrics["label_free"]
    lines = ["# Evaluation Layer run report", "",
             f"- Run id: `{run_meta.get('run_id')}`",
             f"- Config: `{run_meta.get('config_version')}` (hash `{run_meta.get('config_hash')}`), "
             f"schema profile `{run_meta.get('schema_profile')}`",
             f"- Input articles: {_fmt(lf.get('n_input_articles'))}; packets evaluated: {lf['n_packets']}",
             "", "Label-free results describe guardrail outcomes. They are not verified accuracy.", "",
             "| Decision | Count | Share |", "|---|---:|---:|"]
    for d in ("PASS", "REVIEW", "REJECT"):
        lines.append(f"| {d} | {lf['decisions'][d]} | {_fmt(lf[d.lower() + '_rate'])} |")
    lines += ["", "| Metric | Value |", "|---|---:|"]
    for k in ("output_validity_rate", "article_coverage", "evidence_grounding_rate",
              "financial_logic_violation_rate", "laya_qwen_direction_agreement_rate",
              "laya_qwen_opposite_direction_rate", "level2_records"):
        lines.append(f"| {k} | {_fmt(lf.get(k))} |")
    lines += ["", "## Guardrails", "", "| Guardrail | Evaluated | Failure rate | Statuses |", "|---|---:|---:|---|"]
    for g, v in lf["per_guardrail"].items():
        st = ", ".join(f"{k}={c}" for k, c in sorted(v["counts"].items(), key=lambda kv: str(kv[0])))
        lines.append(f"| {g} | {v['evaluated']} | {_fmt(v['failure_rate'])} | {st} |")
    lines += ["", "## Most common errors", ""]
    lines += [f"- `{c}`: {n}" for c, n in list(lf["error_codes"].items())[:15]] or ["- none"]
    lb = metrics.get("label_based", {})
    lines += ["", "## Label-based metrics", ""]
    if not lb.get("available"):
        lines.append(f"Not computed: {lb.get('reason')}.")
    else:
        for scope in ("all_packets", "pass_only"):
            s = lb[scope]
            sent = s.get("sentiment") or {}
            lines.append(f"- {scope}: matched {s['n_matched_packets']}, company precision "
                         f"{_fmt(s['company_identification_precision'])}, sentiment accuracy "
                         f"{_fmt(sent.get('accuracy'))}, macro-F1 {_fmt(sent.get('macro_f1'))}, "
                         f"event-type accuracy {_fmt(s['event_type_accuracy'])}, ECE {_fmt(s['confidence_ece'])}")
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
