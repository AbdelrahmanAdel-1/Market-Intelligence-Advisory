"""
How good is the NLP layer, with little labelled data?   Owner: <your name>

Three angles (report all three in the thesis):

1. Against human labels (human_labels table, ~200 pairs to start)
   - entity linking precision: share of linked pairs humans marked is_relevant
   - sentiment accuracy / macro-F1, per model, before vs after guardrails
   - Cohen's kappa between two human labellers on an overlapping subset

2. Without labels
   - agreement between the two sentiment models
   - guardrail pass rate and the most common failure reasons
   - stability: same article scored twice gives the same answer (LLM at temperature 0)

3. Usefulness for the market (what the thesis actually cares about)
   - correlation / IC between sent_mean and next-day and next-5-day returns
   - average next-day return per sentiment bucket (negative / neutral / positive)
   - does it hold after removing the market move (return minus EGX30)?

    python -m egx_mi.nlp.evaluation --report docs/thesis/nlp_evaluation.md
"""

LABEL_SAMPLE_SQL = """
-- random (article, company) pairs not yet labelled, to put in review_queue as 'random_sample'
SELECT ac.article_id, ac.company_id FROM article_companies ac
WHERE NOT EXISTS (SELECT 1 FROM human_labels h
                  WHERE h.article_id = ac.article_id AND h.company_id = ac.company_id)
ORDER BY random() LIMIT %(n)s
"""

MARKET_USEFULNESS_SQL = """
-- sentiment today vs return from today's close to tomorrow's close
WITH r AS (
    SELECT company_id, trade_date,
           lead(close) OVER (PARTITION BY company_id ORDER BY trade_date) / close - 1 AS next_ret
    FROM stock_prices_daily WHERE is_usable
)
SELECT ds.company_id, ds.trade_date, ds.sent_mean, ds.news_count, r.next_ret
FROM v_daily_sentiment ds JOIN r USING (company_id, trade_date)
"""


def main():
    raise NotImplementedError("build the three report sections above")


if __name__ == "__main__":
    main()
