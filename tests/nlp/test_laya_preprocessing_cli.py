import json
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "nlp" / "run_laya_preprocessing.py"


def record(article_id=1):
    return {
        "article_id": article_id,
        "published_at": "2022-02-01T00:00:00+00:00",
        "effective_trade_date": "2022-02-01",
        "clean_title": "عنوان",
        "clean_body": "خبر مالي مهم. جملة ثانية.",
        "company_ids": ["EGXCO_X"],
    }


def run_cli(*args):
    return subprocess.run([sys.executable, str(SCRIPT), "--tokenizer", "proxy", *map(str, args)], cwd=ROOT, capture_output=True, text=True)


def test_help_and_default_arguments():
    result = subprocess.run([sys.executable, str(SCRIPT), "--help"], cwd=ROOT, capture_output=True, text=True)
    assert result.returncode == 0
    assert "--sample-size" in result.stdout


def test_custom_paths_sample_and_outputs(tmp_path):
    input_path = tmp_path / "input.json"
    output_dir = tmp_path / "out"
    input_path.write_text(json.dumps([record(1), record(2)], ensure_ascii=False), encoding="utf-8")
    result = run_cli("--input", input_path, "--output-dir", output_dir, "--sample-size", 1)
    assert result.returncode == 0, result.stderr
    articles = (output_dir / "laya_processed_articles.jsonl").read_text(encoding="utf-8").splitlines()
    chunks = (output_dir / "laya_chunks.jsonl").read_text(encoding="utf-8").splitlines()
    report = json.loads((output_dir / "laya_processing_report.json").read_text(encoding="utf-8"))
    assert len(articles) == 1
    assert chunks
    assert report["processed_records"] == 1
    assert report["tokenizer_type"] == "proxy"
    assert report["token_counts_are_actual_laya_tokens"] is False


def test_article_filter_and_missing_input(tmp_path):
    input_path = tmp_path / "input.json"
    input_path.write_text(json.dumps([record(10)], ensure_ascii=False), encoding="utf-8")
    output_dir = tmp_path / "out"
    result = run_cli("--input", input_path, "--output-dir", output_dir, "--article-id", 10)
    assert result.returncode == 0
    missing = run_cli("--input", tmp_path / "missing.json", "--output-dir", output_dir)
    assert missing.returncode != 0
    assert "not found" in missing.stderr


def test_invalid_records_are_reported(tmp_path):
    input_path = tmp_path / "input.json"
    input_path.write_text(json.dumps([record(1), {"article_id": 2}], ensure_ascii=False), encoding="utf-8")
    output_dir = tmp_path / "out"
    result = run_cli("--input", input_path, "--output-dir", output_dir)
    assert result.returncode == 0
    report = json.loads((output_dir / "laya_processing_report.json").read_text(encoding="utf-8"))
    assert report["total_records"] == 2
    assert report["invalid_records"] == 1
