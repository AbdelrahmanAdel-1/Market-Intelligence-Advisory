"""Exact score parts of the four stored volatility-ranking models, for "why did the rank change?".

Each model is a Ridge regression refitted every 8 sessions on an expanding, purged window. Its score for a
company on a day is exactly ``intercept + sum(input * coefficient)`` for the fit in use that day. The loaders
stored the scores and the pushes measured from the day's average company, but not the intercept, the
coefficients or the model inputs, so a change between two days cannot be split into "inputs changed" and
"the model was refitted" from the database alone.

This module recomputes the same walk-forward fits the loaders used (the same code paths, data, schedule and
alpha) only to read each fit's intercept and coefficients and each row's inputs. Nothing is tuned or
changed and nothing is written to the database: every row is checked against the stored score
(``predictions.score``) and the run stops if any differs by more than ``TOLERANCE``.

    python -m egx_mi.models.score_parts             # write data/processed/explain/score_parts.json
    python -m egx_mi.models.score_parts --dry-run   # recompute and check only
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
from collections.abc import Callable
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.linear_model import Ridge

from egx_mi.models import risk_ranker as rr
from egx_mi.models.business_criteria_experiment import walk_forward_blocks
from egx_mi.models.risk_ranker_final_test import FINAL_LAST_PRICE, FINAL_START
from egx_mi.models.train_ranker import ROOT

OUT = ROOT / "data" / "processed" / "explain" / "score_parts.json"
TOLERANCE = 1e-9
LABELS = {"price": "A_quant_only_risk_ranker", "sentiment": "B_price_sentiment_risk_ranker",
          "analysis": "C_price_news_analysis_risk_ranker", "newsOnly": "D_news_only_risk_ranker"}


class Collector:
    """Fits (intercept, coefficients, training window) and, per test row, the fit and the inputs."""

    def __init__(self, features: list[str]):
        self.features = features
        self.fits: list[dict] = []
        self.rows: dict[str, dict[str, list]] = {}

    def add(self, frame: pd.DataFrame, x: pd.DataFrame, target: pd.Series, dates: np.ndarray,
            train_at: slice, test_at: slice, keep: pd.Series) -> None:
        train = frame["trade_date"].isin(dates[train_at])
        test = frame["trade_date"].isin(dates[test_at]) & keep
        model = Ridge(alpha=rr.ALPHA).fit(x[train], target[train])
        if not test.any():
            return
        fit = len(self.fits)
        self.fits.append({"intercept": float(model.intercept_), "coef": [float(c) for c in model.coef_],
                          "trainedThrough": f"{pd.Timestamp(dates[train_at][-1]):%Y-%m-%d}",
                          "trainDays": len(dates[train_at])})
        values = x.loc[test, self.features].to_numpy(dtype=float)
        for (d, t), row in zip(frame.loc[test, ["trade_date", "instrument"]].itertuples(index=False), values, strict=True):
            self.rows.setdefault(f"{pd.Timestamp(d):%Y-%m-%d}", {})[t] = [fit, *[float(v) for v in row]]

    def run(self, frame: pd.DataFrame, make_x: Callable[[pd.Series], pd.DataFrame], first: int, keep: pd.Series) -> None:
        target = frame.groupby("trade_date")["future_vol"].rank(pct=True)
        dates = np.sort(frame["trade_date"].unique())
        for train_at, test_at in walk_forward_blocks(len(dates), first, rr.HORIZON + 1, rr.STEP):
            train = frame["trade_date"].isin(dates[train_at])
            self.add(frame, make_x(train), target, dates, train_at, test_at, keep)

    def result(self) -> dict:
        return {"features": self.features, "fits": self.fits, "rows": self.rows}


def price_inputs(frame: pd.DataFrame, price: list[str]) -> pd.DataFrame:
    """Price features as the models see them: each day's percentile rank, centred on zero."""
    return frame.groupby("trade_date")[price].rank(pct=True).fillna(0.5) - 0.5


def first_index(frame: pd.DataFrame, start: str | None) -> int:
    if start is None:
        return rr.FIRST_TEST_DATE
    dates = np.sort(frame["trade_date"].unique())
    return int(np.searchsorted(dates, np.datetime64(pd.Timestamp(start))))


def model_a() -> tuple[dict, dict[str, str]]:
    from egx_mi.models.risk_daily import build_daily_frame

    frame, features, company_ids = build_daily_frame(FINAL_LAST_PRICE)
    x = price_inputs(frame, features)
    late = frame["trade_date"] >= pd.Timestamp(FINAL_START)
    c = Collector(features)
    # Same two schedules as the stored run: the development schedule before the unseen test, then the final one.
    c.run(frame, lambda _train: x, rr.FIRST_TEST_DATE, ~late)
    c.run(frame, lambda _train: x, first_index(frame, FINAL_START), late)
    return c.result(), company_ids


def _periods():
    from egx_mi.models import sentiment_daily as sd

    return ((None, None, lambda d: d <= pd.Timestamp(sd.DEV_LAST_TEST)),
            (FINAL_LAST_PRICE, FINAL_START, lambda d: d >= pd.Timestamp(FINAL_START)))


def model_b() -> tuple[dict, dict[str, str]]:
    from egx_mi.features.sentiment_features import SENTIMENT_FEATURES
    from egx_mi.models import sentiment_daily as sd

    daily, company_ids = sd.daily_sentiment()
    c: Collector | None = None
    for last, start, keep_rule in _periods():
        frame, price = rr.build_frame(last_date=last)
        frame = frame.assign(company_id=frame["instrument"].map(company_ids)).merge(
            daily, on=["company_id", "trade_date"], how="left", validate="one_to_one")
        c = c or Collector([*price, *SENTIMENT_FEATURES])
        px = price_inputs(frame, price)

        def make_x(train: pd.Series, frame=frame, px=px) -> pd.DataFrame:
            std = frame.loc[train, SENTIMENT_FEATURES].std(ddof=0).replace(0, np.nan)
            sent = (frame[SENTIMENT_FEATURES] / std).clip(-sd.CLIP, sd.CLIP).fillna(0.0)
            return pd.concat([px, sent], axis=1)

        c.run(frame, make_x, first_index(frame, start), keep_rule(frame["trade_date"]))
    return c.result(), company_ids


def model_news(prices: bool) -> tuple[dict, dict[str, str]]:
    from egx_mi.models import news_models_daily as nmd
    from egx_mi.models import sentiment_daily as sd

    laya, company_ids = sd.daily_sentiment()
    calendar = pd.DatetimeIndex(sorted(laya["trade_date"].unique()))
    events, _ = nmd.daily_events(company_ids, calendar)
    c: Collector | None = None
    for last, start, keep_rule in _periods():
        frame, price = rr.build_frame(last_date=last)
        frame = frame.assign(company_id=frame["instrument"].map(company_ids))
        frame = frame.merge(laya, on=["company_id", "trade_date"], how="left", validate="one_to_one")
        frame = frame.merge(events, on=["company_id", "trade_date"], how="left", validate="one_to_one")
        c = c or Collector([*price, *nmd.NEWS_FEATURES] if prices else list(nmd.NEWS_FEATURES))
        px = price_inputs(frame, price)
        raw = nmd.news_matrix(frame)

        def make_x(train: pd.Series, px=px, raw=raw) -> pd.DataFrame:
            std = raw.loc[train].std(ddof=0).replace(0, np.nan)
            news = (raw / std).clip(-sd.CLIP, sd.CLIP).fillna(0.0)
            return pd.concat([px, news], axis=1) if prices else news

        c.run(frame, make_x, first_index(frame, start), keep_rule(frame["trade_date"]))
    return c.result(), company_ids


BUILDERS: dict[str, Callable[[], tuple[dict, dict[str, str]]]] = {
    "price": model_a, "sentiment": model_b,
    "analysis": lambda: model_news(prices=True), "newsOnly": lambda: model_news(prices=False)}


def score_of(part: dict, entry: list) -> float:
    fit = part["fits"][entry[0]]
    return fit["intercept"] + float(np.dot(fit["coef"], entry[1:]))


def check(model: str, part: dict, stored: dict[tuple[str, str], float], company_ids: dict[str, str]) -> tuple[int, float]:
    """Every stored prediction must be rebuilt exactly from the parts; returns (rows, largest difference)."""
    worst, n = 0.0, 0
    for (day, company), score in stored.items():
        tickers = [t for t, cid in company_ids.items() if cid == company]
        entry = part["rows"].get(day, {}).get(tickers[0]) if tickers else None
        if entry is None:
            raise RuntimeError(f"{model}: no parts for {company} on {day}.")
        worst = max(worst, abs(score_of(part, entry) - score))
        n += 1
    rows = sum(len(v) for v in part["rows"].values())
    if rows != n:
        raise RuntimeError(f"{model}: {rows} rebuilt rows but {n} stored predictions.")
    if worst > TOLERANCE:
        raise RuntimeError(f"{model}: rebuilt scores differ from the stored ones by up to {worst:.3g}.")
    return n, worst


def stored_scores(conn, model: str) -> dict[tuple[str, str], float]:
    rows = conn.execute(
        "SELECT p.trade_date, p.company_id, p.score FROM predictions p JOIN model_runs r USING (run_id) "
        "WHERE r.run_id = (SELECT max(run_id) FROM model_runs WHERE model_label = %s)", (LABELS[model],)).fetchall()
    return {(f"{r[0]:%Y-%m-%d}", r[1]): float(r[2]) for r in rows}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    from egx_mi.db import connect

    out = {"generated": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), "tolerance": TOLERANCE, "models": {}}
    with connect() as conn:
        for model, build in BUILDERS.items():
            part, company_ids = build()
            n, worst = check(model, part, stored_scores(conn, model), company_ids)
            print(f"{model}: {n} rows rebuilt from {len(part['fits'])} fits, largest difference {worst:.2e}")
            out["models"][model] = {"label": LABELS[model], **part}
    if not args.dry_run:
        OUT.parent.mkdir(parents=True, exist_ok=True)
        OUT.write_text(json.dumps(out), encoding="utf-8")
        print(f"Wrote {OUT.relative_to(ROOT)} ({Path(OUT).stat().st_size / 1024:.0f} KiB)")


if __name__ == "__main__":
    main()
