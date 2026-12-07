"""
Human-in-the-loop labelling from the terminal (later: a dashboard page).

    python -m egx_mi.nlp.review --labeller ahmed

Shows open review_queue items one by one; the answers go to human_labels and the
queue item is marked 'labelled'. These labels are the evaluation set (nlp/evaluation.py)
and the feedback that tunes the guardrail thresholds.
"""
from __future__ import annotations

import argparse

from egx_mi.db import connect, read_sql

NEXT_SQL = """
SELECT q.review_id, q.article_id, q.company_id, q.reason, a.title, left(coalesce(a.body,''), 1500) AS body,
       coalesce(c.name_ar, c.name_en) AS company
FROM review_queue q
JOIN news_articles a USING (article_id)
JOIN companies c     USING (company_id)
WHERE q.status = 'open'
ORDER BY q.created_at LIMIT 1
"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--labeller", required=True)
    args = ap.parse_args()
    while True:
        item = read_sql(NEXT_SQL)
        if item.empty:
            print("Queue empty.")
            return
        it = item.iloc[0]
        print(f"\n[{it.reason}] {it.company}\n{it.title}\n\n{it.body}\n")
        rel = input("About this company? (y/n, q=quit, s=skip): ").strip().lower()
        if rel == "q":
            return
        with connect() as conn, conn.cursor() as cur:
            if rel == "s":
                cur.execute("UPDATE review_queue SET status='skipped' WHERE review_id=%s", (int(it.review_id),))
            else:
                label = None
                if rel == "y":
                    label = {"-": "negative", "0": "neutral", "+": "positive"}.get(
                        input("Sentiment towards the company (- / 0 / +): ").strip())
                cur.execute("""INSERT INTO human_labels (article_id, company_id, labeller, is_relevant, label)
                               VALUES (%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING""",
                            (int(it.article_id), it.company_id, args.labeller, rel == "y", label))
                cur.execute("UPDATE review_queue SET status='labelled' WHERE review_id=%s", (int(it.review_id),))
            conn.commit()


if __name__ == "__main__":
    main()
