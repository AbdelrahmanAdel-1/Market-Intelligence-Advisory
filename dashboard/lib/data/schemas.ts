/**
 * Zod schemas = the contract between the UI and any data source.
 *
 * The mock adapter and a future FastAPI adapter must both return values that pass
 * these schemas. The http adapter parses every response with them, so a backend
 * change that breaks the contract fails loudly instead of rendering wrong numbers.
 *
 * Conventions
 *  - Dates are ISO strings: `YYYY-MM-DD` for sessions, full ISO-8601 UTC for timestamps.
 *  - "No news" is `null`, never 0 (CLAUDE.md data rule 2).
 *  - Every response is wrapped in an envelope carrying its provenance.
 */
import { z } from "zod";

// ── primitives ───────────────────────────────────────────────────────────────
export const IsoDate = z.string().regex(/^\d{4}-\d{2}-\d{2}$/);
export const IsoDateTime = z.string();
export const Ticker = z.string().min(1);

export const Provenance = z.object({
  kind: z.enum(["real", "illustrative", "mixed"]),
  /** Short human-readable note shown in the provenance tag tooltip. */
  note: z.string(),
  sources: z.array(z.string()).default([]),
});
export type Provenance = z.infer<typeof Provenance>;

export function envelope<T extends z.ZodTypeAny>(data: T) {
  return z.object({ data, provenance: Provenance });
}

// ── news (REAL) ──────────────────────────────────────────────────────────────
export const SourceCode = z.enum(["amwal", "almal"]);
export type SourceCode = z.infer<typeof SourceCode>;

/** How a company was linked to an article, strongest first. */
export const MatchCode = z.enum(["verified", "title", "title_review", "body_review", "alias"]);
export type MatchCode = z.infer<typeof MatchCode>;

export const ArticleCompany = z.object({
  ticker: Ticker,
  name: z.string(),
  id: z.string(),
  match: MatchCode,
});
export type ArticleCompany = z.infer<typeof ArticleCompany>;

export const Article = z.object({
  id: z.string(),
  source: SourceCode,
  title: z.string(),
  publishedAtUtc: IsoDateTime,
  /** First EGX session the article can affect (point-in-time key). */
  sessionDate: IsoDate,
  companies: z.array(ArticleCompany),
  flags: z.array(z.string()),
});
export type Article = z.infer<typeof Article>;

export const ArticleDetail = Article.extend({
  excerpt: z.string(),
  url: z.string().url(),
});
export type ArticleDetail = z.infer<typeof ArticleDetail>;

// ── NLP layer (ILLUSTRATIVE until Laya/Qwen run) ─────────────────────────────
export const Route = z.enum(["PASS", "REVIEW", "REJECT"]);
export type Route = z.infer<typeof Route>;

export const GateId = z.enum(["G1", "G2", "G3", "G4", "G5", "G6", "G7", "G8"]);
export type GateId = z.infer<typeof GateId>;

export const SentimentLabel = z.enum(["positive", "neutral", "negative"]);
export type SentimentLabel = z.infer<typeof SentimentLabel>;

export const EventType = z.enum([
  "earnings",
  "financing",
  "transaction",
  "contract",
  "regulatory",
  "dividend",
  "management",
  "macro",
  "other",
]);
export type EventType = z.infer<typeof EventType>;

export const Direction = z.enum(["positive", "negative", "mixed", "unclear"]);
export const Horizon = z.enum(["short", "medium", "long"]);
export const Scope = z.enum(["firm", "competitor", "sector", "market"]);

/** One article–company record after Laya + Qwen + guardrails. */
export const NlpRecord = z.object({
  articleId: z.string(),
  ticker: Ticker,
  sessionDate: IsoDate,
  probs: z.object({ positive: z.number(), neutral: z.number(), negative: z.number() }),
  label: SentimentLabel,
  /** positive − negative probability, in [−1, 1]. */
  score: z.number(),
  confidence: z.number(),
  event: z.object({ type: EventType, scope: Scope, direction: Direction, horizon: Horizon }),
  route: Route,
  failedGates: z.array(GateId),
});
export type NlpRecord = z.infer<typeof NlpRecord>;

/** Article plus its per-company NLP records (records are illustrative). */
export const ArticleWithNlp = ArticleDetail.extend({ nlp: z.array(NlpRecord) });
export type ArticleWithNlp = z.infer<typeof ArticleWithNlp>;

export const ArticleQuery = z.object({
  q: z.string().optional(),
  source: SourceCode.optional(),
  ticker: Ticker.optional(),
  from: IsoDate.optional(),
  to: IsoDate.optional(),
  sentiment: SentimentLabel.optional(),
  event: EventType.optional(),
  route: Route.optional(),
  tagged: z.enum(["any", "tagged", "untagged"]).optional(),
  page: z.number().int().min(1).default(1),
  pageSize: z.number().int().min(1).max(100).default(50),
});
export type ArticleQuery = z.input<typeof ArticleQuery>;

export const ArticlePage = z.object({
  items: z.array(ArticleWithNlp),
  total: z.number().int(),
  page: z.number().int(),
  pageSize: z.number().int(),
});
export type ArticlePage = z.infer<typeof ArticlePage>;

// ── companies & universe ─────────────────────────────────────────────────────
export const Sector = z.string();

export const CompanySummary = z.object({
  id: z.string(),
  ticker: Ticker,
  isin: z.string().nullable(),
  nameEn: z.string().nullable(),
  nameAr: z.string().nullable(),
  /** Illustrative until the security master is wired. */
  sector: Sector,
  articlesTotal: z.number().int(),
  articlesVerified: z.number().int(),
  articlesAliasDerived: z.number().int(),
  firstArticle: IsoDateTime.nullable(),
  lastArticle: IsoDateTime.nullable(),
  /** Real index-review snapshots in which the company was tagged. */
  indexSnapshots: z.array(z.string()),
});
export type CompanySummary = z.infer<typeof CompanySummary>;

// ── calendar ────────────────────────────────────────────────────────────────
export const Split = z.enum(["train", "test"]);
export type Split = z.infer<typeof Split>;

export const Rebalance = z.object({
  date: IsoDate,
  index: z.number().int(),
  split: Split,
  /** 1–4 for test folds, 0 for training. */
  fold: z.number().int(),
});
export type Rebalance = z.infer<typeof Rebalance>;

export const ModelId = z.enum(["lambdamart", "listnet"]);
export type ModelId = z.infer<typeof ModelId>;

export const PeriodId = z.enum(["test", "fold1", "fold2", "fold3", "fold4", "train"]);
export type PeriodId = z.infer<typeof PeriodId>;

export const AppMeta = z.object({
  rebalances: z.array(Rebalance),
  defaultAsOf: IsoDate,
  defaultK: z.number().int(),
  kOptions: z.array(z.number().int()),
  models: z.array(z.object({ id: ModelId, label: z.string() })),
  periods: z.array(z.object({ id: PeriodId, label: z.string(), from: IsoDate, to: IsoDate })),
  newsRange: z.object({ from: IsoDate, to: IsoDate }),
  counts: z.object({ articles: z.number().int(), companies: z.number().int(), sources: z.number().int() }),
});
export type AppMeta = z.infer<typeof AppMeta>;

// ── features, rankings, explainability (ILLUSTRATIVE) ───────────────────────
export const FeatureGroup = z.enum(["price", "news"]);
export type FeatureGroup = z.infer<typeof FeatureGroup>;

export const FeatureDef = z.object({
  id: z.string(),
  label: z.string(),
  group: FeatureGroup,
  family: z.string(),
  description: z.string(),
});
export type FeatureDef = z.infer<typeof FeatureDef>;

export const RankingRow = z.object({
  ticker: Ticker,
  name: z.string(),
  nameAr: z.string().nullable(),
  sector: Sector,
  inEgx30: z.boolean(),
  scoreQuant: z.number(),
  scoreNews: z.number(),
  rankQuant: z.number().int(),
  rankNews: z.number().int(),
  /** rankQuant − rankNews: positive = moved up when news was added. */
  rankDelta: z.number().int(),
  newsCount: z.number().int(),
  sentimentAvg: z.number().nullable(),
  inPortfolio: z.boolean(),
});
export type RankingRow = z.infer<typeof RankingRow>;

export const RankingSnapshot = z.object({
  asOf: IsoDate,
  model: ModelId,
  k: z.number().int(),
  members: z.number().int(),
  rows: z.array(RankingRow),
});
export type RankingSnapshot = z.infer<typeof RankingSnapshot>;

export const Interval = z.object({ value: z.number(), lo: z.number(), hi: z.number() });
export type Interval = z.infer<typeof Interval>;

export const StrategyId = z.enum(["egx30", "quant", "news"]);
export type StrategyId = z.infer<typeof StrategyId>;

export const StrategyMetrics = z.object({
  annReturn: z.number().nullable(),
  sharpe: z.number().nullable(),
  maxDrawdown: z.number().nullable(),
  rankIc: z.number().nullable(),
  ndcg30: z.number().nullable(),
  turnover: z.number().nullable(),
  hitRate: z.number().nullable(),
});
export type StrategyMetrics = z.infer<typeof StrategyMetrics>;

export const BacktestResult = z.object({
  period: PeriodId,
  model: ModelId,
  k: z.number().int(),
  rebalances: z.array(Rebalance),
  /** Daily cumulative return (0 = start) per strategy. */
  curve: z.array(z.object({ date: IsoDate, egx30: z.number(), quant: z.number(), news: z.number() })),
  drawdown: z.array(z.object({ date: IsoDate, egx30: z.number(), quant: z.number(), news: z.number() })),
  /** Holding-period return per rebalance, per strategy. */
  perRebalance: z.array(
    z.object({ date: IsoDate, fold: z.number().int(), egx30: z.number(), quant: z.number(), news: z.number() }),
  ),
  metrics: z.object({ egx30: StrategyMetrics, quant: StrategyMetrics, news: StrategyMetrics }),
  /** News contribution (news − quant) with 95% block-bootstrap CI. */
  delta: z.object({
    annReturn: Interval,
    sharpe: Interval,
    maxDrawdown: Interval,
    rankIc: Interval,
    ndcg30: Interval,
    turnover: Interval,
  }),
  winRate: z.object({ wins: z.number().int(), total: z.number().int() }),
  bootstrap: z.object({ resamples: z.number().int(), blockLength: z.number().int(), seed: z.number().int() }),
});
export type BacktestResult = z.infer<typeof BacktestResult>;

export const RankMover = z.object({
  ticker: Ticker,
  name: z.string(),
  nameAr: z.string().nullable(),
  rankQuant: z.number().int(),
  rankNews: z.number().int(),
  rankDelta: z.number().int(),
  sentAvg: z.number().nullable(),
  sentTrend: z.number().nullable(),
  sentShock: z.number().nullable(),
  newsCount: z.number().int(),
  /** PASS articles (point-in-time, before asOf) that drive the news features. */
  drivers: z.array(
    z.object({
      articleId: z.string(),
      title: z.string(),
      source: SourceCode,
      sessionDate: IsoDate,
      url: z.string(),
      score: z.number(),
      event: EventType,
    }),
  ),
});
export type RankMover = z.infer<typeof RankMover>;

export const ImportanceItem = z.object({ feature: z.string(), group: FeatureGroup, value: z.number() });

export const ExplainabilityResult = z.object({
  model: ModelId,
  measure: z.enum(["shap", "gain"]),
  features: z.array(FeatureDef),
  global: z.array(ImportanceItem),
  groupShare: z.array(z.object({ label: z.string(), price: z.number(), news: z.number() })),
  overTime: z.array(z.object({ date: IsoDate, split: Split, values: z.record(z.string(), z.number()) })),
  ablation: z.array(
    z.object({
      group: z.string(),
      label: z.string(),
      kind: FeatureGroup,
      ndcg30: Interval,
      sharpe: Interval,
      rankIc: Interval,
    }),
  ),
});
export type ExplainabilityResult = z.infer<typeof ExplainabilityResult>;

export const ShapWaterfall = z.object({
  ticker: Ticker,
  name: z.string(),
  asOf: IsoDate,
  model: ModelId,
  rank: z.number().int(),
  members: z.number().int(),
  base: z.number(),
  score: z.number(),
  contributions: z.array(
    z.object({
      feature: z.string(),
      label: z.string(),
      group: FeatureGroup,
      /** Raw feature value; null = no news (not neutral). */
      value: z.number().nullable(),
      shap: z.number(),
    }),
  ),
  articles: z.array(
    z.object({
      articleId: z.string(),
      title: z.string(),
      source: SourceCode,
      sessionDate: IsoDate,
      url: z.string(),
      route: Route,
      score: z.number(),
    }),
  ),
});
export type ShapWaterfall = z.infer<typeof ShapWaterfall>;

// ── company detail ──────────────────────────────────────────────────────────
export const CompanyTimeseries = z.object({
  ticker: Ticker,
  prices: z.array(z.object({ date: IsoDate, open: z.number(), high: z.number(), low: z.number(), close: z.number() })),
  newsSessions: z.array(z.object({ date: IsoDate, count: z.number().int(), pass: z.number().int() })),
  sentiment: z.array(
    z.object({ date: IsoDate, avg: z.number().nullable(), trend: z.number().nullable(), shock: z.number().nullable() }),
  ),
  events: z.array(
    z.object({ date: IsoDate, articleId: z.string(), type: EventType, direction: Direction, horizon: Horizon }),
  ),
  rankHistory: z.array(z.object({ date: IsoDate, rankQuant: z.number().int().nullable(), rankNews: z.number().int().nullable(), members: z.number().int() })),
});
export type CompanyTimeseries = z.infer<typeof CompanyTimeseries>;

// ── overview ────────────────────────────────────────────────────────────────
export const OverviewResult = z.object({
  asOf: IsoDate,
  portfolioReturn: z.number(),
  benchmarkReturn: z.number(),
  /**
   * News effect on annualised return over the holding periods COMPLETED by asOf (point-in-time:
   * no look-ahead). Null when fewer than 3 periods have completed.
   */
  newsEdge: Interval.nullable(),
  /** Number of completed holding periods behind newsEdge, and the split they come from. */
  newsEdgeRebalances: z.number().int(),
  split: Split,
  /** Cumulative-return start (first session of the split). */
  since: IsoDate,
  passRate: z.number(),
  articlesThisPeriod: z.number().int(),
  articlesPriorPeriod: z.number().int(),
  articlesMonthly: z.array(z.object({ month: z.string(), count: z.number().int() })),
  signals: z.array(
    z.object({
      articleId: z.string(),
      ticker: Ticker,
      title: z.string(),
      source: SourceCode,
      sessionDate: IsoDate,
      event: EventType,
      direction: Direction,
      score: z.number(),
    }),
  ),
  heat: z.object({
    weeks: z.array(IsoDate),
    rows: z.array(
      z.object({ sector: z.string(), cells: z.array(z.object({ avg: z.number().nullable(), count: z.number().int() })) }),
    ),
  }),
});
export type OverviewResult = z.infer<typeof OverviewResult>;

// ── NLP quality (ILLUSTRATIVE) ──────────────────────────────────────────────
export const QualityMetric = z.object({
  id: z.string(),
  label: z.string(),
  value: Interval,
  /** Pass condition from the project overview. */
  threshold: z.number(),
  comparator: z.enum([">=", "<="]),
  conditionText: z.string(),
  format: z.enum(["ratio", "percent", "kappa"]),
});
export type QualityMetric = z.infer<typeof QualityMetric>;

export const NlpQualityResult = z.object({
  laya: z.array(QualityMetric),
  qwenFields: z.array(z.object({ field: z.string(), metric: z.enum(["macro-F1", "κ"]), value: Interval, humanParity: z.number() })),
  evidence: QualityMetric,
  calibration: z.object({
    ece: z.object({ before: z.number(), after: z.number() }),
    brier: z.object({ before: z.number(), after: z.number() }),
    bins: z.array(z.object({ confidence: z.number(), before: z.number(), after: z.number(), count: z.number().int() })),
    eceMetric: QualityMetric,
  }),
  riskCoverage: z.object({
    tau: z.number(),
    curve: z.array(z.object({ tau: z.number(), coverage: z.number(), risk: z.number(), precision: z.number() })),
    precisionMetric: QualityMetric,
  }),
  gates: z.array(z.object({ id: GateId, label: z.string(), description: z.string(), passRate: z.number() })),
  routes: z.object({
    total: z.object({ PASS: z.number().int(), REVIEW: z.number().int(), REJECT: z.number().int() }),
    monthly: z.array(z.object({ month: z.string(), PASS: z.number().int(), REVIEW: z.number().int(), REJECT: z.number().int() })),
  }),
});
export type NlpQualityResult = z.infer<typeof NlpQualityResult>;

// ── watchlists and alerts ───────────────────────────────────────────────────
/** One company at a rebalance, for watchlist rows and alert previews (point-in-time). */
export const WatchSummary = z.object({
  ticker: Ticker,
  name: z.string(),
  nameAr: z.string().nullable(),
  /** Closes for the last ~60 sessions up to the as-of date (illustrative prices). */
  closes: z.array(z.number()),
  /** Quant+NLP rank at the as-of rebalance; null when not an EGX100 member that day. */
  rank: z.number().int().nullable(),
  /** Rank at the previous rebalance; null when not a member then (or no previous rebalance). */
  rankPrev: z.number().int().nullable(),
  /** Sentiment shock at the as-of date from PASS records; null when there is no PASS news (not 0). */
  sentShock: z.number().nullable(),
  /** PASS article–company records in sessions after the previous rebalance, up to the as-of date. */
  passSincePrev: z.number().int(),
  /** Latest session with a linked article on or before the as-of date (real). */
  lastNewsSession: IsoDate.nullable(),
});
export type WatchSummary = z.infer<typeof WatchSummary>;

export const WatchSummaries = z.object({
  asOf: IsoDate,
  prevAsOf: IsoDate.nullable(),
  members: z.number().int(),
  rows: z.array(WatchSummary),
});
export type WatchSummaries = z.infer<typeof WatchSummaries>;

// ── data & universe ─────────────────────────────────────────────────────────
export const UniverseResult = z.object({
  reviews: z.array(
    z.object({
      label: z.string(),
      from: IsoDate,
      to: IsoDate,
      egx100: z.array(z.object({ ticker: Ticker, source: z.enum(["snapshot", "generated"]) })),
      egx30: z.array(Ticker),
    }),
  ),
  securityMaster: z.object({ securities: z.number().int(), priceRows: z.number().int(), egx30Days: z.number().int(), source: z.string() }),
});
export type UniverseResult = z.infer<typeof UniverseResult>;

export const CoverageResult = z.object({
  months: z.array(z.string()),
  bySource: z.record(SourceCode, z.array(z.number().int())),
  byCompany: z.array(
    z.object({ ticker: Ticker, name: z.string(), verified: z.array(z.number().int()), aliasDerived: z.array(z.number().int()) }),
  ),
});
export type CoverageResult = z.infer<typeof CoverageResult>;

const Counts = z.record(z.string(), z.number().int());

/** The real preprocessing report (scripts/prepare_data.py → prep-report.json). */
export const DataQualityReport = z.object({
  rawRecords: z.number().int(),
  rawBySource: Counts,
  droppedMissingDate: z.number().int(),
  urlDuplicatesMerged: z.number().int(),
  bodyHashDuplicatesRemoved: z.number().int(),
  uniqueArticles: z.number().int(),
  uniqueBySource: Counts,
  emptyBodyArticles: z.number().int(),
  dateRangeUtc: z.tuple([IsoDateTime, IsoDateTime]),
  months: z.number().int(),
  articlesWithCompanies: z.number().int(),
  articlesAliasTagged: z.number().int(),
  aliasLinksAdded: z.number().int(),
  aliasDictionarySize: z.number().int(),
  aliasStoplist: z.array(z.string()),
  companyLinksByMatchLevel: Counts,
  distinctCompanies: z.number().int(),
  almalBodyStatus: Counts,
  almalQualityFlags: Counts,
  sessionRule: z.string(),
  rightsNote: z.string(),
  generatedAtUtc: IsoDateTime,
});
export type DataQualityReport = z.infer<typeof DataQualityReport>;

// ── walk-forward ranking results (REAL — only from the results API / PostgreSQL) ──
// Mirrors src/egx_mi/api/schemas.py. Model A (LambdaMART, price features only) ranking the
// 15 PoC companies on each evaluation date. Never generated: there is no mock for these.
export const RankingStage = z.enum(["development", "lockbox"]);
export type RankingStage = z.infer<typeof RankingStage>;

const MaybeNumber = z.number().nullable();
const MaybeCount = z.number().int().nullable();

/** Daily values of one metric summarized over a round; undefined days are counted, never dropped. */
export const MetricStats = z.object({
  mean: MaybeNumber,
  std: MaybeNumber,
  tStat: MaybeNumber,
  positiveShare: MaybeNumber,
  definedDates: MaybeCount,
  undefinedDates: MaybeCount,
});
export type MetricStats = z.infer<typeof MetricStats>;

export const CorrelationStats = MetricStats.extend({ ir: MaybeNumber });
export type CorrelationStats = z.infer<typeof CorrelationStats>;

/** One walk-forward round, or the stage mean row (isMean; counts, t-stats and standard deviations are null there). */
export const RankingRoundSummary = z.object({
  round: z.number().int().nullable(),
  label: z.string(),
  isMean: z.boolean(),
  runId: MaybeCount,
  firstDate: IsoDate.nullable(),
  lastDate: IsoDate.nullable(),
  nDates: MaybeCount,
  nObservations: MaybeCount,
  modelIterations: MaybeCount,
  ndcgAt3: MaybeNumber,
  ndcgAt5: MaybeNumber,
  ndcgAt10: MaybeNumber,
  ic: CorrelationStats,
  rankIc: CorrelationStats,
  icReturn: CorrelationStats,
  rankIcReturn: CorrelationStats,
  spreadTarget: MetricStats,
  spreadReturn: MetricStats,
  spreadTargetTieAware: MetricStats,
  spreadReturnTieAware: MetricStats,
  top3MeanTarget: MaybeNumber,
  bottom3MeanTarget: MaybeNumber,
  top3MeanReturn: MaybeNumber,
  bottom3MeanReturn: MaybeNumber,
  minDistinctScores: MaybeCount,
  top3BoundaryTieDates: MaybeCount,
  bottom3BoundaryTieDates: MaybeCount,
});
export type RankingRoundSummary = z.infer<typeof RankingRoundSummary>;

export const RankingStageResults = z.object({
  stage: RankingStage,
  label: z.string(),
  note: z.string(),
  reportVersion: z.string(),
  loadedAt: IsoDateTime,
  rounds: z.array(RankingRoundSummary),
  mean: RankingRoundSummary.nullable(),
});
export type RankingStageResults = z.infer<typeof RankingStageResults>;

export const RankingResults = z.object({ stages: z.array(RankingStageResults) });
export type RankingResults = z.infer<typeof RankingResults>;

export const RankingDailyMetric = z.object({
  date: IsoDate,
  ndcgAt3: z.number(),
  ndcgAt5: z.number(),
  ndcgAt10: z.number(),
  /** null = undefined (e.g. every score equal), never 0. */
  ic: MaybeNumber,
  rankIc: MaybeNumber,
  icReturn: MaybeNumber,
  rankIcReturn: MaybeNumber,
  nDistinctScores: z.number().int(),
  top3BoundaryTie: z.boolean(),
  bottom3BoundaryTie: z.boolean(),
  top3MeanTarget: z.number(),
  bottom3MeanTarget: z.number(),
  spreadTarget: z.number(),
  spreadTargetTieAware: z.number(),
  top3MeanReturn: z.number(),
  bottom3MeanReturn: z.number(),
  spreadReturn: z.number(),
  spreadReturnTieAware: z.number(),
});
export type RankingDailyMetric = z.infer<typeof RankingDailyMetric>;

export const RankingRoundDetail = z.object({
  stage: RankingStage,
  round: z.number().int(),
  summary: RankingRoundSummary,
  daily: z.array(RankingDailyMetric),
  dates: z.array(IsoDate),
});
export type RankingRoundDetail = z.infer<typeof RankingRoundDetail>;

export const RankedListRow = z.object({
  rank: z.number().int(),
  instrument: z.string(),
  /** Canonical company id (EGXCO_<ISIN>): the join key (data rule 5). */
  companyId: z.string(),
  nameEn: z.string().nullable(),
  nameAr: z.string().nullable(),
  score: z.number(),
  relevanceGrade: z.number().int().min(0).max(4),
  /** Realized outcomes: known only after the target exit, never available on the ranking date. */
  riskAdjustedReturn: z.number(),
  forwardReturn5d: z.number(),
  targetEntryDate: IsoDate.nullable(),
  targetExitDate: IsoDate.nullable(),
  isTop3: z.boolean(),
  isBottom3: z.boolean(),
  scoreTieSize: z.number().int().min(1),
});
export type RankedListRow = z.infer<typeof RankedListRow>;

export const RankedList = z.object({
  stage: RankingStage,
  round: z.number().int(),
  date: IsoDate,
  rows: z.array(RankedListRow),
});
export type RankedList = z.infer<typeof RankedList>;
