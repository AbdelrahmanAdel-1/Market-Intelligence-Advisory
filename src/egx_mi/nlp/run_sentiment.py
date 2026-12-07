"""
Score every (article, company) pair that the chosen model has not scored yet,
run the guardrails, and save to article_sentiment.

    python -m egx_mi.nlp.run_sentiment --model llm
"""
from __future__ import annotations

import argparse

from egx_mi.db import connect, read_sql
from egx_mi.nlp.guardrails import run_guardrails

PENDING_SQL = """
SELECT ac.article_id, ac.company_id, ac.confidence AS link_confidence,
       a.title, coalesce(a.body, '') AS body, a.content_hash,
       coalesce(c.name_ar, c.name_en) AS company_name
FROM article_companies ac
JOIN news_articles a USING (article_id)
JOIN companies c     USING (company_id)
WHERE NOT EXISTS (SELECT 1 FROM article_sentiment s
                  WHERE s.article_id = ac.article_id AND s.company_id = ac.company_id
                    AND s.model_id = %(model_id)s)
LIMIT %(limit)s
"""


def get_model(kind: str):
    if kind == "llm":
        from egx_mi.nlp.sentiment.llm_model import LLMSentiment
        return LLMSentiment()
    if kind == "transformer":
        from egx_mi.nlp.sentiment.transformer_model import TransformerSentiment
        return TransformerSentiment(checkpoint="TODO")
    raise ValueError(kind)


def register_model(model) -> int:
    with connect() as conn, conn.cursor() as cur:
        cur.execute("""INSERT INTO nlp_models (model_name, version) VALUES (%s, %s)
                       ON CONFLICT (model_name, version) DO UPDATE SET model_name = EXCLUDED.model_name
                       RETURNING model_id""", (model.model_name, model.version))
        mid = cur.fetchone()[0]
        conn.commit()
    return mid


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", choices=["llm", "transformer"], required=True)
    ap.add_argument("--limit", type=int, default=1000)
    args = ap.parse_args()

    model = get_model(args.model)
    model_id = register_model(model)
    todo = read_sql(PENDING_SQL, {"model_id": model_id, "limit": args.limit})
    print(f"{len(todo)} pairs to score with {model.model_name} v{model.version}")

    with connect() as conn, conn.cursor() as cur:
        for row in todo.itertuples():
            res = model.score(row.title, row.body, row.company_name)
            check = run_guardrails(row, res)
            cur.execute(
                """INSERT INTO article_sentiment
                     (article_id, company_id, model_id, score, label, confidence,
                      passed_guardrails, guardrail_reasons)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s)""",
                (row.article_id, row.company_id, model_id, res.score, res.label, res.confidence,
                 check.passed, check.reasons or None))
            if not check.passed:
                cur.execute("""INSERT INTO review_queue (article_id, company_id, model_id, reason)
                               VALUES (%s,%s,%s,'guardrail_failed')""",
                            (row.article_id, row.company_id, model_id))
        conn.commit()


if __name__ == "__main__":
    main()
