"""External feedback output for NLP Level 1: one packet per open REVIEW article (contract: external_schemas.py).

The internal ticket (Schema 03) is the source and stays the record of ids, attempts and versions. Its findings are merged
per distinct problem; the packet lists them per event and company again, from the per-unit findings the ticket store keeps
in its internal context, so that every entry has its own event, company, quote and instruction. Nothing is judged here."""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from .adapters import parse_llm_output
from .config import poc_company_reference
from .external_schemas import BUCKET_ORDER, COMPONENTS, problems
from .feedback import allowed_schema

FEEDBACK_FILE, CONFIG_FILE = "nlp_level1_correction_feedback.json", "nlp_level1_correction_config.json"
QUOTE = "cited evidence: "
# internal unit ids inside messages: <article>|e<event>|<company>[#n][|a<attempt>]
UNIT_ID = re.compile(r"[^\s|;,'\"()\[\]]+\|e(\d+)\|([A-Za-z0-9_]+)(?:#\d+)?(?:\|a\d+)?")
LEAK = re.compile(r"\|e\d+\||\|a\d+\b|\b(?:fd|fb|tk|ev|rs|dl)-[0-9a-f]{16}\b")


def _clean(text: str) -> str:
    return UNIT_ID.sub(lambda m: f"event {m[1]}, company {m[2]}", text)


def _item(f: dict, events: list, names: dict[str, dict]) -> dict:
    i, cid = f["event_index"], f["company_id"]
    quote = events[i].get("evidence_text") if i is not None and i < len(events) and isinstance(events[i], dict) else None
    evidence = []
    for x in f["evidence"]:
        if x == f["reason"]:
            continue                                         # it is the problem itself
        cut = x[len(QUOTE):] if x.startswith(QUOTE) else None
        if cut and isinstance(quote, str) and quote.strip().startswith(cut.strip()):
            x = QUOTE + quote                                # internal records cut long quotes; the packet does not
        evidence.append(_clean(x))
    action = f["required_action"].replace(f"Guardrail {f['guardrail_id']} found: {f['reason']} ", "")
    return {"error_category": f["feedback_bucket"], "guardrail": f["guardrail_id"], "error_code": f["error_code"],
            "event_index": i, "company_id": cid, "company_name": (names.get(cid) or {}).get("company_name"),
            "affected_fields": list(f["affected_fields"]), "problem": _clean(f["reason"]),
            "evidence": list(dict.fromkeys(evidence)), "required_action": _clean(action)}


def _unit_findings(entry: dict) -> list[dict]:
    kept = entry["context"].get("unit_findings")
    if kept:
        return kept
    raise ValueError(f"article {entry['ticket']['article_id']}: its ticket was stored before the external contract existed "
                     "and has no per-unit findings; evaluate the article again with a new feedback repository")


def feedback_packet(entry: dict, names: dict[str, dict]) -> dict:
    """The external packet of one ticket-store entry ({"ticket", "context"})."""
    t = entry["ticket"]
    out, _ = parse_llm_output(json.loads(json.dumps(t["current_prediction"])))
    events = (out or {}).get("events")
    events = events if isinstance(events, list) else []
    found = _unit_findings(entry)
    owners: dict[str, list[int]] = {}
    for n, f in enumerate(found):
        owners.setdefault(f["responsible_component"], []).append(n)
    buckets = {f["feedback_bucket"] for f in found}
    packet = {"article_id": t["article_id"], "article_text": t["article_text"],
              "article_context": dict(t["article_context"]), "prediction_to_correct": t["current_prediction"],
              "error_categories": [b for b in BUCKET_ORDER if b in buckets],
              "feedback": [_item(f, events, names) for f in found],
              "responsible_component": next(iter(owners)) if len(owners) == 1 else owners}
    bad = validate_packets([packet], names)
    if bad:
        raise ValueError("; ".join(bad[:5]))
    return packet


def validate_packets(packets: list[dict], names: dict[str, dict]) -> list[str]:
    """Problems of a feedback export; empty when it is valid."""
    out, seen = [], set()
    for p in packets:
        aid = p.get("article_id")
        bad = problems(p, "nlp_level1_feedback")
        out += [f"article {aid}: {x}" for x in bad]
        if aid in seen:
            out.append(f"article {aid}: more than one packet")
        seen.add(aid)
        if bad:
            continue
        rows = [json.dumps(f, sort_keys=True, ensure_ascii=False) for f in p["feedback"]]
        if len(set(rows)) != len(rows):
            out.append(f"article {aid}: duplicate finding")
        if set(p["error_categories"]) != {f["error_category"] for f in p["feedback"]}:
            out.append(f"article {aid}: error_categories differ from the findings")
        rc = p["responsible_component"]
        if isinstance(rc, dict) and (len(rc) < 2 or sorted(n for v in rc.values() for n in v) != list(range(len(rows)))):
            out.append(f"article {aid}: every finding needs exactly one responsible component")
        for f in p["feedback"]:
            if f["company_name"] != (names.get(f["company_id"]) or {}).get("company_name"):
                out.append(f"article {aid}: company_name is not the official name of {f['company_id']}")
            if any(LEAK.search(x) for x in (f["problem"], f["required_action"], *f["evidence"])):
                out.append(f"article {aid}: internal id in the text of a finding")
    return out


def correction_config(cfg: dict) -> dict[str, Any]:
    """What is the same for every packet: company universe, allowed prediction schema, correction constraints."""
    from . import unified_feedback as uf
    ref = poc_company_reference(cfg)
    by: dict[str, list[str]] = {c: [] for c in COMPONENTS if c != uf.EVALUATION}
    for action, rules in uf.ACTION_CONSTRAINTS.items():
        for c in ((uf.LAYA, uf.DATA) if action == "refresh_upstream_record" else (uf.JAIS,)):
            by[c] += [r for r in rules if r not in by[c]]
    return {"poc_company_universe": [{"company_id": c, **ref[c]} for c in ref],
            "allowed_prediction_schema": allowed_schema(cfg), "correction_constraints": list(uf.COMMON_CONSTRAINTS),
            "component_constraints": by, "max_correction_attempts": int(cfg["decision"]["max_correction_attempts"])}


def write_feedback(packets: list[dict], out_dir: str | Path, cfg: dict) -> list[str]:
    """The packets (one JSON array) and the shared configuration, two files. Invalid packets are never written and existing
    files never replaced."""
    bad = validate_packets(packets, poc_company_reference(cfg))
    if bad:
        raise ValueError("; ".join(bad[:5]))
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    for name, value in ((FEEDBACK_FILE, packets), (CONFIG_FILE, correction_config(cfg))):
        with (out / name).open("x", encoding="utf-8", newline="\n") as fh:
            fh.write(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n")
    return [FEEDBACK_FILE, CONFIG_FILE]
