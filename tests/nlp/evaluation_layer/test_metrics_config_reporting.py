import json

import pytest

from el_helpers import ALIASES, make_event, packets_for
from egx_mi.nlp.evaluation_layer.audit import AuditLogger, redact
from egx_mi.nlp.evaluation_layer.config import ConfigError, load_config
from egx_mi.nlp.evaluation_layer.metrics import (classification_report, expected_calibration_error,
                                                 label_based_metrics, label_free_metrics, ratio)
from egx_mi.nlp.evaluation_layer.pipeline import evaluate_packets
from egx_mi.nlp.evaluation_layer.reporting import write_reports


# ------------------------------------------------------------------ metrics (hand-calculated)
def test_ratio_zero_denominator():
    assert ratio(3, 0) is None and ratio(0, 4) == 0


def test_classification_report_by_hand():
    # pos: TP1 FP1 FN1 -> P .5 R .5 F1 .5 ; neg: TP1 FP1 FN0 -> P .5 R 1 F1 2/3 ; neu: TP0 FP0 FN1 -> P 0 R 0 F1 0
    r = classification_report(["positive", "positive", "negative", "neutral"],
                              ["positive", "negative", "negative", "positive"])
    assert r["accuracy"] == 0.5
    assert r["per_class"]["positive"]["f1"] == pytest.approx(0.5)
    assert r["per_class"]["negative"]["f1"] == pytest.approx(2 / 3)
    assert r["per_class"]["neutral"]["f1"] == 0.0
    assert r["macro_f1"] == pytest.approx((0.5 + 2 / 3 + 0) / 3)      # 0.3889


def test_classification_report_class_without_support_is_excluded():
    r = classification_report(["positive", "positive"], ["positive", "positive"])
    assert r["macro_f1"] == 1.0 and r["per_class"]["neutral"]["recall"] is None


def test_ece_by_hand():
    # bin 9: acc .5, conf .9 -> |.4| * 2/4 = .2 ; bin 2: acc 0, conf .2 -> .2 * 2/4 = .1 ; ECE = .3
    assert expected_calibration_error([0.9, 0.9, 0.2, 0.2], [True, False, False, False]) == pytest.approx(0.3)
    assert expected_calibration_error([], []) is None


def test_label_free_metrics_by_hand(cfg):
    ctx = {"now": __import__("datetime").datetime(2026, 12, 22, tzinfo=__import__("datetime").timezone.utc),
           "company_aliases": ALIASES}
    reps = evaluate_packets(packets_for() + packets_for(make_event(confidence=0.2)) + packets_for(), cfg, ctx)
    # PASS, then the low-confidence packet has the same packet_id as the first -> duplicate REJECT, then REJECT
    m = label_free_metrics(reps, n_input_articles=2, latencies_s=[1.0, 3.0])
    assert m["decisions"] == {"PASS": 1, "REVIEW": 0, "REJECT": 2}
    assert m["pass_rate"] == pytest.approx(1 / 3) and m["reject_rate"] == pytest.approx(2 / 3)
    assert m["coverage"]["article_coverage"] == 0.5  # 1 article with a PASS / 2 input articles
    assert m["latency_seconds"]["mean"] == 2.0
    assert m["correction_success_rate"] is None
    g5 = m["per_guardrail"]["G5"]
    assert g5["disabled"] == 3 and g5["evaluated"] == 0 and g5["eligible"] == 0 and g5["passed"] == 0
    assert "financial_logic_violation_rate" not in m       # no active G5 rates
    assert m["duplicate_signals"]["duplicate_article"] == 2
    assert m["coverage"]["event_coverage"] == 1.0           # one event (same key), it has a PASS packet


def test_label_free_metrics_empty():
    m = label_free_metrics([], n_input_articles=0)
    assert m["pass_rate"] is None and m["schema_validity_rate"] is None and m["confidence"] is None
    assert m["llm_laya_agreement"]["agreement_rate"] is None and m["coverage"]["event_coverage"] is None


def test_label_based_metrics(cfg):
    ctx = {"now": __import__("datetime").datetime(2026, 12, 22, tzinfo=__import__("datetime").timezone.utc),
           "company_aliases": ALIASES}
    reps = evaluate_packets(packets_for(), cfg, ctx)
    assert label_based_metrics(reps, None)["available"] is False
    lb = label_based_metrics(reps, [{"article_id": "17407", "company_id": "EGXCO_EGS38191C010",
                                     "is_relevant": True, "label": "negative", "event_type": "dividends"}])
    s = lb["all_packets"]
    assert s["company_identification_precision"] == 1.0
    assert s["sentiment"]["accuracy"] == 0.0 and s["event_type_accuracy"] == 1.0
    assert s["confidence_ece"] == pytest.approx(0.9)       # one wrong prediction at confidence .9


# ------------------------------------------------------------------ config
def test_default_config_loads():
    cfg = load_config()
    assert cfg["guardrails"]["G6_confidence"]["min_confidence"] == 0.5 and len(cfg["_config_hash"]) == 16


def test_corrupted_config(tmp_path):
    p = tmp_path / "bad.yaml"
    p.write_text("guardrails: [unclosed", encoding="utf-8")
    with pytest.raises(ConfigError):
        load_config(p)
    with pytest.raises(ConfigError):
        load_config(tmp_path / "missing.yaml")


@pytest.mark.parametrize("override", [
    {"active_schema_profile": "nope"},
    {"guardrails": {"G4_independent_signals": {"mandatory": True}}},
    {"guardrails": {"G8_monitoring": {"enabled": False}}},
    {"guardrails": {"G6_confidence": {"min_confidence": 1.5}}},
    {"guardrails": {"G6_confidence": {"min_confidence": True}}},
    {"guardrails": {"G7_temporal_and_duplicates": {"session_cutoff_local": "25:99"}}},
    {"decision": {"max_correction_attempts": -1}},
])
def test_invalid_overrides_rejected(override):
    with pytest.raises(ConfigError):
        load_config(overrides=override)


# ------------------------------------------------------------------ reporting + audit
def _reports(cfg):
    ctx = {"now": __import__("datetime").datetime(2026, 12, 22, tzinfo=__import__("datetime").timezone.utc),
           "company_aliases": ALIASES}
    reps = evaluate_packets(packets_for(), cfg, ctx)
    return reps, {"label_free": label_free_metrics(reps, 1), "label_based": label_based_metrics(reps, None)}


def test_reports_written_in_all_formats(cfg, tmp_path):
    reps, m = _reports(cfg)
    res = write_reports(reps, m, tmp_path, run_meta={"run_id": "t"})
    assert set(res["written"]) == {"json", "csv", "xlsx", "md"} and not res["failed"]
    data = json.loads((tmp_path / "evaluation_reports.json").read_text(encoding="utf-8"))
    assert data["reports"][0]["decision"] == "PASS" and data["metrics"]["label_free"]["decisions"]["PASS"] == 1
    assert "PASS" in (tmp_path / "evaluation_report.md").read_text(encoding="utf-8")


def test_report_failure_is_isolated(cfg, tmp_path, monkeypatch):
    import pandas as pd

    def boom(*a, **k):
        raise RuntimeError("disk full")
    monkeypatch.setattr(pd, "ExcelWriter", boom)
    reps, m = _reports(cfg)
    res = write_reports(reps, m, tmp_path)
    assert "xlsx" in res["failed"] and {"json", "csv", "md"} <= set(res["written"])


def test_audit_redacts_secrets_and_article_text(tmp_path):
    a = AuditLogger(tmp_path / "audit.jsonl")
    a.log("x", pg_dsn="postgresql://u:p@h/db", api_key="k", article_text="نص", nested={"PASSWORD": "p", "ok": 1})
    line = (tmp_path / "audit.jsonl").read_text(encoding="utf-8")
    assert "postgresql://" not in line and '"k"' not in line and "نص" not in line and '"ok": 1' in line
    assert redact({"token": "t"}) == {"token": "[REDACTED]"}
