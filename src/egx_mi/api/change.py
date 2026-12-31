"""/v1/models/{model}/change: why one company's score and rank changed between two prediction days.

Exact Ridge arithmetic, read from ``data/processed/explain/score_parts.json`` (built and checked against the
stored scores by ``python -m egx_mi.models.score_parts``). With intercept b, coefficients w and inputs x of the
fits in use on the two days (1 = earlier, 2 = later), the score change splits exactly into

    s2 - s1 = sum_j w1_j (x2_j - x1_j)        # inputs changed, earlier weights
            + sum_j (w2_j - w1_j) x2_j          # the model was refitted: weights changed
            + (b2 - b1)                         # the model was refitted: intercept changed

When both days use the same fit, the last two parts are zero. The rank also depends on the other 14
companies, so the rank change splits into the company's own score change (its new score against the others'
earlier scores) and the others' score changes. The summary is written by fixed rules from these numbers:
it describes the model's arithmetic, not real-world causes. Read-only.
"""
from __future__ import annotations

import datetime as dt
import json
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from egx_mi.api.risk_ranking import LABELS, Connection, ModelKey
from egx_mi.models.train_ranker import ROOT

router = APIRouter(prefix="/v1/models", tags=["models"])
PARTS = ROOT / "data" / "processed" / "explain" / "score_parts.json"
DEFAULT_GAP = 5  # prediction days between the two dates when only one is given
NEWS_GROUPS = {"news", "events"}
_CACHE: dict[str, object] = {}


class Provenance(BaseModel):
    kind: Literal["real"] = "real"
    note: str = ("Exact Ridge arithmetic for the stored model: every score is intercept + sum of input x weight for "
                 "the fit in use that day, rebuilt from the same walk-forward fits and checked against the stored "
                 "scores. The summary is written by fixed rules from these numbers; it does not claim real-world causes.")
    sources: list[str] = ["PostgreSQL: model_runs, predictions", "data/processed/explain/score_parts.json"]


class Side(BaseModel):
    date: dt.date
    rank: int
    score: float
    intercept: float
    fit: int
    trainedThrough: dt.date
    trainDays: int


class Part(BaseModel):
    feature: str
    label: str
    group: str
    kind: Literal["price", "news"]
    unit: str
    inputFrom: float
    inputTo: float
    weightFrom: float
    weightTo: float
    inputPart: float  # w1 * (x2 - x1)
    weightPart: float  # (w2 - w1) * x2
    total: float
    valueFrom: float | None  # plain value (e.g. 0.031 = 3.1% daily volatility), when stored
    valueTo: float | None
    placeFrom: int | None  # 1 = highest of the companies that day
    placeTo: int | None


class GroupPart(BaseModel):
    kind: Literal["price", "news"]
    inputPart: float
    weightPart: float
    total: float


class RankSplit(BaseModel):
    before: int
    after: int
    counterfactual: int  # its new score against the others' earlier scores
    own: int  # places moved up (+) or down (-) because of its own score
    others: int  # places moved up (+) or down (-) because the others' scores changed
    mainly: Literal["own", "others", "both", "none"]


class Change(BaseModel):
    model: ModelKey
    ticker: str
    companies: int
    before: Side
    after: Side
    refitted: bool
    scoreChange: float
    inputTotal: float
    weightTotal: float
    interceptPart: float
    residual: float  # scoreChange minus the sum of the parts: zero up to floating point
    parts: list[Part]
    groups: list[GroupPart]
    rank: RankSplit
    summary: list[str]


class ChangeEnvelope(BaseModel):
    data: Change
    provenance: Provenance


def load_parts() -> dict:
    if not PARTS.exists():
        raise HTTPException(status_code=404, detail="Score parts are not built. Run: python -m egx_mi.models.score_parts")
    stamp = PARTS.stat().st_mtime
    if _CACHE.get("stamp") != stamp:
        _CACHE["data"] = json.loads(PARTS.read_text(encoding="utf-8"))
        _CACHE["stamp"] = stamp
    return _CACHE["data"]  # type: ignore[return-value]


def score(part: dict, entry: list) -> float:
    fit = part["fits"][entry[0]]
    return fit["intercept"] + sum(w * x for w, x in zip(fit["coef"], entry[1:], strict=True))


def rank_among(value: float, others: list[float]) -> int:
    return 1 + sum(o > value for o in others)


def ranks(scores: dict[str, float]) -> dict[str, int]:
    """1 = highest score; ties broken by ticker, as stable as the stored ranking."""
    ordered = sorted(scores, key=lambda t: (-scores[t], t))
    return {t: i + 1 for i, t in enumerate(ordered)}


def split_rank(ticker: str, before: dict[str, float], after: dict[str, float]) -> RankSplit:
    r1, r2 = ranks(before)[ticker], ranks(after)[ticker]
    cf = rank_among(after[ticker], [v for t, v in before.items() if t != ticker])
    own, others = r1 - cf, cf - r2
    if r1 == r2 and own == 0:
        mainly = "none"
    elif abs(others) > abs(own):
        mainly = "others"
    elif abs(own) > abs(others):
        mainly = "own"
    else:
        mainly = "both"
    return RankSplit(before=r1, after=r2, counterfactual=cf, own=own, others=others, mainly=mainly)


def decompose(part: dict, meta: dict[str, dict], ticker: str, d1: str, d2: str,
              plain: dict[str, dict[str, list]] | None = None) -> tuple[list[Part], float, float, float, float]:
    e1, e2 = part["rows"][d1][ticker], part["rows"][d2][ticker]
    f1, f2 = part["fits"][e1[0]], part["fits"][e2[0]]
    parts = []
    for j, feature in enumerate(part["features"]):
        x1, x2, w1, w2 = e1[j + 1], e2[j + 1], f1["coef"][j], f2["coef"][j]
        info = meta.get(feature, {})
        p1 = (plain or {}).get(d1, {}).get(feature)
        p2 = (plain or {}).get(d2, {}).get(feature)
        input_part, weight_part = w1 * (x2 - x1), (w2 - w1) * x2
        parts.append(Part(feature=feature, label=info.get("label", feature), group=info.get("group", ""),
                          kind="news" if info.get("group") in NEWS_GROUPS else "price", unit=info.get("unit", "num"),
                          inputFrom=x1, inputTo=x2, weightFrom=w1, weightTo=w2, inputPart=input_part,
                          weightPart=weight_part, total=input_part + weight_part,
                          valueFrom=p1[2] if p1 else None, valueTo=p2[2] if p2 else None,
                          placeFrom=p1[1] if p1 else None, placeTo=p2[1] if p2 else None))
    intercept = f2["intercept"] - f1["intercept"]
    change = score(part, e2) - score(part, e1)
    inputs = sum(p.inputPart for p in parts)
    weights = sum(p.weightPart for p in parts)
    return parts, change, inputs, weights, intercept


def _signed(v: float) -> str:
    """Score units x100 ("points"), as on the Explainability page."""
    return f"{'+' if v >= 0 else '−'}{abs(v) * 100:.1f}"


def _pts(v: float) -> str:
    return f"{v * 100:.1f}"


def _day(d: dt.date) -> str:
    return f"{d.day} {d:%b %Y}"


def _places(n: int) -> str:
    return f"{n} place{'s' if n != 1 else ''}"


def summarise(letter: str, ticker: str, before: Side, after: Side, parts: list[Part], change: float,
              weights: float, intercept: float, rank: RankSplit, refitted: bool, companies: int = 15) -> list[str]:
    """Plain sentences by fixed rules from the numbers above (no language model, no claims about causes)."""
    d1, d2 = _day(before.date), _day(after.date)
    out = []
    moved = rank.before - rank.after
    where = "unchanged" if moved == 0 else f"{'up' if moved > 0 else 'down'} {_places(abs(moved))}"
    out.append(f"Model {letter} placed {ticker} {rank.before} of {companies} on {d1} and {rank.after} of {companies} on {d2} ({where}; place 1 = the largest expected price moves).")
    direction = "rose" if change > 0 else "fell" if change < 0 else "did not change"
    out.append(f"Its score {direction} by {_pts(abs(change))} points, from {_pts(before.score)} to {_pts(after.score)}." if change else "Its score did not change.")
    ups = sorted((p for p in parts if p.total > 0), key=lambda p: -p.total)[:2]
    downs = sorted((p for p in parts if p.total < 0), key=lambda p: p.total)[:2]
    if ups:
        out.append("Of the single measures, the score was raised most by " + " and ".join(f"{p.label.lower()} ({_signed(p.total)} points)" for p in ups) + ".")
    if downs:
        out.append("Of the single measures, it was lowered most by " + " and ".join(f"{p.label.lower()} ({_signed(p.total)} points)" for p in downs) + ".")
    news = sum(p.total for p in parts if p.kind == "news")
    price = sum(p.total for p in parts if p.kind == "price")
    if any(p.kind == "news" for p in parts) and any(p.kind == "price" for p in parts):
        out.append(f"Counting both their values and their weights, price inputs add {_signed(price)} points and news inputs "
                   f"{_signed(news)} points to the change.")
    if refitted:
        out.append(f"The model was refitted between the two days (trained on data up to {_day(before.trainedThrough)}, then up to "
                   f"{_day(after.trainedThrough)}); the new weights and intercept account for {_signed(weights + intercept)} points of the change.")
    else:
        out.append("Both days use the same fit of the model, so the whole change comes from the inputs.")
    if rank.mainly == "others":
        out.append(f"The rank moved mainly because other companies' scores changed: with its new score against the others' "
                   f"earlier scores it would have been {rank.counterfactual} of {companies}.")
    elif rank.mainly == "own" and moved:
        out.append("The rank moved mainly because of its own score change.")
    elif rank.mainly == "both" and moved:
        out.append("Its own score change and the other companies' changes moved the rank by about the same amount.")
    out.append("These figures describe the model's arithmetic, not real-world causes.")
    return out


@router.get("/{model}/change")
def rank_change(model: ModelKey, conn: Connection, company: str, to: dt.date | None = None,
                from_: Annotated[dt.date | None, Query(alias="from")] = None) -> ChangeEnvelope:
    """Company ``company`` between ``from`` and ``to`` (default: the latest day and 5 prediction days before it)."""
    return _change(model, conn, company.upper(), to, from_)


def _change(model: ModelKey, conn, ticker: str, to: dt.date | None, frm: dt.date | None) -> ChangeEnvelope:
    data = load_parts()
    part = data["models"].get(model)
    if part is None:
        raise HTTPException(status_code=404, detail="This model has no score parts.")
    days = sorted(part["rows"])
    d2 = (to.isoformat() if to else days[-1])
    if d2 not in part["rows"]:
        raise HTTPException(status_code=404, detail=f"{d2} is not a prediction day of this model.")
    if frm is None:
        i = days.index(d2)
        if i == 0:
            raise HTTPException(status_code=404, detail="There is no earlier prediction day to compare with.")
        d1 = days[max(0, i - DEFAULT_GAP)]
    else:
        d1 = frm.isoformat()
    if d1 not in part["rows"]:
        raise HTTPException(status_code=404, detail=f"{d1} is not a prediction day of this model.")
    if ticker not in part["rows"][d2] or ticker not in part["rows"][d1]:
        raise HTTPException(status_code=404, detail=f"No prediction for {ticker} on both days.")

    run = conn.execute(
        "SELECT config->'explain'->'features' AS features, config->'days'->%(d1)s AS a, config->'days'->%(d2)s AS b "
        "FROM model_runs WHERE model_label = %(label)s ORDER BY run_id DESC LIMIT 1",
        {"label": LABELS[model], "d1": d1, "d2": d2}).fetchone()
    meta = {f["id"]: f for f in (run["features"] if run else []) or []}
    plain: dict[str, dict[str, list]] = {}
    for d, details in ((d1, run["a"] if run else None), (d2, run["b"] if run else None)):
        for entry in (details or {}).values():
            if entry.get("ticker") == ticker:
                plain[d] = entry.get("pushes", {})

    parts, delta, inputs, weights, intercept = decompose(part, meta, ticker, d1, d2, plain)
    s1 = {t: score(part, e) for t, e in part["rows"][d1].items()}
    s2 = {t: score(part, e) for t, e in part["rows"][d2].items()}
    rank = split_rank(ticker, s1, s2)

    def side(d: str, s: dict[str, float]) -> Side:
        e = part["rows"][d][ticker]
        f = part["fits"][e[0]]
        return Side(date=dt.date.fromisoformat(d), rank=ranks(s)[ticker], score=s[ticker], intercept=f["intercept"], fit=e[0],
                    trainedThrough=dt.date.fromisoformat(f["trainedThrough"]), trainDays=f["trainDays"])

    before, after = side(d1, s1), side(d2, s2)
    refitted = before.fit != after.fit
    groups = []
    for kind in ("price", "news"):
        ps = [p for p in parts if p.kind == kind]
        if ps:
            groups.append(GroupPart(kind=kind, inputPart=sum(p.inputPart for p in ps), weightPart=sum(p.weightPart for p in ps),
                                    total=sum(p.total for p in ps)))
    letter = {"price": "A", "sentiment": "B", "analysis": "C", "newsOnly": "D"}[model]
    return ChangeEnvelope(provenance=Provenance(), data=Change(
        model=model, ticker=ticker, companies=len(s2), before=before, after=after, refitted=refitted,
        scoreChange=delta, inputTotal=inputs, weightTotal=weights, interceptPart=intercept,
        residual=delta - (inputs + weights + intercept), parts=parts, groups=groups, rank=rank,
        summary=summarise(letter, ticker, before, after, parts, delta, weights, intercept, rank, refitted, len(s2))))
