"""
Small real end-to-end check: Entity Layer -> NLP Level 1 (Qwen event extraction) -> Evaluation Layer.

    python scripts/nlp/run_evaluation_layer_smoke.py --news <news.json> --companies <egx_companies.csv> \
        --n 50 --seed 42 --out data/interim/evaluation_layer_e2e

What it does, and what it does NOT do:
- Entity Layer: the repository's alias-exact rule (egx_mi.nlp.entity_linking.normalize, tickers as
  whole words, names of >= 6 normalised characters), run on a CSV instead of the database.
  Company IDs are tickers because no company master with EGXCO_ IDs is available offline.
- NLP Level 1: Qwen through a local Ollama server with a smoke-test prompt
  (prompts/nlp/evaluation_layer/qwen_event_extraction_smoke_v0.txt). Laya is NOT run: its model is
  not on this machine and downloading models is out of scope, so D7-D9 are absent and G4 is
  "not evaluated".
- published_at / effective_trade_date: publication_date is used as given; a date without a time is
  read as 00:00 Cairo. effective_trade_date is derived by the 14:30 rule (no trading calendar offline).
- Hard cap: at most 70 unique articles in one output folder (the task's limit). Reads files only.
"""
from __future__ import annotations

import argparse
import csv
import json
import random
import re
import sys
import time
import urllib.request
from pathlib import Path

from egx_mi.nlp.entity_linking import normalize
from egx_mi.nlp.evaluation_layer.guardrails import earliest_eligible_session, parse_timestamp
from egx_mi.nlp.evaluation_layer.run import evaluate_files

HARD_CAP = 70
ROOT = Path(__file__).resolve().parents[2]
PROMPT_PATH = ROOT / "prompts" / "nlp" / "evaluation_layer" / "qwen_event_extraction_smoke_v0.txt"
EVENT_TYPES = ["financial_results", "financial_guidance", "dividend", "capital_change", "financing", "contract",
               "product_pricing", "operations", "investment_expansion", "merger_acquisition", "ownership_change",
               "regulatory_legal", "management_governance", "external_impact"]


def load_aliases(path):
    aliases = []
    with open(path, encoding="utf-8-sig", newline="") as fh:
        for row in csv.DictReader(fh):
            t, name = (row.get("ticker") or "").strip(), (row.get("company_name") or "").strip()
            if t:
                n = normalize(t)
                aliases.append((t, "ticker", n, re.compile(rf"\b{re.escape(n)}\b")))
            if name and len(normalize(name)) >= 6:
                n = normalize(name)
                aliases.append((t, "name", n, re.compile(re.escape(n))))
    return aliases


def link(text, aliases):
    norm = normalize(text)
    hits = set()
    for cid, kind, a, pat in aliases:
        if pat.search(norm):
            hits.add(cid)
    return sorted(hits)


def schema(candidates):
    comp = {"type": "object", "required": ["company_id", "relation", "sentiment_polarity", "sentiment_intensity"],
            "properties": {"company_id": {"type": "string", "enum": candidates or ["NONE"]},
                           "relation": {"type": "string", "enum": ["direct", "indirect"]},
                           "sentiment_polarity": {"type": "string", "enum": ["positive", "negative", "neutral"]},
                           "sentiment_intensity": {"type": "string",
                                                   "enum": ["weak", "moderate", "strong", "not_applicable"]}}}
    ev = {"type": "object",
          "required": ["event_type", "event_description", "impact_subject", "impact_scope", "time_horizon",
                       "confidence", "evidence_text", "affected_companies"],
          "properties": {"event_type": {"type": "string", "enum": EVENT_TYPES},
                         "event_description": {"type": "string"},
                         "impact_subject": {"type": "array", "items": {"type": "string"}},
                         "impact_scope": {"type": "string", "enum": ["firm_level", "industry_level", "economy_level"]},
                         "time_horizon": {"type": "string", "enum": ["short", "medium", "long", "unclear"]},
                         "confidence": {"type": "number"}, "evidence_text": {"type": "string"},
                         "affected_companies": {"type": "array", "items": comp}}}
    return {"type": "object", "required": ["article_id", "news_type", "events"],
            "properties": {"article_id": {"type": "string"}, "news_type": {"type": "string", "enum": ["direct", "indirect"]},
                           "events": {"type": "array", "items": ev}}}


def call_qwen(url, model, system, article_id, text, candidates, timeout=300):
    user = (f"article_id: {article_id}\ncandidate_companies: {json.dumps(candidates, ensure_ascii=False)}\n\n"
            f"article_text:\n{text}")
    body = {"model": model, "stream": False, "think": False, "format": schema(candidates),
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "options": {"temperature": 0, "top_k": 1, "seed": 42, "num_ctx": 4096, "num_predict": 900}}
    req = urllib.request.Request(f"{url}/api/chat", json.dumps(body).encode("utf-8"),
                                 {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))["message"]["content"]


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--news", required=True)
    ap.add_argument("--companies", required=True)
    ap.add_argument("--n", type=int, default=50)
    ap.add_argument("--first", type=int, default=0, help="process only the first k sampled articles (smoke run)")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--max-words", type=int, default=700)
    ap.add_argument("--model", default="qwen3.5:9b-q4_K_M")
    ap.add_argument("--ollama", default="http://127.0.0.1:11434")
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    if a.n > HARD_CAP:
        sys.exit(f"--n {a.n} exceeds the hard cap of {HARD_CAP} articles")
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    news = json.loads(Path(a.news).read_text(encoding="utf-8"))
    aliases = load_aliases(a.companies)
    # Seeded shuffle of all full-text articles, then link in that order until n have a company.
    # Deterministic for a given seed and file, and it avoids linking the whole corpus.
    pool = []
    for rec in news:
        text = f"{rec.get('article_title') or ''}\n\n{rec.get('article_text') or ''}".strip()
        if rec.get("text_status") == "full_text_available" and len(text) >= 200:
            pool.append((rec, text))
    pool.sort(key=lambda x: str(x[0]["article_id"]))
    random.Random(a.seed).shuffle(pool)
    sample, scanned = [], 0
    for rec, text in pool:
        scanned += 1
        cands = link(text, aliases)
        if cands:
            sample.append((rec, text, cands))
            if len(sample) == a.n:
                break
    linked = pool            # for the record: size of the eligible pool
    print(f"scanned {scanned} shuffled articles to find {len(sample)} with a linked company", flush=True)
    todo = sample[: a.first] if a.first else sample
    (out / "sample_ids.json").write_text(json.dumps({"seed": a.seed, "n": a.n, "source": str(a.news),
                                                     "full_text_pool": len(linked), "scanned_until_n_linked": scanned,
                                                     "article_ids": [str(r["article_id"]) for r, _, _ in sample]},
                                                    indent=2), encoding="utf-8")
    art_path, ext_path = out / "articles.jsonl", out / "extractions.jsonl"
    done = {}
    if ext_path.exists():
        for line in ext_path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                r = json.loads(line)
                done[r["article_id"]] = r
    if len(set(done) | {str(r["article_id"]) for r, _, _ in todo}) > HARD_CAP:
        sys.exit("refusing: this output folder would exceed the 70-article cap")
    system = PROMPT_PATH.read_text(encoding="utf-8")
    articles = []
    for i, (rec, text, cands) in enumerate(todo, 1):
        aid = str(rec["article_id"])
        raw_date = str(rec.get("publication_date") or "")
        pub = parse_timestamp(raw_date if "T" in raw_date else f"{raw_date}T00:00:00", "Africa/Cairo")
        # An unreadable date is passed through unchanged so that G7 judges it; nothing is invented.
        articles.append({"article_id": aid, "article_text": text,
                         "published_at": pub.isoformat() if pub else rec.get("publication_date"),
                         "effective_trade_date": (earliest_eligible_session(pub, "Africa/Cairo", "14:30").isoformat()
                                                  if pub else None),
                         "source": "Al Mal", "url": rec.get("url"), "company_ids": cands})
        if aid in done:
            continue
        words = text.split()
        clipped = " ".join(words[: a.max_words])
        t0 = time.time()
        try:
            raw = call_qwen(a.ollama, a.model, system, aid, clipped, cands)
            err = None
        except Exception as exc:              # a failed call is recorded and evaluated as missing output
            raw, err = None, f"{type(exc).__name__}: {exc}"
        rec_out = {"article_id": aid, "output": raw, "model_name": a.model, "model_version": a.model,
                   "prompt_version": "qwen_event_extraction_smoke_v0", "codebook_version": "loop-expected-qwen-output",
                   "attempt_count": 0, "latency_s": round(time.time() - t0, 2), "call_error": err,
                   "words_sent": min(len(words), a.max_words), "words_total": len(words)}
        with ext_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(rec_out, ensure_ascii=False) + "\n")
        print(f"[{i}/{len(todo)}] {aid} {rec_out['latency_s']}s {'ERROR ' + err if err else ''}", flush=True)
    with art_path.open("w", encoding="utf-8") as fh:
        for art in articles:
            fh.write(json.dumps(art, ensure_ascii=False) + "\n")
    aliases_csv = out / "aliases.csv"
    with aliases_csv.open("w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["company_id", "alias"])
        for cid, _, al, _p in aliases:
            w.writerow([cid, al])
    res = evaluate_files(art_path, ext_path, out / "reports", aliases_path=aliases_csv)
    print(json.dumps({"articles": len(articles), "decisions": res["metrics"]["label_free"]["decisions"],
                      "written": res["written"]}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
