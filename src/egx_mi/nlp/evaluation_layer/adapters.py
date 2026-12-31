"""
Record Integration: build Prediction Packets (the evaluation units) from NLP Level 1 outputs.
Direct-only PoC: one Direct Financial News path; no news-origin routing.

Upstream contracts (docs/nlp/evaluation_layer/README.md and schemas/):
- Article record (preprocessing): article_id, article_text (or title + body),
  published_at, effective_trade_date, collected_at, source, url, company_ids (historical tags of the source dataset: metadata, never used by a guardrail).
- Financial event-extraction output (Loop "Expected Output from the LLM"): raw {"events": [...]} or the
  normalized record {"article_id", "events": [... impact_scope ...]}, plus one article-level "confidence" (v0.8).
  Each event: event_type, event_status, evidence_text, time_horizon (short | medium | long | unclear),
  affected_companies[{company_id, sentiment_polarity, sentiment_intensity}]. Python normalization sets
  impact_scope = firm_level; an empty events array is allowed.
- v0.8 Record Integration transformations (audited, never silent): article_confidence() derives the one article
  confidence; normalize_intensity() turns a validated signed intensity (JAIS convention) into the unsigned value
  used inside the layer and at Level 2. Invalid values are never transformed: G1 reports them.
- Laya (branch feat/laya-sentiment-pipeline, docs/nlp/laya/output_schema.md): one record per article.

Scope boundary: Indirect News is outside the PoC. A record marked with another news type (news_type /
news_origin), carrying an Indirect relevance/scope classification, an impact_scope other than firm_level or a
legacy Indirect event type is not converted: every affected unit gets G1 unsupported_news_scope (E5 -> REJECT)
and is audited. Packets: one per (event, affected company); an article without events becomes one
article_sentiment packet (with or without its Laya record). Nothing is corrected or merged across models.
"""
from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any, Iterable, Optional

from egx_mi.nlp.evaluation_layer.contracts import (
    LEGACY_INDIRECT_EVENT_TYPES,
    ErrorItem,
    PredictionPacket,
)
from egx_mi.nlp.evaluation_layer.evidence import normalize_orthographic
from egx_mi.nlp.evaluation_layer.generation_status import generation_state

SUPPORTED_NEWS_TYPE = "direct"
NEWS_TYPE_KEYS = ("news_type", "news_origin")
# Keys of the removed Indirect classification (Qwen relevance + scope). Their presence marks an Indirect record.
INDIRECT_CLASSIFICATION_KEYS = ("relevance_score", "scope", "financial_scope")
DIRECT_IMPACT_SCOPE = "firm_level"
OFFICIAL_TOP_LEVEL_KEYS = ("events", "article_id", "confidence")
CONFIDENCE_SCOPE = "article"


def _finite(x: Any) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


def _unit(x: Any) -> bool:
    return _finite(x) and 0.0 <= float(x) <= 1.0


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


def _pid(article_id: Any, event_index: Optional[int], target: Any, attempt: int) -> str:
    e = "-" if event_index is None else f"e{event_index}"
    t = "-" if target in (None, "") else str(target)
    return f"{article_id}|{e}|{t}|a{attempt}"


def _event_key(ev: dict) -> tuple:
    """Identity of an event inside one article. Two entries with the same type, status and evidence but
    different affected companies are distinct (one event per company split) and are not duplicates."""
    evid = ev.get("evidence_text")
    comps = ev.get("affected_companies")
    cids = tuple(sorted(str(c.get("company_id")) for c in comps if isinstance(c, dict))) \
        if isinstance(comps, list) else None
    return (ev.get("event_type"), ev.get("event_status"),
            normalize_orthographic(evid) if isinstance(evid, str) else None, cids)


def _out_of_scope(code_field: str, msg: str) -> ErrorItem:
    return _g1("unsupported_news_scope", code_field, f"outside the Direct-only PoC scope: {msg}", correctable=False,
               cls="E5")


def scope_boundary(record: Any, where: str) -> tuple[list[ErrorItem], list[str]]:
    """Article-level markers of a non-Direct record in an article, extraction envelope or output object."""
    errs, flags = [], []
    if not isinstance(record, dict):
        return errs, flags
    for k in NEWS_TYPE_KEYS:
        v = record.get(k)
        if v in (None, ""):
            continue
        if v == SUPPORTED_NEWS_TYPE:
            flags.append(f"legacy_{k}_field_ignored:{where}")      # the field is no longer part of the schema
        else:
            errs.append(_out_of_scope(k, f"{where} {k}={v!r}; only Direct Financial News is supported"))
    found = [k for k in INDIRECT_CLASSIFICATION_KEYS if record.get(k) is not None]
    if found:
        errs.append(_out_of_scope(found[0], f"{where} carries the Indirect relevance/scope classification {found}"))
    return errs, flags


def event_scope_errors(ev: dict, i: int) -> list[ErrorItem]:
    """Event-level markers: a non-firm impact_scope or a legacy Indirect event type (the event only)."""
    errs = []
    sc = ev.get("impact_scope")
    if sc not in (None, "") and sc != DIRECT_IMPACT_SCOPE:
        errs.append(_out_of_scope(f"events[{i}].impact_scope", f"impact_scope={sc!r} (Direct events are firm_level)"))
    if ev.get("event_type") in LEGACY_INDIRECT_EVENT_TYPES:
        errs.append(_out_of_scope(f"events[{i}].event_type", f"legacy Indirect event type {ev['event_type']!r}"))
    return errs


def normalize_event(ev: dict) -> dict:
    """Python normalization (Loop 2.2): copy the LLM fields unchanged and set impact_scope = firm_level.
    An event that states another impact_scope is not normalized silently: see event_scope_errors."""
    out = dict(ev)
    out.setdefault("impact_scope", DIRECT_IMPACT_SCOPE)
    if out["impact_scope"] in (None, ""):
        out["impact_scope"] = DIRECT_IMPACT_SCOPE
    return out


def article_confidence(parsed: Any, events: list) -> tuple[dict, list[ErrorItem], list[str]]:
    """The one article-level confidence (v0.8 policy). -> (info, errors, flags).

    * a top-level "confidence" is used directly when it is a finite number in [0, 1]; an invalid one is a G1 error
      and is never replaced by event values;
    * otherwise, when events carry confidence values, the article value is their arithmetic mean over DISTINCT events
      (an event split over several companies counts once; an exact duplicate event counts once), computed only when
      every distinct event has a valid value - incomplete or invalid event values are never averaged;
    * otherwise no value exists: nothing is fabricated (G1 missing_required_field, G6 not evaluated).
    Errors apply to the article's event packets only; an article with no events needs no LLM confidence."""
    top = parsed.get("confidence") if isinstance(parsed, dict) else None
    distinct, seen = [], set()
    for i, ev in enumerate(events or []):
        if isinstance(ev, dict):
            k = _event_key(ev)
            if k not in seen:
                seen.add(k)
                distinct.append((i, ev))
    ev_vals = {i: ev.get("confidence") for i, ev in distinct if ev.get("confidence") is not None}
    info = {"scope": CONFIDENCE_SCOPE, "value": None, "source": None, "article_field": top,
            "event_values": {str(i): v for i, v in ev_vals.items()} or None, "n_distinct_events": len(distinct),
            "n_event_values": len(ev_vals)}
    errs: list[ErrorItem] = []
    flags: list[str] = []
    if top is not None:
        if _unit(top):
            info.update(value=float(top), source="article_field")
            if ev_vals:
                flags.append("event_confidence_ignored:article_confidence_used")
        else:
            errs.append(_g1("invalid_range", "confidence",
                            f"article confidence={top!r} is not a finite number in [0, 1]"))
    elif ev_vals:
        bad = {i: v for i, v in ev_vals.items() if not _unit(v)}
        if bad:
            errs.append(_g1("invalid_range", "confidence",
                            f"event confidence {bad} is not a finite number in [0, 1]: no article confidence is "
                            "derived"))
        elif len(ev_vals) < len(distinct):
            missing = [i for i, _ in distinct if i not in ev_vals]
            errs.append(_g1("missing_required_field", "confidence",
                            f"article confidence is missing and events {missing} have no confidence: the mean of "
                            f"{len(ev_vals)} of {len(distinct)} events is not computed"))
        else:
            info.update(value=sum(float(v) for v in ev_vals.values()) / len(ev_vals), source="event_mean")
    elif distinct:
        errs.append(_g1("missing_required_field", "confidence", "article-level confidence is missing"))
    if not distinct:
        if errs:               # no event to apply it to: reported as a flag only
            flags.append("article_confidence_invalid_without_events")
        errs = []
    return info, errs, flags


def normalize_intensity(comp: Any, convention: str = "signed") -> tuple[Any, dict | None, list[ErrorItem]]:
    """Signed -> unsigned sentiment intensity (v0.8). -> (company used by the guardrails, transform record, errors).

    Signed convention (JAIS): positive -> intensity in [0, 1], negative -> intensity in [-1, 0], neutral -> 0.
    The original value is validated first; only a valid signed value consistent with its polarity is normalized
    (abs). Missing, non-numeric, NaN / infinite, out-of-range (|x| > 1), polarity-sign contradictions and nonzero
    neutral values are left unchanged, so that G1 reports them; a sign contradiction is G1 polarity_sign_mismatch.
    The polarity is never changed. Unsigned convention: no transformation."""
    if not isinstance(comp, dict) or "_raw" in comp:
        return comp, None, []
    x, pol = comp.get("sentiment_intensity"), comp.get("sentiment_polarity")
    t = {"input_convention": convention, "method": "abs" if convention == "signed" else None,
         "original_intensity": x, "normalized_intensity": x, "polarity": pol}
    if convention != "signed":
        return comp, {**t, "status": "not_applicable"}, []
    if x is None:
        return comp, {**t, "status": "not_normalized:missing"}, []
    if not _finite(x):
        return comp, {**t, "status": "not_normalized:invalid_value"}, []
    if abs(float(x)) > 1.0:
        return comp, {**t, "status": "not_normalized:out_of_range"}, []
    if pol == "neutral":
        if float(x) != 0.0:
            return comp, {**t, "status": "not_normalized:nonzero_neutral"}, []
        return dict(comp, sentiment_intensity=0.0), {**t, "normalized_intensity": 0.0, "status": "unchanged"}, []
    if pol not in ("positive", "negative"):
        return comp, {**t, "status": "not_normalized:invalid_polarity"}, []
    if (pol == "positive" and x < 0) or (pol == "negative" and x > 0):
        return comp, {**t, "status": "not_normalized:sign_contradiction"}, [_g1(
            "polarity_sign_mismatch", "sentiment_intensity",
            f"sentiment_intensity={x!r} contradicts polarity {pol!r} under the signed-intensity input convention")]
    y = abs(float(x))
    st = "normalized" if x < 0 else "unchanged"
    return dict(comp, sentiment_intensity=y), {**t, "normalized_intensity": y, "status": st}, []


def build_packets(article: dict, llm_output: Any = None, laya_record: Optional[dict] = None,
                  versions: Optional[dict] = None, attempt_count: int = 0,
                  has_llm_output: bool = True, generation: Optional[dict] = None,
                  envelope: dict | None = None, intensity_convention: str = "signed") -> list[PredictionPacket]:
    """Record Integration for one Direct article.

    llm_output: raw {"events": [...]} or normalized {"article_id", "events"} (string or object).
    envelope: the extraction record around the output (metadata only; checked at the scope boundary).
    generation: extractor run metadata, e.g. Ollama done_reason / eval_count / num_predict.
    done_reason == "length" means the output hit the token budget: model_output_truncated (G1).
    intensity_convention: convention of the incoming sentiment_intensity (profile input_intensity_convention).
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
        art_errors.append(_g1("invalid_input_json", None, "article record is not an object", correctable=False,
                              cls="E5"))
    article_id = article.get("article_id")
    if article_id in (None, ""):
        art_errors.append(_g1("missing_article_id", "article_id", "article_id is missing", correctable=False,
                              cls="E5"))
        article_id = "<missing>"
    flags_meta: list[str] = []
    for rec, where in ((article, "article"), (envelope, "extraction record")):
        e_, f_ = scope_boundary(rec, where)
        art_errors += e_
        flags_meta += f_
    art = {
        "article_text": article_text(article),
        "title": article.get("title") or article.get("clean_title") or article.get("headline"),
        "published_at": article.get("published_at"),
        "available_at": article.get("collected_at") or article.get("scraped_at"),
        "effective_trade_date": article.get("effective_trade_date"),
        "source": article.get("source"),
        "url": article.get("url"),
        "content_hash": article.get("content_hash"),
        "source_company_ids": list(article.get("company_ids") or []),       # historical metadata, traceability only
        "integration_flags": flags_meta,
    }

    conf_info: dict | None = None
    gen_info: dict | None = None

    def pk(kind, event_index=None, target=None, ev=None, comp=None, errors=None, cid=None, norm=None, raw=None,
           transform=None):
        return PredictionPacket(_pid(article_id, event_index, target, attempt_count), kind, article_id,
                                company_id=cid, event_index=event_index, article=art, event=ev, company=comp,
                                laya=laya_record, versions=versions, attempt_count=attempt_count,
                                input_errors=list(errors or []), normalized_event=norm,
                                article_confidence=conf_info, raw_company=raw, intensity_transform=transform,
                                generation=gen_info)

    if not has_llm_output:
        # Laya-only run: every article still yields one auditable record (missing Laya -> G1 missing_laya_record)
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
    if isinstance(parsed, dict):
        e_, f_ = scope_boundary(parsed, "model output")
        art_errors += e_
        flags_meta += f_
        extra = sorted(k for k in parsed if k not in OFFICIAL_TOP_LEVEL_KEYS + NEWS_TYPE_KEYS
                       + INDIRECT_CLASSIFICATION_KEYS)
        if extra:
            flags_meta.append(f"output_extra_top_level_fields:{','.join(extra)}")
        if parsed.get("article_id") not in (None, "") and article_id != "<missing>" \
                and str(parsed.get("article_id")) != str(article_id):
            art_errors.append(_g1("article_id_mismatch", "article_id",
                                  f"extraction article_id {parsed.get('article_id')!r} != {article_id!r}",
                                  correctable=False, cls="E5"))
    if isinstance(envelope, dict) and envelope.get("article_id") not in (None, "") and article_id != "<missing>" \
            and str(envelope["article_id"]) != str(article_id):
        art_errors.append(_g1("article_id_mismatch", "article_id",
                              f"extraction record article_id {envelope['article_id']!r} != {article_id!r}",
                              correctable=False, cls="E5"))
    if isinstance(laya_record, dict) and laya_record.get("article_id") not in (None, "") and article_id != "<missing>" \
            and str(laya_record["article_id"]) != str(article_id):
        art_errors.append(_g1("article_id_mismatch", "article_id",
                              f"Laya record article_id {laya_record['article_id']!r} != {article_id!r}",
                              correctable=False, cls="E5"))
    usable = not out_errors and isinstance(parsed, dict) and isinstance(parsed.get("events"), list)
    gen_info = generation_state(envelope, parsed["events"] if usable else None)
    if out_errors:
        return [pk("event_company", errors=art_errors + out_errors)]

    events = parsed["events"]
    conf_info, conf_errors, conf_flags = article_confidence(parsed, events)
    flags_meta += conf_flags
    art_errors = art_errors + conf_errors
    packets: list[PredictionPacket] = []
    if not events:
        # An empty events array is allowed; the article-level record is always built so that a missing Laya output
        # cannot make the article disappear (v0.7, G4-06): G1 reports missing_laya_record -> REVIEW, no event,
        # company sentiment or Laya prediction is fabricated.
        packets.append(pk("article_sentiment", errors=art_errors))
        return packets
    seen_events: dict[tuple, int] = {}
    for i, ev in enumerate(events):
        if not isinstance(ev, dict):
            packets.append(pk("event_company", i, errors=art_errors + [
                _g1("event_not_object", f"events[{i}]", "event must be an object")]))
            continue
        errs = list(art_errors) + event_scope_errors(ev, i)
        key = _event_key(ev)
        if key in seen_events:
            # A repeated identical event would produce a duplicate downstream signal: the repeat is rejected
            # (not correctable); the first occurrence and the article's other events are unaffected.
            errs.append(_g1("duplicate_event", f"events[{i}]",
                            f"event {i} repeats event {seen_events[key]} (same type, status, evidence and "
                            "companies)", severity="major", correctable=False))
        else:
            seen_events[key] = i
        norm = normalize_event(ev)
        companies = ev.get("affected_companies")
        if not isinstance(companies, list) or not companies:
            packets.append(pk("event_company", i, None, ev, None, errs, norm=norm))
            continue
        for comp, extra, occ in company_occurrences(companies, i):
            cid = comp.get("company_id") if isinstance(comp, dict) else None
            target = cid if occ == 1 else f"{cid}#{occ}"        # repeats get their own packet_id (audited apart)
            raw = comp if isinstance(comp, dict) else {"_raw": comp}
            used, transform, int_errs = normalize_intensity(raw, intensity_convention)
            packets.append(pk("event_company", i, target, ev, used, errs + extra + int_errs, cid=cid, norm=norm,
                              raw=raw, transform=transform))
    return packets


def _company_signature(comp: dict) -> str:
    return json.dumps(comp, sort_keys=True, ensure_ascii=False, default=str)


def company_occurrences(companies: list, i: int) -> list[tuple[Any, list[ErrorItem], int]]:
    """Repeated affected-company records inside one event (v0.7 policy, G1):
    * identical repeats: the first occurrence is evaluated normally; every later identical copy is rejected
      (duplicate_company_record, not correctable) so that no duplicate signal reaches Level 2;
    * conflicting records (same company_id, any other field different, e.g. polarity or intensity): no record is
      chosen; every record of that company gets conflicting_company_records (recoverable -> REVIEW), so none reaches
      Level 2. A later identical copy inside a conflicting group is still a duplicate (REJECT).
    Other companies of the event are unaffected. -> [(company record, extra errors, occurrence number)]"""
    groups: dict[str, list[str]] = {}
    for comp in companies:
        if isinstance(comp, dict) and isinstance(comp.get("company_id"), str) and comp["company_id"].strip():
            groups.setdefault(comp["company_id"], []).append(_company_signature(comp))
    seen: dict[str, list[str]] = {}
    out = []
    for comp in companies:
        cid = comp.get("company_id") if isinstance(comp, dict) else None
        if cid not in groups:
            out.append((comp, [], 1))
            continue
        sig = _company_signature(comp)
        prev = seen.setdefault(cid, [])
        occ = len(prev) + 1
        extra = []
        conflicting = len(set(groups[cid])) > 1
        if sig in prev:
            extra.append(_g1("duplicate_company_record", f"events[{i}].affected_companies",
                             f"{cid} occurrence {occ} repeats occurrence {prev.index(sig) + 1} of the same event",
                             severity="major", correctable=False))
        elif conflicting:
            extra.append(_g1("conflicting_company_records", f"events[{i}].affected_companies",
                             f"{cid} is listed {len(groups[cid])} times in event {i} with different values "
                             "(polarity, intensity or other fields): no record is selected", severity="major"))
        prev.append(sig)
        out.append((comp, extra, occ))
    return out


def normalized_record(article_id: Any, llm_output: Any) -> Optional[dict]:
    """The normalized article record {article_id, events} (no news-origin field); None when unusable."""
    parsed, errs = parse_llm_output(llm_output)
    if errs or parsed is None:
        return None
    return {"article_id": str(article_id),
            "events": [normalize_event(e) if isinstance(e, dict) else e for e in parsed["events"]]}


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
