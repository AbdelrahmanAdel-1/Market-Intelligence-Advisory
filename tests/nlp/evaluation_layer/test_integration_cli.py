"""File-to-file integration: upstream JSONL -> adapters -> guardrails -> decisions -> reports."""
import csv
import json

from el_helpers import CID, EVIDENCE, TEXT, make_event, make_laya
from egx_mi.nlp.evaluation_layer.run import evaluate_files, main


def write_jsonl(path, rows):
    path.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n", encoding="utf-8")


def fixture_files(tmp_path):
    arts = [
        {"article_id": "A1", "article_text": TEXT, "published_at": "2021-09-01T10:00:00+02:00",
         "effective_trade_date": "2021-09-01", "company_ids": [CID]},
        {"article_id": "A2", "article_text": TEXT, "published_at": "2021-09-01T16:00:00+02:00",
         "effective_trade_date": "2021-09-01", "company_ids": [CID]},          # look-ahead -> REJECT
        {"article_id": "A3", "article_text": TEXT, "published_at": "2021-09-02T10:00:00+02:00",
         "effective_trade_date": "2021-09-02", "company_ids": [CID]},          # bad JSON -> REVIEW
        {"article_id": "A4", "article_text": "خبر عام بلا شركات", "published_at": "2021-09-02T10:00:00+02:00",
         "effective_trade_date": "2021-09-02", "company_ids": []},             # no event, Laya only
    ]
    ok = {"events": [make_event()]}
    exts = [
        {"article_id": "A1", "output": json.dumps(ok, ensure_ascii=False), "model_name": "qwen", "latency_s": 2.0},
        {"article_id": "A2", "output": ok, "model_name": "qwen", "latency_s": 4.0},
        {"article_id": "A3", "output": '{"events": [', "model_name": "qwen"},
        {"article_id": "A4", "output": {"events": []}, "model_name": "qwen"},
    ]
    laya = [make_laya(article_id=a) for a in ("A1", "A2", "A3", "A4")]
    write_jsonl(tmp_path / "articles.jsonl", arts)
    write_jsonl(tmp_path / "ext.jsonl", exts)
    write_jsonl(tmp_path / "laya.jsonl", laya)
    with (tmp_path / "aliases.csv").open("w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["company_id", "alias"])
        w.writerow([CID, "ابوقير للاسمدة"])
    return tmp_path


def test_end_to_end_files(tmp_path):
    d = fixture_files(tmp_path)
    res = evaluate_files(d / "articles.jsonl", d / "ext.jsonl", d / "out", laya_path=d / "laya.jsonl",
                         aliases_path=d / "aliases.csv")
    by = {r.article_id: r for r in res["reports"]}
    assert by["A1"].decision.value == "PASS" and EVIDENCE in by["A1"].evidence[0]
    assert by["A2"].decision.value == "REJECT" and by["A2"].reason_type == "invalid_data"
    assert by["A3"].decision.value == "REVIEW"
    assert by["A4"].record_kind == "article_sentiment" and by["A4"].decision.value == "PASS"
    lf = res["metrics"]["label_free"]
    assert lf["decisions"] == {"PASS": 2, "REVIEW": 1, "REJECT": 1} and lf["n_input_articles"] == 4
    assert lf["latency_seconds"]["mean"] == 3.0
    out = d / "out"
    for f in ("evaluation_reports.json", "evaluation_reports.csv", "evaluation_reports.xlsx",
              "evaluation_report.md", "evaluation_metrics.json", "level2_input.jsonl", "audit_log.jsonl"):
        assert (out / f).exists(), f
    level2 = [json.loads(x) for x in (out / "level2_input.jsonl").read_text(encoding="utf-8").splitlines()]
    assert {r["article_id"] for r in level2} == {"A1", "A4"}          # REVIEW/REJECT never enter Level 2
    audit = [json.loads(x) for x in (out / "audit_log.jsonl").read_text(encoding="utf-8").splitlines()]
    assert [e["event"] for e in audit][0] == "run_start" and sum(e["event"] == "packet_evaluated" for e in audit) == 4
    assert TEXT not in (out / "audit_log.jsonl").read_text(encoding="utf-8")


def test_cli_exit_codes(tmp_path, capsys):
    d = fixture_files(tmp_path)
    assert main(["--articles", str(d / "articles.jsonl"), "--extractions", str(d / "ext.jsonl"),
                 "--laya", str(d / "laya.jsonl"), "--out", str(d / "cli")]) == 0
    bad = d / "bad.yaml"
    bad.write_text("::: not yaml [", encoding="utf-8")
    assert main(["--articles", str(d / "articles.jsonl"), "--config", str(bad), "--out", str(d / "x")]) == 2
    (d / "broken.jsonl").write_text('{"article_id": "1"}\n{broken', encoding="utf-8")
    assert main(["--articles", str(d / "broken.jsonl"), "--out", str(d / "y")]) == 2


def test_laya_only_mode(tmp_path):
    d = fixture_files(tmp_path)
    res = evaluate_files(d / "articles.jsonl", None, d / "lo", laya_path=d / "laya.jsonl")
    assert {r.record_kind for r in res["reports"]} == {"article_sentiment"} and len(res["reports"]) == 4
