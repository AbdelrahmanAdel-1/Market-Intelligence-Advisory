"""/v1/news-analysis: the News analysis layer loaded by egx_mi.models.news_analysis.

Read-only; nothing is recomputed here. Served by the same app as the risk ranking
(``egx_mi.api.risk_ranking:create_app``). Each block says where it comes from: the research
diagnostic and the Laya news pulse are real; the LLM event block is real when the JAIS output is loaded
(the batch records which kind it used, so the illustrative file still reads as illustrative).
"""
from __future__ import annotations

import datetime as dt
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from egx_mi.api.risk_ranking import Connection

MODEL_LABEL = "news_analysis_layer"
Polarity = Literal["positive", "neutral", "negative"]


class Provenance(BaseModel):
    kind: Literal["real", "illustrative", "mixed"]
    note: str
    sources: list[str] = []


RESEARCH = Provenance(kind="real", sources=["news_residuals diagnostic", "PostgreSQL: predictions", "Laya output"],
                      note="Real diagnostic: does Laya news explain the price-only risk ranker's errors? "
                           "Compared at the same predicted rank, with date-bootstrap intervals.")
PULSE = Provenance(kind="real", sources=["Laya output", "PostgreSQL: direct_poc_article_news"],
                   note="Real Laya sentiment for the 1,803 POC articles about the 15 companies.")
LLM = {
    "illustrative": Provenance(kind="illustrative", sources=["data/interim/llm_events (seeded generator)"],
                               note="Illustrative: generated in the exact LLM output schema while the JAIS output is "
                                    "being processed. Headlines are real; events and their sentiment are not results."),
    "real": Provenance(kind="real", sources=["JAIS event extraction (data/interim/llm_events/jais_v1.jsonl)",
                                             "Evaluation Layer v1.9 run d9c2afb6c4fe"],
                       note="Real JAIS event output. Only articles the Evaluation Layer approved (Pass) feed the "
                            "numbers; held articles are listed but marked."),
}
MIXED = Provenance(kind="mixed", note="Real prices, news and Laya sentiment; LLM events as labelled per block.")


class Interval(BaseModel):
    difference: float | None
    low: float | None
    high: float | None
    p: float | None
    nA: int
    nB: int


class Horizon(BaseModel):
    sessions: int
    label: str
    newsVsNoNews: Interval
    negativeVsOtherNews: Interval
    layaBeyondRank: dict[str, float]
    rankBaselineR2: float


class CalmHalf(Interval):
    riskiest3WithNews: float
    riskiest3WithoutNews: float


class Research(BaseModel):
    period: dict[str, str | int]
    horizons: list[Horizon]
    tests: list[dict[str, str | float]]
    smallestHolmP: float
    calmHalfNextDay: CalmHalf
    nextDayStability: dict[str, float | list[float] | None]


class Week(BaseModel):
    week: dt.date
    positive: int
    neutral: int
    negative: int


class PulseCompany(BaseModel):
    ticker: str
    articles: int
    negativeShare: float
    positiveShare: float
    netSentiment: float


class LatestHeadline(BaseModel):
    date: dt.date
    ticker: str
    title: str
    url: str
    label: Polarity


class Pulse(BaseModel):
    articles: int
    links: int
    labelCounts: dict[Polarity, int]
    weeks: list[Week]
    companies: list[PulseCompany]
    latest: list[LatestHeadline] = []


class Event(BaseModel):
    type: str
    label: str
    status: str
    horizon: str
    polarity: Polarity
    intensity: float
    evidence: str
    riskSignal: bool
    pending: bool


class PendingEvent(Event):
    date: dt.date
    ticker: str
    articleId: str
    url: str | None


class Agreement(BaseModel):
    labels: list[Polarity]
    matrix: list[list[int]]
    pairs: int
    rate: float | None


class EventScope(BaseModel):
    kind: Literal["real", "illustrative"]
    source: str
    model: str | None
    articles: int                    # articles the LLM read
    articlesWithEvents: int
    records: int                     # event-company records in the file
    recordsOnCompanies: int          # of those, on the 15 POC companies
    usedArticles: int                # approved articles behind the numbers
    usedRecords: int
    heldArticlesWithEvents: int      # articles on the 15 companies whose events are held for review
    approvedOnly: bool


class Events(BaseModel):
    scope: EventScope | None = None
    eventRows: int
    types: list[dict[str, str | int]]
    statuses: list[dict[str, str | int]]
    agreement: Agreement
    pending: list[PendingEvent]


class CompanyRow(BaseModel):
    ticker: str
    companyId: str
    nameEn: str | None
    nameAr: str | None
    latestRank: int
    articles: int
    newsDays: int
    negativeShare: float | None
    pendingEvents: int
    riskSignals: int


class BlockProvenance(BaseModel):
    research: Provenance
    pulse: Provenance
    events: Provenance


class Coverage(BaseModel):
    months: list[str]
    rows: list[dict[str, str | list[int]]]


class MonthlyEvents(BaseModel):
    series: list[dict[str, str]]
    months: list[dict[str, str | int]]


class Disagreement(BaseModel):
    date: dt.date
    ticker: str
    title: str
    url: str
    laya: Laya
    llmPolarity: Polarity
    events: list[Event]


class Overview(BaseModel):
    dates: list[dt.date]
    blocks: BlockProvenance
    pulse: Pulse
    coverage: Coverage
    events: Events
    monthlyEvents: MonthlyEvents
    disagreements: list[Disagreement]
    companies: list[CompanyRow]


class Measure(BaseModel):
    difference: float | None
    low: float | None
    high: float | None
    p: float | None
    n: int


class Reaction(BaseModel):
    group: str
    companyDays: int
    measures: dict[str, Measure]


class JumpRate(BaseModel):
    condition: str
    jumps: int
    jumpRate: float | None
    low: float
    high: float
    baseRate: float


class Headline(BaseModel):
    title: str
    url: str
    label: Polarity
    date: dt.date


class Jump(BaseModel):
    date: dt.date
    ticker: str
    rankBefore: int
    rank: int
    articles: int
    negative: int
    events: int
    riskSignals: int
    headlines: list[Headline]


class Correlation(BaseModel):
    label: str
    x: str
    y: str
    kind: Literal["real", "llm"]
    r: float | None
    low: float | None
    high: float | None
    n: int


class MarketWeek(BaseModel):
    week: dt.date
    articles: int
    volatility: float
    negativeShare: float | None


class Market(BaseModel):
    blocks: BlockProvenance
    measures: list[dict[str, str]]
    noNewsDays: int
    reactionTone: list[Reaction]
    reactionEvents: list[Reaction]
    jumpRule: dict[str, int]
    jumpRates: list[JumpRate]
    jumps: list[Jump]
    correlations: list[Correlation]
    weeks: list[MarketWeek]


class LlmResidual(BaseModel):
    sessions: int
    test: str
    difference: float | None
    low: float | None
    high: float | None
    p: float | None
    nA: int
    nB: int
    holmP: float | None = None  # corrected for all the planned tests together (v3 run only)


class LlmBeyondRank(BaseModel):
    sessions: int
    r2: float
    low: float
    high: float


class LlmResidualSummary(BaseModel):
    """The planned LLM residual check (egx_mi.evaluation.news_residuals_llm)."""
    tests: int
    smallestHolmP: float
    approvedArticles: int
    eventDays: int
    beyondRank: list[LlmBeyondRank]


class AblationArm(BaseModel):
    arm: str
    added: str | None
    ndcgAt3: float
    difference: float | None
    low: float | None
    high: float | None


class AblationRun(BaseModel):
    key: str
    label: str
    chosen: str
    passing: list[str]
    randomNdcgAt3: float
    newsCoverage: float
    development: list[AblationArm]
    finalTest: list[AblationArm]


class Ablation(BaseModel):
    rule: str
    runs: list[AblationRun]


class ScreenRow(BaseModel):
    ticker: str
    rank: int
    articles: int
    negativeShare: float | None
    netSentiment: float | None
    pendingEvents: int
    positiveStrong: int
    riskSignals: int
    flagNegative: bool
    flagPending: bool
    flagPositive: bool


class Screening(BaseModel):
    model_config = {"populate_by_name": True}
    from_: dt.date = Field(alias="from")
    to: dt.date
    sessions: int
    thresholds: dict[str, float]
    rows: list[ScreenRow]


class Value(BaseModel):
    blocks: BlockProvenance
    research: Research
    llmResidual: list[LlmResidual]
    llmResidualSummary: LlmResidualSummary | None = None
    ablation: Ablation
    screening: Screening


class ContextEvent(BaseModel):
    date: dt.date
    label: str
    status: str
    polarity: Polarity
    riskSignal: bool


class ContextRow(BaseModel):
    articles5: int
    net5: float | None
    latestEvent: ContextEvent | None


class Context(BaseModel):
    date: dt.date
    blocks: BlockProvenance
    companies: dict[str, ContextRow]


class Day(BaseModel):
    date: dt.date
    rank: int
    actualRank: int | None
    nextDayRank: int | None
    articles: int
    netSentiment: float | None
    events: int
    eventSentiment: float | None
    pending: int
    riskSignals: int


class Laya(BaseModel):
    label: Polarity
    positive: float
    neutral: float
    negative: float


class Article(BaseModel):
    id: str
    date: dt.date
    source: str
    title: str
    url: str
    laya: Laya
    llmPolarity: Polarity | None
    decision: Literal["PASS", "REVIEW", "REJECT"] | None = None
    events: list[Event]


class Profile(BaseModel):
    articles: int
    newsDays: int
    negativeShare: float | None
    events: int
    pendingEvents: int
    riskSignals: int
    eventTypes: list[dict[str, str | int]]
    agreement: Agreement
    calmNewsDays: int
    calmNewsNextDayRiskiest3: float | None
    calmQuietNextDayRiskiest3: float | None


class CompanyDetail(BaseModel):
    company: CompanyRow
    blocks: BlockProvenance
    days: list[Day]
    articles: list[Article]
    profile: Profile


class OverviewEnvelope(BaseModel):
    data: Overview
    provenance: Provenance


class MarketEnvelope(BaseModel):
    data: Market
    provenance: Provenance


class ValueEnvelope(BaseModel):
    data: Value
    provenance: Provenance


class ContextEnvelope(BaseModel):
    data: Context
    provenance: Provenance


class CompanyEnvelope(BaseModel):
    data: CompanyDetail
    provenance: Provenance


class CompareMetric(BaseModel):
    """One metric over one period. difference = price + sentiment minus price, with its 95% interval;
    better / worse days are from the price + sentiment model's side (for rank error, lower is better)."""
    price: float
    news: float
    random: float
    difference: float
    low: float
    high: float
    daysBetter: float
    daysSame: float
    daysWorse: float


class ComparePeriod(BaseModel):
    key: str
    label: str
    first: dt.date
    last: dt.date
    dates: int
    randomScore: float
    priceScore: float
    newsScore: float
    difference: float
    low: float
    high: float
    daysBetter: float
    daysSame: float
    daysWorse: float
    top3Changed: float
    meanRankChange: float
    metrics: dict[str, CompareMetric] = {}  # every scorecard metric; the fields above are NDCG@3


class CompareDaily(BaseModel):
    date: dt.date
    period: str
    price: float
    news: float
    top3Changed: bool
    companiesWithNews: int
    scores: dict[str, list[float]] = {}  # metric -> [price, price + sentiment]


class Compare(BaseModel):
    arm: str
    features: list[str]
    dates: list[dt.date]
    periods: list[ComparePeriod]
    daily: list[CompareDaily] = []


class CompareRow(BaseModel):
    ticker: str
    rank: int
    priceRank: int
    actualRank: int | None
    hadNews: bool
    period: str


class CompareDay(BaseModel):
    date: dt.date
    rows: list[CompareRow]


class CompareEnvelope(BaseModel):
    data: Compare
    provenance: Provenance


class CompareDayEnvelope(BaseModel):
    data: CompareDay
    provenance: Provenance


COMPARE = Provenance(kind="real", note="Real walk-forward experiment: the price-only ranker against the same model with "
                     "six Laya sentiment features added, on the days whose outcome is known.",
                     sources=["sentiment comparison experiment (rank_by_rank.csv, summary.json)", "Laya output"])


# ---------------------------------------------------------------- guardrails (NLP quality) and the article feed

class GuardrailCounts(BaseModel):
    passed: int
    warning: int
    failed: int
    notApplicable: int
    skipped: int
    notEvaluated: int
    error: int = 0                        # the guardrail could not run for the article (another one reports why)


class GuardrailFinding(BaseModel):
    code: str
    label: str
    meaning: str
    count: int
    holds: bool = False                  # the finding stops the article (REVIEW), not only a note


class Guardrail(BaseModel):
    id: str
    name: str
    checks: str
    role: Literal["blocks", "flags", "disabled", "logs"]
    appliesTo: Literal["every", "events", "none"]
    counts: GuardrailCounts
    findings: list[GuardrailFinding]


class AliasReference(BaseModel):
    usable_aliases: int
    companies: int
    companies_with_grounding_alias: int
    status_defaulted: int


class LlmFileMatch(BaseModel):
    articles: int
    same: int
    approved: int
    approvedSame: int


class GuardrailRun(BaseModel):
    runId: str
    configVersion: str
    schemaVersion: str
    unifiedOutput: str
    layaRequired: bool
    calendar: str
    aliases: AliasReference
    missingReference: list[str]
    decisionCutoff: str | None
    sessionCutoff: str
    timezone: str
    eventModel: str | None = None         # the LLM build(s) behind the event output, with record counts
    llmFile: LlmFileMatch | None = None  # does the loaded JAIS file hold the events this run checked?


class ConfidenceBin(BaseModel):
    from_: float = Field(alias="from")
    to: float
    count: int


class LayaQuality(BaseModel):
    labels: dict[Polarity, int]
    methodsAgree: int
    confidence: list[ConfidenceBin]
    medianTop: float | None
    medianMargin: float | None
    closeCalls: int


class GuardrailCompany(BaseModel):
    ticker: str
    nameEn: str | None = None
    nameAr: str | None = None
    articles: int
    positive: int
    neutral: int
    negative: int
    pass_: int = Field(alias="pass")
    review: int = 0
    methodsDisagree: int
    timing: int


class GuardrailMonth(BaseModel):
    month: str
    articles: int
    pass_: int = Field(alias="pass")
    review: int = 0
    methodsDisagree: int
    timing: int


class GuardrailExample(BaseModel):
    id: str
    date: dt.date
    title: str
    url: str
    tickers: list[str]
    sentiment: Polarity
    code: str
    methods: dict[str, Polarity | None]
    topProbability: float | None


class GuardrailExamples(BaseModel):
    methods: list[GuardrailExample]
    timing: list[GuardrailExample]


class GuardrailHeld(BaseModel):
    """An article the layer held back (REVIEW or REJECT), with why and who fixes it."""
    id: str
    date: dt.date
    publishedAt: str
    title: str
    url: str
    tickers: list[str]
    sentiment: Polarity
    decision: Literal["PASS", "REVIEW", "REJECT"]
    reviewGroup: Literal["noEvent", "problem"] | None = None
    codes: list[str]
    labels: list[str]
    sessionClose: str | None = None
    fixedBy: str | None = None


class GuardrailUnits(BaseModel):
    """Counts are in articles. A unit is one event-company pair, or the whole article when it has no event."""
    total: int                            # articles: every percentage on the page is of this
    articles: int
    eventUnits: int
    reports: int | None = None            # every unit the layer checked


class ReviewGroups(BaseModel):
    noEvent: int = 0                      # no event, and the run cannot confirm the generation finished
    problem: int = 0                      # a check found a problem in an extracted event


class Guardrails(BaseModel):
    run: GuardrailRun
    units: GuardrailUnits
    decisions: dict[Literal["PASS", "REVIEW", "REJECT"], int]
    reviewGroups: ReviewGroups = ReviewGroups()
    level2: int                           # approved event-company records
    level2Articles: int | None = None     # the articles they come from
    guardrails: list[Guardrail]
    laya: LayaQuality
    companies: list[GuardrailCompany]
    monthly: list[GuardrailMonth]
    examples: GuardrailExamples
    held: list[GuardrailHeld] = []
    maxCorrectionAttempts: int | None = None


class GuardrailsEnvelope(BaseModel):
    data: Guardrails
    provenance: Provenance


class FeedItem(BaseModel):
    id: str
    date: dt.date
    publishedAt: str
    source: str
    title: str
    excerpt: str
    url: str
    tickers: list[str]
    sentiment: Polarity
    positive: float
    neutral: float
    negative: float
    decision: Literal["PASS", "REVIEW", "REJECT"]
    reviewGroup: Literal["noEvent", "problem"] | None = None
    flags: list[str]


class FeedFacets(BaseModel):
    companies: dict[str, int]
    sentiment: dict[Polarity, int]
    sources: dict[str, int]
    flagged: int
    held: int = 0                         # articles held for review (REVIEW or REJECT) among the hits
    decisions: dict[Literal["PASS", "REVIEW", "REJECT"], int] = {}   # per decision, with the other filters kept


class FeedPage(BaseModel):
    items: list[FeedItem]
    total: int
    page: int
    pageSize: int
    first: dt.date | None
    last: dt.date | None
    facets: FeedFacets


class FeedEnvelope(BaseModel):
    data: FeedPage
    provenance: Provenance


GUARDRAILS = Provenance(kind="real", sources=["Evaluation Layer v1.9, run d9c2afb6c4fe (imported as saved)",
                                              "JAIS event output", "Laya output", "PostgreSQL: direct_poc_article_news"],
                        note="Real run of guardrails G1-G8 on the 1,803 POC articles: the JAIS event output and Laya's "
                             "sentiment. Counted in articles; an article with several events counts once.")
FEED = Provenance(kind="real", sources=["PostgreSQL: direct_poc_article_news", "Laya output",
                                        "Evaluation Layer v1.9, run d9c2afb6c4fe"],
                  note="Real POC news for the 15 companies with Laya's sentiment and each article's guardrail decision "
                       "(Pass or Review) and reasons, from Evaluation Layer v1.9 on the JAIS event output.")


router = APIRouter(prefix="/v1/news-analysis", tags=["news analysis"])


def _blocks(llm_kind: str) -> BlockProvenance:
    return BlockProvenance(research=RESEARCH, pulse=PULSE, events=LLM[llm_kind])


def _part(conn, keys: list[str]) -> dict:
    """Selected top-level keys of the latest run's payload, plus its LLM provenance."""
    select = ", ".join(f"config->'{k}' AS \"{k}\"" for k in keys)
    row = conn.execute(f"SELECT {select}, config->>'llmProvenance' AS llm FROM model_runs WHERE model_label = %s "
                       "ORDER BY run_id DESC LIMIT 1", (MODEL_LABEL,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="No news analysis is loaded.")
    return row


@router.get("")
def overview(conn: Connection) -> OverviewEnvelope:
    """Phase 1: what the NLP layer extracted."""
    c = _part(conn, ["dates", "pulse", "events", "companies"])
    pulse, events = dict(c["pulse"]), dict(c["events"])
    coverage, monthly, disagree = pulse.pop("coverage"), events.pop("monthly"), events.pop("disagreements")
    return OverviewEnvelope(provenance=MIXED, data=Overview(
        dates=c["dates"], blocks=_blocks(c["llm"]), pulse=pulse, coverage=coverage, events=events,
        monthlyEvents=monthly, disagreements=disagree, companies=c["companies"]))


@router.get("/market")
def market(conn: Connection) -> MarketEnvelope:
    """Phase 2: how the extracted news relates to market behaviour."""
    c = _part(conn, ["market"])
    return MarketEnvelope(provenance=MIXED, data=Market(blocks=_blocks(c["llm"]), **c["market"]))


@router.get("/value")
def value(conn: Connection) -> ValueEnvelope:
    """Phase 3: does the news add anything beyond the price-only model."""
    c = _part(conn, ["value"])
    return ValueEnvelope(provenance=MIXED, data=Value(blocks=_blocks(c["llm"]), **c["value"]))


@router.get("/context/{date}")
def context(date: dt.date, conn: Connection) -> ContextEnvelope:
    """News beside each company in the risk ranking of one day; the ranking itself is unchanged."""
    row = conn.execute("SELECT config->'context'->%s AS c, config->>'llmProvenance' AS llm FROM model_runs "
                       "WHERE model_label = %s ORDER BY run_id DESC LIMIT 1", (date.isoformat(), MODEL_LABEL)).fetchone()
    if row is None or row["c"] is None:
        raise HTTPException(status_code=404, detail=f"No news context for {date}.")
    return ContextEnvelope(provenance=MIXED, data=Context(date=date, blocks=_blocks(row["llm"]), companies=row["c"]))


# Each tested model against the price model. The sentiment comparison is stored with the news layer
# (from the saved experiment); the two news analysis models store their own (egx_mi.models.news_models_daily).
CompareModel = Literal["sentiment", "analysis", "newsOnly"]
COMPARE_RUNS = {"sentiment": MODEL_LABEL, "analysis": "C_price_news_analysis_risk_ranker",
                "newsOnly": "D_news_only_risk_ranker"}
COMPARE_PROVENANCE = {
    "sentiment": COMPARE,
    "analysis": Provenance(kind="real", note="Real walk-forward results: the price-only ranker against the same model with "
                           "six Laya tone features and four JAIS event features (approved articles only) added, on the "
                           "same days.", sources=["PostgreSQL: model_runs, predictions", "Laya output", "JAIS LLM events"]),
    "newsOnly": Provenance(kind="real", note="Real walk-forward results: the price-only ranker against a model that learns "
                           "from news alone (six Laya tone and four JAIS event features, no prices), on the same days.",
                           sources=["PostgreSQL: model_runs, predictions", "Laya output", "JAIS LLM events"]),
}


@router.get("/compare")
def compare(conn: Connection, model: CompareModel = "sentiment") -> CompareEnvelope:
    """The price model against one tested model: scores and the days available."""
    row = conn.execute("SELECT (config->'compare')::jsonb - 'days'::text AS c FROM model_runs WHERE model_label = %s "
                       "ORDER BY run_id DESC LIMIT 1", (COMPARE_RUNS[model],)).fetchone()
    if row is None or row["c"] is None:
        raise HTTPException(status_code=404, detail="No model comparison is loaded.")
    return CompareEnvelope(provenance=COMPARE_PROVENANCE[model], data=row["c"])


@router.get("/compare/{date}")
def compare_day(date: dt.date, conn: Connection, model: CompareModel = "sentiment") -> CompareDayEnvelope:
    """One tested model's ranking of one day, beside the price model's."""
    row = conn.execute("SELECT config->'compare'->'days'->%s AS d FROM model_runs WHERE model_label = %s "
                       "ORDER BY run_id DESC LIMIT 1", (date.isoformat(), COMPARE_RUNS[model])).fetchone()
    if row is None or row["d"] is None:
        raise HTTPException(status_code=404, detail=f"No ranking for {date}.")
    return CompareDayEnvelope(provenance=COMPARE_PROVENANCE[model], data=CompareDay(date=date, rows=row["d"]))


@router.get("/guardrails")
def guardrails(conn: Connection) -> GuardrailsEnvelope:
    """NLP quality: the Evaluation Layer's G1-G8 results on the POC news."""
    c = _part(conn, ["guardrails"])
    if c["guardrails"] is None:
        raise HTTPException(status_code=404, detail="No guardrail run is loaded.")
    return GuardrailsEnvelope(provenance=GUARDRAILS, data=c["guardrails"])


_FEED: dict[int, list[dict]] = {}


def _feed(conn) -> list[dict]:
    row = conn.execute("SELECT run_id FROM model_runs WHERE model_label = %s ORDER BY run_id DESC LIMIT 1",
                       (MODEL_LABEL,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="No news analysis is loaded.")
    if row["run_id"] not in _FEED:
        feed = conn.execute("SELECT config->'feed' AS f FROM model_runs WHERE run_id = %s", (row["run_id"],)).fetchone()
        _FEED.clear()
        _FEED[row["run_id"]] = feed["f"] or []
    return _FEED[row["run_id"]]


@router.get("/feed")
def feed(conn: Connection, q: Annotated[str, Query(max_length=120)] = "", company: str = "",
         sentiment: Polarity | None = None, source: str = "",
         start: Annotated[dt.date | None, Query(alias="from")] = None,
         end: Annotated[dt.date | None, Query(alias="to")] = None, flagged: bool = False, held: bool = False,
         decision: Literal["PASS", "REVIEW", "REJECT"] | None = None,
         page: Annotated[int, Query(ge=1, le=10_000)] = 1,
         pageSize: Annotated[int, Query(ge=1, le=100)] = 25) -> FeedEnvelope:
    """The POC articles, newest first, filtered by company, Laya sentiment, source, session dates, text, and
    guardrail result (flagged: any note or reason; held: held for review; decision: one decision)."""
    rows = _feed(conn)
    needle, company = q.strip().casefold(), company.strip().upper()

    def keep(r: dict, skip: str = "") -> bool:
        return ((skip == "company" or not company or company in r["tickers"])
                and (skip == "sentiment" or sentiment is None or r["sentiment"] == sentiment)
                and (skip == "source" or not source or r["source"] == source)
                and (start is None or r["date"] >= start.isoformat())
                and (end is None or r["date"] <= end.isoformat())
                and (not flagged or bool(r["flags"]))
                and (not held or r["decision"] != "PASS")
                and (skip == "decision" or decision is None or r["decision"] == decision)
                and (not needle or needle in r["title"].casefold() or needle.upper() in r["tickers"]))

    hits = [r for r in rows if keep(r)]
    companies: dict[str, int] = {}
    for r in rows:
        if keep(r, "company"):
            for t in r["tickers"]:
                companies[t] = companies.get(t, 0) + 1
    tone = {s: sum(1 for r in rows if keep(r, "sentiment") and r["sentiment"] == s)
            for s in ("positive", "neutral", "negative")}
    sources: dict[str, int] = {}
    for r in rows:
        if keep(r, "source"):
            sources[r["source"]] = sources.get(r["source"], 0) + 1
    dates = [r["date"] for r in rows]
    first = (page - 1) * pageSize
    return FeedEnvelope(provenance=FEED, data=FeedPage(
        items=hits[first:first + pageSize], total=len(hits), page=page, pageSize=pageSize,
        first=min(dates) if dates else None, last=max(dates) if dates else None,
        facets=FeedFacets(companies=companies, sentiment=tone, sources=sources,
                          flagged=sum(1 for r in hits if r["flags"]),
                          held=sum(1 for r in hits if r["decision"] != "PASS"),
                          decisions={d: sum(1 for r in rows if keep(r, "decision") and r["decision"] == d)
                                     for d in ("PASS", "REVIEW", "REJECT")})))


@router.get("/companies/{ticker}")
def company(ticker: str, conn: Connection) -> CompanyEnvelope:
    row = conn.execute(
        "SELECT config->'details'->%(t)s AS d, config->'companies' AS companies, config->>'llmProvenance' AS llm "
        "FROM model_runs WHERE model_label = %(label)s ORDER BY run_id DESC LIMIT 1",
        {"t": ticker.upper(), "label": MODEL_LABEL}).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="No news analysis is loaded.")
    summary = next((c for c in row["companies"] if c["ticker"] == ticker.upper()), None)
    if row["d"] is None or summary is None:
        raise HTTPException(status_code=404, detail=f"No news analysis for {ticker}.")
    return CompanyEnvelope(provenance=MIXED, data=CompanyDetail(company=summary, blocks=_blocks(row["llm"]), **row["d"]))


Disagreement.model_rebuild()
