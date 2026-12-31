#!/usr/bin/env python3
"""Run Laya Stage 1 loading, preprocessing, and lossless chunking."""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from egx_mi.nlp.laya.chunking import chunk_article
from egx_mi.nlp.laya.loader import ArticleRecord, ValidationReport, load_json_articles


class WhitespaceTokenizer:
    def encode(self, text: str) -> list[str]:
        return text.split()


class LayaTokenizer:
    def __init__(self, tokenizer: Any):
        self._tokenizer = tokenizer

        if not hasattr(tokenizer, "backend_tokenizer"):
            raise RuntimeError(
                "Laya tokenizer does not expose backend_tokenizer"
            )

        self._backend = tokenizer.backend_tokenizer

    def encode(self, text: str) -> list[int]:
        return self._backend.encode(
            text,
            add_special_tokens=False
        ).ids


@dataclass(frozen=True)
class TokenizerInfo:
    tokenizer: Any
    identity: str
    tokenizer_type: str
    version: str | None
    warning: str | None = None


def _cached_laya_tokenizer(model: str) -> TokenizerInfo | None:
    """Load the exact cached tokenizer files used by the Laya model snapshot."""
    cache = Path.home() / ".cache" / "huggingface" / "hub" / f"models--{model.replace('/', '--')}" / "snapshots"
    snapshots = sorted((path for path in cache.glob("*") if (path / "tokenizer" / "tokenizer.json").exists()), reverse=True)
    if not snapshots:
        return None
    try:
        from transformers import AutoTokenizer

        tokenizer_dir = snapshots[0] / "tokenizer"
        tokenizer = AutoTokenizer.from_pretrained(tokenizer_dir, local_files_only=True)
        transformers_version = None
        try:
            import transformers

            transformers_version = getattr(transformers, "__version__", None)
        except Exception:
            pass
        identity = f"{model} tokenizer snapshot {snapshots[0].name}"
        return TokenizerInfo(LayaTokenizer(tokenizer), identity, "laya", transformers_version)
    except Exception:
        return None


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, help="Input JSON/JSONL path (defaults to laya.yaml)")
    parser.add_argument("--output-dir", type=Path, help="Output directory (defaults to laya.yaml)")
    parser.add_argument("--article-id", help="Process and display one article ID")
    parser.add_argument("--sample-size", type=int, help="Process only the first N valid records")
    parser.add_argument("--show-chunks", action="store_true", help="Display chunk details")
    parser.add_argument("--max-display-chars", type=int, default=500, help="Maximum displayed characters per chunk")
    parser.add_argument("--tokenizer", choices=("auto", "proxy", "laya"), default="auto", help="Tokenizer mode; auto prefers the actual Laya tokenizer")
    return parser


def _config() -> dict[str, Any]:
    try:
        import yaml
    except ImportError as exc:
        raise RuntimeError("PyYAML is required to read config/nlp/laya.yaml") from exc
    path = ROOT / "config" / "nlp" / "laya.yaml"
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def _tokenizer(mode: str, config: dict[str, Any]) -> TokenizerInfo:
    if mode == "proxy":
        return TokenizerInfo(WhitespaceTokenizer(), "whitespace-split", "proxy", None)
    try:
        import importlib

        laya = importlib.import_module("laya")

        model = config["model"]["identifier"]
        device = config["model"].get("device", "auto")
        if device == "auto":
            device = "cuda"
        agent = laya.load(model, device=device)
        version = getattr(laya, "__version__", None)
        return TokenizerInfo(LayaTokenizer(agent.tok), f"{model} agent.tok", "laya", version)
    except Exception as exc:
        message = f"Laya runtime unavailable: {type(exc).__name__}: {exc}"
        cached = _cached_laya_tokenizer(config["model"]["identifier"])
        if cached is not None:
            return TokenizerInfo(cached.tokenizer, cached.identity, cached.tokenizer_type, cached.version, message)
        if mode == "laya":
            raise RuntimeError(message) from exc
        return TokenizerInfo(WhitespaceTokenizer(), "whitespace-split", "proxy", None, message)


def _article_json(article: ArticleRecord) -> dict[str, Any]:
    return {
        "article_id": article.article_id,
        "metadata": article.metadata,
        "original_title": article.original_title,
        "original_body": article.original_body,
        "preprocessed_title": article.title,
        "preprocessed_body": article.body,
        "validation_status": "valid",
    }


def _write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    path.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows), encoding="utf-8")


def run(args: argparse.Namespace) -> int:
    config = _config()
    input_path = args.input or Path(config["input"]["path"])
    output_dir = args.output_dir or Path(config["output"]["directory"])
    input_path = input_path if input_path.is_absolute() else ROOT / input_path
    output_dir = output_dir if output_dir.is_absolute() else ROOT / output_dir
    if not input_path.exists():
        print(f"Input dataset not found: {input_path}", file=sys.stderr)
        return 2
    try:
        articles, validation = load_json_articles(input_path)
        tokenizer_info = _tokenizer(args.tokenizer, config)
    except (ValueError, RuntimeError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    if args.article_id is not None:
        articles = [article for article in articles if str(article.article_id) == args.article_id]
        if not articles:
            print(f"No valid article found for --article-id {args.article_id}", file=sys.stderr)
            return 2
    if args.sample_size is not None:
        if args.sample_size < 0:
            print("--sample-size must be non-negative", file=sys.stderr)
            return 2
        articles = articles[: args.sample_size]
    chunk_config = config["chunking"]
    chunks: list[dict[str, Any]] = []
    processed: list[dict[str, Any]] = []
    failures: list[dict[str, Any]] = []
    article_chunk_map: dict[Any, list[Any]] = {}
    for article in articles:
        try:
            article_chunks = chunk_article(
                article.article_id,
                article.title,
                article.body,
                tokenizer_info.tokenizer,
                target_tokens=int(chunk_config["target_tokens"]),
                max_tokens=int(chunk_config["max_tokens"]),
                overlap_tokens=int(chunk_config["overlap_tokens"]),
                min_preferred_tokens=int(chunk_config.get("min_preferred_tokens", 100)),
            )
            reconstructed = "".join(chunk.chunk_text for chunk in article_chunks)
            reconstruction_ok = reconstructed == article.text
            if not reconstruction_ok:
                raise ValueError("lossless reconstruction mismatch")
            processed.append(_article_json(article))
            if args.show_chunks:
                article_chunk_map[article.article_id] = article_chunks
            chunks.extend({
                "article_id": chunk.article_id,
                "chunk_index": chunk.chunk_index,
                "chunk_text": chunk.chunk_text,
                "token_count": chunk.token_count,
                "is_title_included": chunk.is_title_included,
            } for chunk in article_chunks)
        except Exception as exc:
            failures.append({"article_id": article.article_id, "error": str(exc)})
    output_dir.mkdir(parents=True, exist_ok=True)
    _write_jsonl(output_dir / "laya_processed_articles.jsonl", processed)
    _write_jsonl(output_dir / "laya_chunks.jsonl", chunks)
    counts = [row["token_count"] for row in chunks]
    short_count = sum(count < int(chunk_config.get("min_preferred_tokens", 100)) for count in counts)
    report = {
        "input_file": str(input_path),
        "processing_timestamp": datetime.now(timezone.utc).isoformat(),
        "total_records": validation.total_records,
        "valid_records": validation.valid_records,
        "invalid_records": validation.invalid_records,
        "duplicate_ids": validation.duplicate_ids,
        "validation_issues": [
            {"record_index": issue.record_index, "article_id": issue.article_id, "reasons": list(issue.reasons)}
            for issue in validation.issues
        ],
        "processed_records": len(processed),
        "total_chunks": len(chunks),
        "average_chunks_per_article": len(chunks) / len(processed) if processed else 0,
        "average_chunk_token_count": sum(counts) / len(counts) if counts else 0,
        "maximum_chunk_token_count": max(counts, default=0),
        "minimum_chunk_token_count": min(counts, default=0),
        "chunks_exceeding_configured_limit": sum(count > int(chunk_config["max_tokens"]) for count in counts),
        "articles_failing_reconstruction": failures,
        "short_chunks_below_preferred_size": short_count,
        "short_chunk_percentage": (short_count / len(counts) * 100) if counts else 0,
        "tokenizer_identity": tokenizer_info.identity,
        "tokenizer_type": tokenizer_info.tokenizer_type,
        "tokenizer_version": tokenizer_info.version,
        "token_counts_are_actual_laya_tokens": tokenizer_info.tokenizer_type == "laya",
        "tokenizer_warning": tokenizer_info.warning,
    }
    (output_dir / "laya_processing_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({key: report[key] for key in ("input_file", "total_records", "valid_records", "invalid_records", "total_chunks", "maximum_chunk_token_count", "short_chunks_below_preferred_size", "tokenizer_type", "tokenizer_identity")}, ensure_ascii=False, indent=2))
    if tokenizer_info.warning:
        print(f"WARNING: {tokenizer_info.warning}", file=sys.stderr)
    if args.show_chunks:
        for article in articles:
            print(f"\nArticle {article.article_id} | published_at={article.metadata.get('published_at')} | effective_trade_date={article.metadata.get('effective_trade_date')}")
            print(f"Original title: {article.original_title}\nPreprocessed title: {article.title}")
            for chunk in article_chunk_map.get(article.article_id, []):
                text = chunk.chunk_text[: args.max_display_chars]
                suffix = "…" if len(chunk.chunk_text) > args.max_display_chars else ""
                print(f"Chunk {chunk.chunk_index}: tokens={chunk.token_count}, title_included={chunk.is_title_included}\n{text}{suffix}")
            print("Reconstruction: PASS" if article.article_id in article_chunk_map else "Reconstruction: FAIL")
    return 2 if failures or report["chunks_exceeding_configured_limit"] else 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    raise SystemExit(run(_parser().parse_args()))
