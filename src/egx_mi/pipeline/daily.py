"""
The whole system, end to end, for one day (later: scheduled after market close).

    python -m egx_mi.pipeline.daily

    1. load new prices + EGX30            ingestion.quant   (daily source still to decide)
    2. scrape new news                    ingestion.news.*
    3. link articles to companies         nlp.entity_linking
    4. sentiment + guardrails             nlp.run_sentiment
    5. export to Qlib                     features.qlib_export
    6. predict tomorrow's ranking         models (load the trained model, write predictions)
    7. dashboard reads predictions        dashboard/

Each step must be safe to re-run (no duplicates) so a failed day can simply be run again.
"""
from __future__ import annotations

STEPS = [
    "egx_mi.ingestion.quant.daily_update",
    "egx_mi.ingestion.news.amwal_alghad",
    "egx_mi.ingestion.news.almal",
    "egx_mi.nlp.entity_linking",
    "egx_mi.nlp.run_sentiment",
    "egx_mi.features.qlib_export",
    "egx_mi.models.predict",
]


def main():
    raise NotImplementedError("call each step in order; stop and report on the first failure")


if __name__ == "__main__":
    main()
