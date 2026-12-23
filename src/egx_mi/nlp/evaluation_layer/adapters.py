"""
Record Integration: build Prediction Packets (the evaluation units) from NLP Level 1 outputs.

Upstream contracts (docs/nlp/evaluation_layer/README.md and schemas/):
- Article record (preprocessing / Entity Layer): article_id, article_text (or title + body),
  published_at, effective_trade_date, collected_at, source, url, candidate company_ids.
- Raw LLM output (Loop "Expected Output from the LLM" 2.1): {"events": [...]} - events is the SOLE
  top-level field. Each event: event_type, event_status, evidence_text, time_horizon, confidence,
  affected_companies[{company_id, sentiment_polarity, sentiment_intensity}].
- Normalized output (2.2): Python adds article_id (string), news_type and, for Direct news,
  impact_scope = firm_level on every event. An empty events array stays in the record.
- Laya (branch feat/laya-sentiment-pipeline, docs/nlp/laya/output_schema.md): one record per article.
- Indirect upstream (Qwen classification): article_id, relevance_score (0-5), scope, provenance.

news_origin is assigned HERE, deterministically, from the pipeline that produced the record. Values a
model writes into its output (article_id, news_type, news_origin) are ignored and flagged; they never
overwrite the metadata. Packets: one per (event, affected company); for Indirect news an event without
companies becomes one scope-level packet; an article without events but with Laya becomes one
article_sentiment packet. Nothing is corrected or merged across models.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Iterable, Optional

from egx_mi.nlp.evaluation_layer.contracts import ErrorItem, PredictionPacket
from egx_mi.nlp.evaluation_layer.evidence import normalize_orthographic

NEWS_ORIGINS = ("direct", "indirect")
# Validated: relevance_score, scope (the approved normalized upstream contract). Everything else is provenance,
# carried unchanged and never required: no specific classifier architecture, model or post-rule is assumed.
UPSTREAM_KEYS = ("relevance_score", "scope", "raw_scope", "architecture_id", "architecture_version", "p7_applied",
                 "review_triggered", "model_name", "model_version", "prompt_version", "classifier_version",
                 "review_model_name", "review_prompt_version", "source", "provenance")


def article_text(article: dict) -> str:
    if article.get("article_text"):
        return str(article["article_text"])
    title = article.get("title") or article.get("clean_title") or article.get("headline") or ""
    body = article.get("body") or article.get("clean_body") or ""
    return f"{title}\n\n{body}".strip()


def _g1(code, field, msg, severity="critical", correctable=True, cls="E1") -> ErrorItem:
    return ErrorItem(code, cls, field, msg, severity, correctable, guardrail="G1")


def parse_llm_output(raw: Any) -> tuple[Optional[dict], list[ErrorItem]]:
    """Accept a JSON string or an already-parsed dict. Never raises on bad model output."""
    if raw is None:
        return None, [_g1("missing_model_output", "events", "no extraction output for this article")]
    if isinstance(raw, (bytes, bytearray)):
        raw = raw.decode("utf-8", errors="replace")
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except (json.JSONDecodeError, ValueError) as exc:
            return None, [_g1("invalid_model_json", None, f"model output is not valid JSON: {exc}")]
    if not isinstance(raw, dict):
        return None, [_g1("model_output_not_object", None, "model output must be a JSON object")]
    if "events" not in raw:
        return raw, [_g1("missing_events", "events", "model output has no 'events' field")]
    if not isinstance(raw["events"], list):
        return raw, [_g1("events_not_list", "events", "'events' must be an array")]
    return raw, []


def _pid(article_id: Any, origin: Any, event_index: Optional[int], target: Any, attempt: int) -> str:
    e = "-" if event_index is None else f"e{event_index}"
    t = "-" if target in (None, "") else str(target)
    return f"{article_id}|{origin or 'unknown'}|{e}|{t}|a{attempt}"


def _event_key(ev: dict) -> tuple:
    """Identity of an event inside one article. Two entries with the same type, status and evidence but
    different affected companies are distinct (one event per company split) and are not duplicates."""
    evid = ev.get("evidence_text")
    comps = ev.get("affected_companies")
    cids = tuple(sorted(str(c.get("company_id")) for c in comps if isinstance(c, dict))) \
        if isinstance(comps, list) else None
    return (ev.get("event_type"), ev.get("event_status"),
            normalize_orthographic(evid) if isinstance(evid, str) else None, cids)


def normalize_event(ev: dict, origin: Optional[str], normalized_input: bool = False) -> dict:
    """Python normalization (Loop 2.2): copy the LLM fields unchanged and add impact_scope for Direct news.
    The official contract defines impact_scope only as firm_level for Direct news; Indirect events keep
    the upstream scope in the record envelope instead (no invented impact_scope value)."""
    out = {k: v for k, v in ev.items()}
    if origin == "direct" and not normalized_input:    # a normalized record keeps its impact_scope (G1 checks it)
        out["impact_scope"] = "firm_level"
    return out


def build_packets(article: dict, llm_output: Any = None, laya_record: Optional[dict] = None,
                  versions: Optional[dict] = None, attempt_count: int = 0,
                  has_llm_output: bool = True, generation: Optional[dict] = None,
                  news_origin: Optional[str] = "direct", upstream: Optional[dict] = None,
                  normalized_input: bool = False) -> list[PredictionPacket]:
    """Record Integration for one article.

    news_origin: "direct" | "indirect", assigned by the calling pipeline (None = unknown -> G1 error).
    upstream: Indirect-news classification record (relevance_score, scope, provenance), kept unchanged.
    normalized_input: the output is the normalized unified record {article_id, news_type, events} of a
        testing profile (not the raw contract): its header is kept for G1 and impact_scope is not reassigned.
    generation: extractor run metadata, e.g. Ollama done_reason / eval_count / num_predict.
    done_reason == "length" means the output hit the token budget: model_output_truncated (G1).
    """
    versions = dict(versions or {})
    if laya_record:
        for k_src, k_dst in (("model_id", "laya_model_id"), ("model_version", "laya_model_version"),
                             ("prompt_version", "laya_prompt_version")):
            if laya_record.get(k_src) is not None:
                versions.setdefault(k_dst, laya_record.get(k_src))
    up = None
    if upstream is not None:
        up = {k: upstream.get(k) for k in UPSTREAM_KEYS if isinstance(upstream, dict) and k in upstream}
        for k in ("model_name", "model_version", "prompt_version", "classifier_version", "architecture_id",
                  "architecture_version"):
            if up.get(k) is not None:
                versions.setdefault(f"upstream_{k}", up[k])
    art_errors: list[ErrorItem] = []
    if not isinstance(article, dict):
        article = {}
        art_errors.append(_g1("invalid_input_json", None, "article record is not an object", correctable=False,
                              cls="E5"))
    article_id = article.get("article_id")
    if article_id in (None, ""):
        art_errors.append(_g1("missing_article_id", "article_id", "article_id is missing", correctable=False,
                              cls="E5"))
        article_id = "<missing>"
    origin = news_origin
    if upstream is not None and not isinstance(upstream, dict):
        art_errors.append(_g1("invalid_upstream_record", "upstream", "Indirect classification record is not an object",
                              correctable=False, cls="E5"))
    if isinstance(upstream, dict) and upstream.get("article_id") not in (None, "") and article_id != "<missing>" \
            and str(upstream["article_id"]) != str(article_id):
        art_errors.append(_g1("article_id_mismatch", "article_id",
                              f"upstream article_id {upstream['article_id']!r} != {article_id!r}", correctable=False,
                              cls="E5"))
    art = {
        "article_text": article_text(article),
        "title": article.get("title") or article.get("clean_title") or article.get("headline"),
        "published_at": article.get("published_at"),
        "available_at": article.get("collected_at") or article.get("scraped_at"),
        "effective_trade_date": article.get("effective_trade_date"),
        "source": article.get("source"),
        "url": article.get("url"),
        "content_hash": article.get("content_hash"),
        "candidate_company_ids": list(article.get("company_ids") or article.get("candidate_company_ids") or []),
    }

    def pk(kind, event_index=None, target=None, ev=None, comp=None, errors=None, cid=None, norm=None):
        return PredictionPacket(_pid(article_id, origin, event_index, target, attempt_count), kind, article_id,
                                company_id=cid, event_index=event_index, article=art,
                                news_type=origin, event=ev, company=comp, laya=laya_record, versions=versions,
                                attempt_count=attempt_count, input_errors=list(errors or []),
                                news_origin=origin, upstream=up, normalized_event=norm)

    if not has_llm_output:
        if laya_record is None:
            return []
        return [pk("article_sentiment", errors=art_errors)]

    parsed, out_errors = parse_llm_output(llm_output)
    gen = generation or {}
    if gen.get("done_reason") == "length":
        out_errors = out_errors + [_g1(
            "model_output_truncated", None,
            f"generation stopped at the token budget (eval_count={gen.get('eval_count')}, "
            f"num_predict={gen.get('num_predict')})")]
        if parsed is not None and not any(e.code == "invalid_model_json" for e in out_errors):
            parsed = None      # a truncated object may parse but be incomplete: never evaluate it as complete
    flags_meta = []
    if isinstance(parsed, dict) and normalized_input:
        art["normalized_header"] = {k: parsed.get(k) for k in ("article_id", "news_type")}
        extra = sorted(k for k in parsed if k not in ("events", "article_id", "news_type"))
        if extra:
            flags_meta.append(f"normalized_output_extra_top_level_fields:{','.join(extra)}")
    elif isinstance(parsed, dict):
        extra = sorted(k for k in parsed if k != "events")
        if extra:
            flags_meta.append(f"raw_output_extra_top_level_fields:{','.join(extra)}")
        for k in ("news_type", "news_origin"):
            if parsed.get(k) not in (None, "") and origin is not None and parsed.get(k) != origin:
                flags_meta.append(f"model_supplied_{k}_ignored")
    if isinstance(parsed, dict):
        if parsed.get("article_id") not in (None, "") and article_id != "<missing>" \
                and str(parsed.get("article_id")) != str(article_id):
            art_errors.append(_g1("article_id_mismatch", "article_id",
                                  f"extraction article_id {parsed.get('article_id')!r} != {article_id!r}",
                                  correctable=False, cls="E5"))
    art["integration_flags"] = flags_meta
    if out_errors:
        return [pk("event_scope" if origin == "indirect" else "event_company", errors=art_errors + out_errors)]

    events = parsed["events"]
    packets: list[PredictionPacket] = []
    if not events:
        if laya_record is not None or art_errors:
            packets.append(pk("article_sentiment", errors=art_errors))
        return packets
    seen_events: dict[tuple, int] = {}
    for i, ev in enumerate(events):
        if not isinstance(ev, dict):
            packets.append(pk("event_company", i, errors=art_errors + [
                _g1("event_not_object", f"events[{i}]", "event must be an object")]))
            continue
        errs = list(art_errors)
        key = _event_key(ev)
        if key in seen_events:
            # A repeated identical event would produce a duplicate downstream signal: the repeat is rejected
            # (not correctable); the first occurrence and the article's other events are unaffected.
            errs.append(_g1("duplicate_event", f"events[{i}]",
                            f"event {i} repeats event {seen_events[key]} (same type, status, evidence and "
                            "companies)", severity="major", correctable=False))
        else:
            seen_events[key] = i
        norm = normalize_event(ev, origin, normalized_input)
        companies = ev.get("affected_companies")
        if not isinstance(companies, list) or not companies:
            if origin == "indirect":
                scope = (up or {}).get("scope")
                packets.append(pk("event_scope", i, f"scope:{scope}", ev, None, errs, norm=norm))
            else:
                packets.append(pk("event_company", i, None, ev, None, errs, norm=norm))
            continue
        for comp in companies:
            cid = comp.get("company_id") if isinstance(comp, dict) else None
            packets.append(pk("event_company", i, cid, ev, comp if isinstance(comp, dict) else {"_raw": comp}, errs,
                              cid=cid, norm=norm))
    return packets


def normalized_record(article_id: Any, news_origin: Optional[str], llm_output: Any) -> Optional[dict]:
    """The Loop 2.2 normalized article record (for audit / Level 2); None when the output is unusable."""
    parsed, errs = parse_llm_output(llm_output)
    if errs or parsed is None:
        return None
    return {"article_id": str(article_id), "news_type": news_origin,
            "events": [normalize_event(e, news_origin) if isinstance(e, dict) else e for e in parsed["events"]]}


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
