"""
Build Prediction Packets from the upstream NLP Level 1 outputs.

Upstream contracts (see docs/nlp/evaluation_layer/README.md and schemas/):
- Article record (preprocessing / Entity Layer): article_id, article_text (or title + body),
  published_at, effective_trade_date, collected_at, source, url, candidate company_ids.
- Qwen/LLM event extraction (Loop "Expected Qwen Output"): {"events": [...]} or the normalized
  {"article_id", "news_type", "events": [...]}; each event has affected_companies.
- Laya (branch feat/laya-sentiment-pipeline, docs/nlp/laya/output_schema.md): one record per
  article with sentiment_{positive,negative,neutral}_probability, predicted_sentiment,
  model_id, model_version, prompt_version, processing_status.

One packet per (article, event, affected company). An article whose extraction has no
event but has a Laya record becomes one "article_sentiment" packet. Nothing is corrected
or merged across models here: Laya and Qwen values are carried side by side.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Iterable, Optional

from egx_mi.nlp.evaluation_layer.contracts import ErrorItem, PredictionPacket


def article_text(article: dict) -> str:
    if article.get("article_text"):
        return str(article["article_text"])
    title = article.get("title") or article.get("clean_title") or article.get("headline") or ""
    body = article.get("body") or article.get("clean_body") or ""
    return f"{title}\n\n{body}".strip()


def parse_llm_output(raw: Any) -> tuple[Optional[dict], list[ErrorItem]]:
    """Accept a JSON string or an already-parsed dict. Never raises on bad model output."""
    if raw is None:
        return None, [ErrorItem("missing_model_output", "E1", "events", "no extraction output for this article",
                                "critical", True, guardrail="G1")]
    if isinstance(raw, (bytes, bytearray)):
        raw = raw.decode("utf-8", errors="replace")
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except (json.JSONDecodeError, ValueError) as exc:
            return None, [ErrorItem("invalid_model_json", "E1", None, f"model output is not valid JSON: {exc}",
                                    "critical", True, guardrail="G1")]
    if not isinstance(raw, dict):
        return None, [ErrorItem("model_output_not_object", "E1", None, "model output must be a JSON object",
                                "critical", True, guardrail="G1")]
    if "events" not in raw:
        return raw, [ErrorItem("missing_events", "E1", "events", "model output has no 'events' field",
                               "critical", True, guardrail="G1")]
    if not isinstance(raw["events"], list):
        return raw, [ErrorItem("events_not_list", "E1", "events", "'events' must be an array",
                               "critical", True, guardrail="G1")]
    return raw, []


def _pid(article_id: Any, event_index: Optional[int], company_id: Any, attempt: int) -> str:
    e = "-" if event_index is None else f"e{event_index}"
    c = "-" if company_id in (None, "") else str(company_id)
    return f"{article_id}|{e}|{c}|a{attempt}"


def build_packets(article: dict, llm_output: Any = None, laya_record: Optional[dict] = None,
                  versions: Optional[dict] = None, attempt_count: int = 0,
                  has_llm_output: bool = True, generation: Optional[dict] = None) -> list[PredictionPacket]:
    """Turn one article's upstream outputs into Prediction Packets.

    `generation` (optional) carries the extractor's run metadata, e.g. Ollama's done_reason,
    eval_count and the num_predict used. done_reason == "length" means the output hit the token
    budget: the packet gets a model_output_truncated error (G1) whether or not the JSON parses.
    """
    versions = dict(versions or {})
    if laya_record:
        for k_src, k_dst in (("model_id", "laya_model_id"), ("model_version", "laya_model_version"),
                             ("prompt_version", "laya_prompt_version")):
            if laya_record.get(k_src) is not None:
                versions.setdefault(k_dst, laya_record.get(k_src))
    art_errors: list[ErrorItem] = []
    if not isinstance(article, dict):
        article = {}
        art_errors.append(ErrorItem("invalid_input_json", "E5", None, "article record is not an object",
                                    "critical", False, guardrail="G1"))
    article_id = article.get("article_id")
    if article_id in (None, ""):
        art_errors.append(ErrorItem("missing_article_id", "E5", "article_id", "article_id is missing",
                                    "critical", False, guardrail="G1"))
        article_id = "<missing>"
    art = {
        "article_text": article_text(article),
        "published_at": article.get("published_at"),
        "available_at": article.get("collected_at") or article.get("scraped_at"),
        "effective_trade_date": article.get("effective_trade_date"),
        "source": article.get("source"),
        "url": article.get("url"),
        "content_hash": article.get("content_hash"),
        "candidate_company_ids": list(article.get("company_ids") or article.get("candidate_company_ids") or []),
    }

    if not has_llm_output:
        if laya_record is None:
            return []
        return [PredictionPacket(_pid(article_id, None, None, attempt_count), "article_sentiment", article_id,
                                 article=art, laya=laya_record, versions=versions,
                                 attempt_count=attempt_count, input_errors=art_errors)]

    parsed, out_errors = parse_llm_output(llm_output)
    gen = generation or {}
    if gen.get("done_reason") == "length":
        out_errors = out_errors + [ErrorItem(
            "model_output_truncated", "E1", None,
            f"generation stopped at the token budget (eval_count={gen.get('eval_count')}, "
            f"num_predict={gen.get('num_predict')})", "critical", True, guardrail="G1")]
        if parsed is not None and not any(e.code == "invalid_model_json" for e in out_errors):
            parsed = None      # a truncated object may parse but be incomplete: never evaluate it as complete
    news_type = parsed.get("news_type") if isinstance(parsed, dict) else None
    if isinstance(parsed, dict) and parsed.get("article_id") not in (None, "") and article_id != "<missing>" \
            and str(parsed.get("article_id")) != str(article_id):
        art_errors.append(ErrorItem("article_id_mismatch", "E5", "article_id",
                                    f"extraction article_id {parsed.get('article_id')!r} != {article_id!r}",
                                    "critical", False, guardrail="G1"))
    if out_errors:
        return [PredictionPacket(_pid(article_id, None, None, attempt_count), "event_company", article_id,
                                 article=art, news_type=news_type, laya=laya_record, versions=versions,
                                 attempt_count=attempt_count, input_errors=art_errors + out_errors)]

    events = parsed["events"]
    packets: list[PredictionPacket] = []
    if not events:
        if laya_record is not None or art_errors:
            packets.append(PredictionPacket(_pid(article_id, None, None, attempt_count), "article_sentiment",
                                            article_id, article=art, news_type=news_type, laya=laya_record,
                                            versions=versions, attempt_count=attempt_count,
                                            input_errors=list(art_errors)))
        return packets
    for i, ev in enumerate(events):
        if not isinstance(ev, dict):
            packets.append(PredictionPacket(
                _pid(article_id, i, None, attempt_count), "event_company", article_id, None, i, art, news_type,
                None, None, laya_record, versions, attempt_count,
                art_errors + [ErrorItem("event_not_object", "E1", f"events[{i}]", "event must be an object",
                                        "critical", True, guardrail="G1")]))
            continue
        companies = ev.get("affected_companies")
        if not isinstance(companies, list) or not companies:
            packets.append(PredictionPacket(_pid(article_id, i, None, attempt_count), "event_company", article_id,
                                            None, i, art, news_type, ev, None, laya_record, versions,
                                            attempt_count, list(art_errors)))
            continue
        for comp in companies:
            cid = comp.get("company_id") if isinstance(comp, dict) else None
            packets.append(PredictionPacket(_pid(article_id, i, cid, attempt_count), "event_company", article_id,
                                            cid, i, art, news_type, ev, comp if isinstance(comp, dict) else {"_raw": comp},
                                            laya_record, versions, attempt_count, list(art_errors)))
    return packets


def build_indirect_packet(article: dict, indirect_record: dict, versions: Optional[dict] = None,
                          attempt_count: int = 0) -> PredictionPacket:
    """
    One packet for the Indirect-news output of an article (frozen Phase-4 configuration:
    qwen_independent_p7 or qwen_gemma_review_p7). Expected record fields: article_id,
    relevance_score (0-5), scope (market|sector|exposure|company|none), architecture_id,
    p7_applied, review_triggered, model/prompt versions. Values are carried unchanged.
    ID: "<article_id>|indirect|a<attempt>" - never collides with Direct packets of the same article.
    """
    article = article if isinstance(article, dict) else {}
    article_id = article.get("article_id")
    errs: list[ErrorItem] = []
    if article_id in (None, ""):
        errs.append(ErrorItem("missing_article_id", "E5", "article_id", "article_id is missing",
                              "critical", False, guardrail="G1"))
        article_id = "<missing>"
    rec = indirect_record if isinstance(indirect_record, dict) else {}
    if not isinstance(indirect_record, dict):
        errs.append(ErrorItem("invalid_input_json", "E5", None, "indirect record is not an object",
                              "critical", False, guardrail="G1"))
    if rec.get("article_id") not in (None, "") and article_id != "<missing>" and str(rec["article_id"]) != str(article_id):
        errs.append(ErrorItem("article_id_mismatch", "E5", "article_id",
                              f"indirect record article_id {rec['article_id']!r} != {article_id!r}",
                              "critical", False, guardrail="G1"))
    v = dict(versions or {})
    for k in ("architecture_id", "model_name", "model_version", "prompt_version", "review_model_name",
              "review_prompt_version"):
        if rec.get(k) is not None:
            v.setdefault(k, rec[k])
    art = {
        "article_text": article_text(article), "published_at": article.get("published_at"),
        "available_at": article.get("collected_at") or article.get("scraped_at"),
        "effective_trade_date": article.get("effective_trade_date"), "source": article.get("source"),
        "url": article.get("url"), "content_hash": article.get("content_hash"),
        "candidate_company_ids": list(article.get("company_ids") or article.get("candidate_company_ids") or []),
    }
    return PredictionPacket(f"{article_id}|indirect|a{attempt_count}", "indirect_relevance", article_id,
                            article=art, news_type="indirect", versions=v, attempt_count=attempt_count,
                            input_errors=errs, indirect=rec)


def read_json_records(path: str | Path) -> list[dict]:
    """Read a JSON array or JSON Lines file. Raises ValueError on malformed input."""
    p = Path(path)
    raw = p.read_text(encoding="utf-8-sig")
    try:
        data = json.loads(raw)
        if isinstance(data, dict):
            data = data.get("records") or data.get("articles") or [data]
        if not isinstance(data, list):
            raise ValueError(f"{p}: expected a JSON array")
        return data
    except json.JSONDecodeError:
        out = []
        for n, line in enumerate(raw.splitlines(), 1):
            if line.strip():
                try:
                    out.append(json.loads(line))
                except json.JSONDecodeError as exc:
                    raise ValueError(f"{p}: malformed JSON on line {n}: {exc}") from exc
        return out


def index_by_article(records: Iterable[dict]) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for r in records:
        if isinstance(r, dict) and r.get("article_id") not in (None, ""):
            out.setdefault(str(r["article_id"]), r)
    return out
