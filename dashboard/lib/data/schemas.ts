/**
 * Zod schemas = the contract between the UI and the project API.
 *
 * The http adapter parses every response with them, so a backend change that breaks
 * the contract fails loudly instead of rendering wrong numbers.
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

// ── NLP labels shared by the news pages ─────────────────────────────────────
export const Route = z.enum(["PASS", "REVIEW", "REJECT"]);
export type Route = z.infer<typeof Route>;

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

export const Horizon = z.enum(["short", "medium", "long"]);
// ── shared shapes ───────────────────────────────────────────────────────────
export const Interval = z.object({ value: z.number(), lo: z.number(), hi: z.number() });
export type Interval = z.infer<typeof Interval>;


// ── daily volatility ranking (REAL, from the risk API) ─────────────────────────────
export const RiskLight = z.enum(["red", "yellow", "green"]);
export type RiskLight = z.infer<typeof RiskLight>;

const RiskPeriod = z.object({
  first: IsoDate,
  last: IsoDate,
  dates: z.number().int(),
  ndcgAt3: z.number(),
  randomNdcgAt3: z.number(),
  /** Share of companies that fell more than `largeFall` from a peak within the horizon, by light. */
  largeFallRate: z.record(RiskLight, z.number()),
});

export const RiskSummary = z.object({
  dates: z.array(IsoDate).min(1),
  horizonSessions: z.number().int(),
  largeFall: z.number(),
  development: RiskPeriod,
  finalTest: RiskPeriod,
});
export type RiskSummary = z.infer<typeof RiskSummary>;

/** Every ranking metric (see lib/metrics.ts), scored from the stored ranks against the actual outcome. */
export const MetricId = z.enum(["ndcg_3", "ndcg_5", "ndcg_10", "ndcg_15", "hits_3", "hits_5", "rank_ic", "rank_error"]);
export type MetricId = z.infer<typeof MetricId>;
const MetricScores = z.partialRecord(MetricId, z.number());
const ScorePeriodKey = z.enum(["development", "final_test"]);
export const RiskScorecard = z.object({
  periods: z.array(z.object({ key: ScorePeriodKey, first: IsoDate, last: IsoDate, dates: z.number().int(), scores: MetricScores, random: MetricScores })),
  daily: z.array(z.object({ date: IsoDate, period: ScorePeriodKey.nullable(), scores: MetricScores })),
});
export type RiskScorecard = z.infer<typeof RiskScorecard>;

export const RiskRow = z.object({
  rank: z.number().int(),
  light: RiskLight,
  ticker: Ticker,
  nameEn: z.string().nullable(),
  nameAr: z.string().nullable(),
  /** Financial-English headline, and the figures behind it. */
  reason: z.string(),
  evidence: z.string(),
  /** Standard deviation of daily returns over the last 20 sessions. */
  dailyMove20: z.number().nullable(),
  /** Known only once the horizon has passed; null before that. */
  actualRank: z.number().int().nullable(),
  largestFall: z.number().nullable(),
  score: z.number().nullable().optional(),
});
export type RiskRow = z.infer<typeof RiskRow>;

export const RiskDay = z.object({ date: IsoDate, rows: z.array(RiskRow) });
export type RiskDay = z.infer<typeof RiskDay>;

/** Why each company has its volatility rank on one day. Pushes add up exactly to `fromAverage`. */
export const RiskExplanation = z.object({
  date: IsoDate,
  groups: z.array(z.object({ id: z.string(), label: z.string(), share: z.number() })),
  features: z.array(z.object({ id: z.string(), label: z.string(), unit: z.enum(["pct", "egp", "num", "count"]), group: z.string(), size: z.number() })),
  companies: z.array(
    z.object({
      rank: z.number().int(),
      light: RiskLight,
      ticker: Ticker,
      reason: z.string(),
      evidence: z.string(),
      fromAverage: z.number(),
      // place, value and median are null when the company has no value that day (a news feature without news).
      pushes: z.array(z.object({ feature: z.string(), push: z.number(), place: z.number().int().nullable(), value: z.number().nullable(), median: z.number().nullable() })),
      notes: z.array(z.object({ group: z.string(), headline: z.string(), evidence: z.string() })),
    }),
  ),
});
export type RiskExplanation = z.infer<typeof RiskExplanation>;

// ── news analysis (real research + Laya; LLM events from JAIS, approved articles only) ──
export const Polarity = z.enum(["positive", "neutral", "negative"]);
export type Polarity = z.infer<typeof Polarity>;

const NewsInterval = z.object({
  difference: z.number().nullable(),
  low: z.number().nullable(),
  high: z.number().nullable(),
  p: z.number().nullable(),
  nA: z.number().int(),
  nB: z.number().int(),
});
export type NewsInterval = z.infer<typeof NewsInterval>;

const NewsAgreement = z.object({
  labels: z.array(Polarity),
  matrix: z.array(z.array(z.number().int())),
  pairs: z.number().int(),
  rate: z.number().nullable(),
});
export type NewsAgreement = z.infer<typeof NewsAgreement>;

export const NewsEvent = z.object({
  type: z.string(),
  label: z.string(),
  status: z.string(),
  horizon: z.string(),
  polarity: Polarity,
  intensity: z.number(),
  evidence: z.string(),
  riskSignal: z.boolean(),
  pending: z.boolean(),
});
export type NewsEvent = z.infer<typeof NewsEvent>;

const NewsBlocks = z.object({ research: Provenance, pulse: Provenance, events: Provenance });

export const NewsCompanyRow = z.object({
  ticker: Ticker,
  companyId: z.string(),
  nameEn: z.string().nullable(),
  nameAr: z.string().nullable(),
  latestRank: z.number().int(),
  articles: z.number().int(),
  newsDays: z.number().int(),
  negativeShare: z.number().nullable(),
  pendingEvents: z.number().int(),
  riskSignals: z.number().int(),
});
export type NewsCompanyRow = z.infer<typeof NewsCompanyRow>;

const NewsResearch = z.object({
  period: z.object({ first: IsoDate, last: IsoDate, scoredDates: z.number().int() }),
  horizons: z.array(
    z.object({
      sessions: z.number().int(),
      label: z.string(),
      newsVsNoNews: NewsInterval,
      negativeVsOtherNews: NewsInterval,
      layaBeyondRank: z.object({ r2: z.number(), low: z.number(), high: z.number() }),
      rankBaselineR2: z.number(),
    }),
  ),
  tests: z.array(z.object({ test: z.string(), p: z.number(), holmP: z.number() })),
  smallestHolmP: z.number(),
  calmHalfNextDay: NewsInterval.extend({ riskiest3WithNews: z.number(), riskiest3WithoutNews: z.number() }),
  nextDayStability: z.object({
    firstHalf: z.number().nullable(),
    secondHalf: z.number().nullable(),
    development: z.number().nullable(),
    finalTest: z.number().nullable(),
    leaveOneCompanyOut: z.tuple([z.number(), z.number()]),
  }),
});
export type NewsResearch = z.infer<typeof NewsResearch>;

const LayaProbs = z.object({ label: Polarity, positive: z.number(), neutral: z.number(), negative: z.number() });

export const NewsAnalysis = z.object({
  dates: z.array(IsoDate),
  blocks: NewsBlocks,
  pulse: z.object({
    articles: z.number().int(),
    links: z.number().int(),
    labelCounts: z.record(Polarity, z.number().int()),
    weeks: z.array(z.object({ week: IsoDate, positive: z.number().int(), neutral: z.number().int(), negative: z.number().int() })),
    companies: z.array(z.object({ ticker: Ticker, articles: z.number().int(), negativeShare: z.number(), positiveShare: z.number(), netSentiment: z.number() })),
    latest: z.array(z.object({ date: IsoDate, ticker: Ticker, title: z.string(), url: z.string(), label: Polarity })).default([]),
  }),
  coverage: z.object({ months: z.array(z.string()), rows: z.array(z.object({ ticker: Ticker, counts: z.array(z.number().int()) })) }),
  events: z.object({
    /** How much of the LLM output the numbers rest on (null on older runs). */
    scope: z.object({
      kind: z.enum(["real", "illustrative"]), source: z.string(), model: z.string().nullable(),
      articles: z.number().int(), articlesWithEvents: z.number().int(), records: z.number().int(), recordsOnCompanies: z.number().int(),
      usedArticles: z.number().int(), usedRecords: z.number().int(), heldArticlesWithEvents: z.number().int(), approvedOnly: z.boolean(),
    }).nullable().default(null),
    eventRows: z.number().int(),
    types: z.array(z.object({ type: z.string(), label: z.string(), count: z.number().int(), positive: z.number().int(), neutral: z.number().int(), negative: z.number().int() })),
    statuses: z.array(z.object({ status: z.string(), count: z.number().int() })),
    agreement: NewsAgreement,
    pending: z.array(NewsEvent.extend({ date: IsoDate, ticker: Ticker, articleId: z.string(), url: z.string().nullable() })),
  }),
  monthlyEvents: z.object({
    series: z.array(z.object({ key: z.string(), label: z.string() })),
    months: z.array(z.record(z.string(), z.union([z.string(), z.number()]))),
  }),
  disagreements: z.array(z.object({ date: IsoDate, ticker: Ticker, title: z.string(), url: z.string(), laya: LayaProbs, llmPolarity: Polarity, events: z.array(NewsEvent) })),
  companies: z.array(NewsCompanyRow),
});
export type NewsAnalysis = z.infer<typeof NewsAnalysis>;

export const NewsCompany = z.object({
  company: NewsCompanyRow,
  blocks: NewsBlocks,
  days: z.array(
    z.object({
      date: IsoDate,
      rank: z.number().int(),
      actualRank: z.number().int().nullable(),
      nextDayRank: z.number().int().nullable(),
      articles: z.number().int(),
      netSentiment: z.number().nullable(),
      events: z.number().int(),
      eventSentiment: z.number().nullable(),
      pending: z.number().int(),
      riskSignals: z.number().int(),
    }),
  ),
  articles: z.array(
    z.object({
      id: z.string(),
      date: IsoDate,
      source: z.string(),
      title: z.string(),
      url: z.string(),
      laya: z.object({ label: Polarity, positive: z.number(), neutral: z.number(), negative: z.number() }),
      llmPolarity: Polarity.nullable(),
      /** The Evaluation Layer's decision; a held article's events are shown but feed no number. */
      decision: z.enum(["PASS", "REVIEW", "REJECT"]).nullable().default(null),
      events: z.array(NewsEvent),
    }),
  ),
  profile: z.object({
    articles: z.number().int(),
    newsDays: z.number().int(),
    negativeShare: z.number().nullable(),
    events: z.number().int(),
    pendingEvents: z.number().int(),
    riskSignals: z.number().int(),
    eventTypes: z.array(z.object({ type: z.string(), label: z.string(), count: z.number().int() })),
    agreement: NewsAgreement,
    calmNewsDays: z.number().int(),
    calmNewsNextDayRiskiest3: z.number().nullable(),
    calmQuietNextDayRiskiest3: z.number().nullable(),
  }),
});
export type NewsCompany = z.infer<typeof NewsCompany>;

const Measure = z.object({ difference: z.number().nullable(), low: z.number().nullable(), high: z.number().nullable(), p: z.number().nullable(), n: z.number().int() });
export type NewsMeasure = z.infer<typeof Measure>;
const Reaction = z.object({ group: z.string(), companyDays: z.number().int(), measures: z.record(z.string(), Measure) });
export type NewsReaction = z.infer<typeof Reaction>;

export const NewsMarket = z.object({
  blocks: NewsBlocks,
  measures: z.array(z.object({ key: z.string(), label: z.string() })),
  noNewsDays: z.number().int(),
  reactionTone: z.array(Reaction),
  reactionEvents: z.array(Reaction),
  jumpRule: z.object({ places: z.number().int(), sessions: z.number().int() }),
  jumpRates: z.array(z.object({ condition: z.string(), jumps: z.number().int(), jumpRate: z.number().nullable(), low: z.number(), high: z.number(), baseRate: z.number() })),
  jumps: z.array(
    z.object({
      date: IsoDate, ticker: Ticker, rankBefore: z.number().int(), rank: z.number().int(), articles: z.number().int(),
      negative: z.number().int(), events: z.number().int(), riskSignals: z.number().int(),
      headlines: z.array(z.object({ title: z.string(), url: z.string(), label: Polarity, date: IsoDate })),
    }),
  ),
  correlations: z.array(z.object({ label: z.string(), x: z.string(), y: z.string(), kind: z.enum(["real", "llm"]), r: z.number().nullable(), low: z.number().nullable(), high: z.number().nullable(), n: z.number().int() })),
  weeks: z.array(z.object({ week: IsoDate, articles: z.number().int(), volatility: z.number(), negativeShare: z.number().nullable() })),
});
export type NewsMarket = z.infer<typeof NewsMarket>;

const AblationArm = z.object({ arm: z.string(), added: z.string().nullable(), ndcgAt3: z.number(), difference: z.number().nullable(), low: z.number().nullable(), high: z.number().nullable() });
export type AblationArm = z.infer<typeof AblationArm>;

export const NewsValue = z.object({
  blocks: NewsBlocks,
  research: NewsResearch,
  llmResidual: z.array(z.object({ sessions: z.number().int(), test: z.string(), difference: z.number().nullable(), low: z.number().nullable(), high: z.number().nullable(), p: z.number().nullable(), nA: z.number().int(), nB: z.number().int(), holmP: z.number().nullable().default(null) })),
  /** The planned LLM residual check (v3): how many tests, the smallest corrected p-value, and f(JAIS) beyond the rank baseline. */
  llmResidualSummary: z.object({
    tests: z.number().int(), smallestHolmP: z.number(), approvedArticles: z.number().int(), eventDays: z.number().int(),
    beyondRank: z.array(z.object({ sessions: z.number().int(), r2: z.number(), low: z.number(), high: z.number() })),
  }).nullable().default(null),
  ablation: z.object({
    rule: z.string(),
    runs: z.array(z.object({ key: z.string(), label: z.string(), chosen: z.string(), passing: z.array(z.string()), randomNdcgAt3: z.number(), newsCoverage: z.number(), development: z.array(AblationArm), finalTest: z.array(AblationArm) })),
  }),
  screening: z.object({
    from: IsoDate, to: IsoDate, sessions: z.number().int(), thresholds: z.record(z.string(), z.number()),
    rows: z.array(z.object({
      ticker: Ticker, rank: z.number().int(), articles: z.number().int(), negativeShare: z.number().nullable(), netSentiment: z.number().nullable(),
      pendingEvents: z.number().int(), positiveStrong: z.number().int(), riskSignals: z.number().int(),
      flagNegative: z.boolean(), flagPending: z.boolean(), flagPositive: z.boolean(),
    })),
  }),
});
export type NewsValue = z.infer<typeof NewsValue>;

export const NewsContext = z.object({
  date: IsoDate,
  blocks: NewsBlocks,
  companies: z.record(z.string(), z.object({
    articles5: z.number().int(),
    net5: z.number().nullable(),
    latestEvent: z.object({ date: IsoDate, label: z.string(), status: z.string(), polarity: Polarity, riskSignal: z.boolean() }).nullable(),
  })),
});
export type NewsContext = z.infer<typeof NewsContext>;

const ComparePeriod = z.object({
  key: z.string(), label: z.string(), first: IsoDate, last: IsoDate, dates: z.number().int(),
  randomScore: z.number(), priceScore: z.number(), newsScore: z.number(),
  difference: z.number(), low: z.number(), high: z.number(),
  daysBetter: z.number(), daysSame: z.number(), daysWorse: z.number(), top3Changed: z.number(), meanRankChange: z.number(),
  /** Every metric; difference = price + sentiment minus price; better / worse days from the sentiment model's side. */
  metrics: z.partialRecord(MetricId, z.object({
    price: z.number(), news: z.number(), random: z.number(), difference: z.number(), low: z.number(), high: z.number(),
    daysBetter: z.number(), daysSame: z.number(), daysWorse: z.number(),
  })).default({}),
});
export type ComparePeriod = z.infer<typeof ComparePeriod>;

/** Price model vs price + sentiment model (the sentiment experiment), on days whose outcome is known. */
export const ModelCompare = z.object({
  arm: z.string(),
  features: z.array(z.string()),
  dates: z.array(IsoDate),
  periods: z.array(ComparePeriod),
  daily: z.array(z.object({
    date: IsoDate, period: z.string(), price: z.number(), news: z.number(), top3Changed: z.boolean(), companiesWithNews: z.number().int(),
    /** metric → [price, price + sentiment] */
    scores: z.partialRecord(MetricId, z.tuple([z.number(), z.number()])).default({}),
  })).default([]),
});
export type ModelCompare = z.infer<typeof ModelCompare>;

export const ModelCompareDay = z.object({
  date: IsoDate,
  rows: z.array(z.object({ ticker: Ticker, rank: z.number().int(), priceRank: z.number().int(), actualRank: z.number().int().nullable(), hadNews: z.boolean(), period: z.string() })),
});
export type ModelCompareDay = z.infer<typeof ModelCompareDay>;

// ── NLP quality: the Evaluation Layer's guardrails G1–G8 (real run on the POC news) ──────────────
const Decision = z.enum(["PASS", "REVIEW", "REJECT"]);
export const GuardrailResult = z.object({
  id: z.string(),
  name: z.string(),
  checks: z.string(),
  role: z.enum(["blocks", "flags", "disabled", "logs"]),
  appliesTo: z.enum(["every", "events", "none"]),
  counts: z.object({ passed: z.number().int(), warning: z.number().int(), failed: z.number().int(), notApplicable: z.number().int(), skipped: z.number().int(), notEvaluated: z.number().int(), error: z.number().int().default(0) }),
  findings: z.array(z.object({ code: z.string(), label: z.string(), meaning: z.string(), count: z.number().int(), holds: z.boolean().default(false) })),
});
export type GuardrailResult = z.infer<typeof GuardrailResult>;

const GuardrailExample = z.object({
  id: z.string(), date: IsoDate, title: z.string(), url: z.string(), tickers: z.array(Ticker), sentiment: Polarity,
  code: z.string(), methods: z.record(z.string(), Polarity.nullable()), topProbability: z.number().nullable(),
});
export type GuardrailExample = z.infer<typeof GuardrailExample>;

/** An article the Evaluation Layer held back (REVIEW or REJECT), with why and who fixes it. */
const GuardrailHeld = z.object({
  id: z.string(), date: IsoDate, publishedAt: z.string(), title: z.string(), url: z.string(), tickers: z.array(Ticker), sentiment: Polarity,
  decision: Decision, codes: z.array(z.string()), labels: z.array(z.string()), sessionClose: z.string().nullable(), fixedBy: z.string().nullable(),
  /** noEvent: the LLM gave no event and its run can't confirm it finished; problem: a check found something. */
  reviewGroup: z.enum(["noEvent", "problem"]).nullable().default(null),
});
export type GuardrailHeld = z.infer<typeof GuardrailHeld>;

export const Guardrails = z.object({
  run: z.object({
    runId: z.string(), configVersion: z.string(), schemaVersion: z.string(), unifiedOutput: z.string(), layaRequired: z.boolean(),
    calendar: z.string(),
    aliases: z.object({ usable_aliases: z.number().int(), companies: z.number().int(), companies_with_grounding_alias: z.number().int(), status_defaulted: z.number().int() }),
    missingReference: z.array(z.string()), decisionCutoff: z.string().nullable(), sessionCutoff: z.string(), timezone: z.string(),
    eventModel: z.string().nullable().default(null),
    /** Does the loaded JAIS file hold the events this run checked? Compared per article. */
    llmFile: z.object({ articles: z.number().int(), same: z.number().int(), approved: z.number().int(), approvedSame: z.number().int() }).nullable().default(null),
  }),
  units: z.object({ total: z.number().int(), articles: z.number().int(), eventUnits: z.number().int(), reports: z.number().int().nullable().default(null) }),
  decisions: z.record(Decision, z.number().int()),
  reviewGroups: z.object({ noEvent: z.number().int(), problem: z.number().int() }).default({ noEvent: 0, problem: 0 }),
  /** Approved event-company records and the articles they come from. */
  level2: z.number().int(),
  level2Articles: z.number().int().nullable().default(null),
  guardrails: z.array(GuardrailResult),
  laya: z.object({
    labels: z.record(Polarity, z.number().int()),
    methodsAgree: z.number().int(),
    confidence: z.array(z.object({ from: z.number(), to: z.number(), count: z.number().int() })),
    medianTop: z.number().nullable(), medianMargin: z.number().nullable(), closeCalls: z.number().int(),
  }),
  companies: z.array(z.object({
    ticker: Ticker, nameEn: z.string().nullable().default(null), nameAr: z.string().nullable().default(null),
    articles: z.number().int(), positive: z.number().int(), neutral: z.number().int(), negative: z.number().int(),
    pass: z.number().int(), review: z.number().int().default(0), methodsDisagree: z.number().int(), timing: z.number().int(),
  })),
  monthly: z.array(z.object({ month: z.string(), articles: z.number().int(), pass: z.number().int(), review: z.number().int().default(0), methodsDisagree: z.number().int(), timing: z.number().int() })),
  examples: z.object({ methods: z.array(GuardrailExample), timing: z.array(GuardrailExample) }),
  held: z.array(GuardrailHeld).default([]),
  maxCorrectionAttempts: z.number().int().nullable().default(null),
});
export type Guardrails = z.infer<typeof Guardrails>;

// ── News page: the real POC feed (15 companies) with Laya sentiment and guardrail flags ───────────
export const FeedItem = z.object({
  id: z.string(), date: IsoDate, publishedAt: z.string(), source: z.string(), title: z.string(), excerpt: z.string(), url: z.string(),
  tickers: z.array(Ticker), sentiment: Polarity, positive: z.number(), neutral: z.number(), negative: z.number(),
  decision: Decision, flags: z.array(z.string()), reviewGroup: z.enum(["noEvent", "problem"]).nullable().default(null),
});
export type FeedItem = z.infer<typeof FeedItem>;

export const FeedPage = z.object({
  items: z.array(FeedItem), total: z.number().int(), page: z.number().int(), pageSize: z.number().int(),
  first: IsoDate.nullable(), last: IsoDate.nullable(),
  facets: z.object({ companies: z.record(z.string(), z.number().int()), sentiment: z.record(Polarity, z.number().int()), sources: z.record(z.string(), z.number().int()), flagged: z.number().int(), held: z.number().int().default(0), decisions: z.partialRecord(Decision, z.number().int()).default({}) }),
});
export type FeedPage = z.infer<typeof FeedPage>;

export type FeedQuery = { q?: string; company?: string; sentiment?: string; source?: string; from?: string; to?: string; flagged?: boolean; held?: boolean; decision?: string; page?: number; pageSize?: number };

// ── POC companies (/v1/poc-companies): real names, prices, ranks and Laya tone ──

export const PocCompany = z.object({
  ticker: Ticker,
  companyId: z.string(),
  isin: z.string(),
  nameEn: z.string(),
  nameAr: z.string().nullable(),
  industry: z.string(),
  lastDate: z.string().nullable(),
  lastClose: z.number().nullable(),
  yearChange: z.number().nullable(),
  dailyMove20: z.number().nullable(),
  riskRank: z.number().int().nullable(),
  light: RiskLight.nullable(),
  riskDate: z.string().nullable(),
  articles: z.number().int(),
  negativeShare: z.number().nullable(),
  spark: z.array(z.number()),
});
export type PocCompany = z.infer<typeof PocCompany>;

export const PocCompanyDetail = z.object({
  company: PocCompany,
  prices: z.array(z.object({ date: z.string(), close: z.number(), adjClose: z.number() })),
  risk: z
    .object({
      asOf: z.string(),
      rank: z.number().int(),
      light: RiskLight,
      companies: z.number().int(),
      reason: z.string(),
      evidence: z.string(),
      notes: z.array(z.object({ group: z.string(), headline: z.string(), evidence: z.string() })),
      history: z.array(z.object({ date: z.string(), price: z.number().int().nullable(), sentiment: z.number().int().nullable(), actual: z.number().int().nullable() })),
    })
    .nullable(),
  news: z.object({
    articles: z.number().int(),
    newsDays: z.number().int(),
    negativeShare: z.number().nullable(),
    months: z.array(z.object({ month: z.string(), positive: z.number().int(), neutral: z.number().int(), negative: z.number().int() })),
    latest: z.array(z.object({ id: z.string(), date: z.string(), source: z.string(), title: z.string(), url: z.string(), tone: z.enum(["positive", "neutral", "negative"]) })),
  }),
});
export type PocCompanyDetail = z.infer<typeof PocCompanyDetail>;

/** /v1/poc-companies/daily: one value per ranked session, aligned with `dates`. */
export const PocDaily = z.object({
  dates: z.array(z.string()),
  companies: z.array(
    z.object({
      ticker: Ticker,
      nameEn: z.string(),
      nameAr: z.string().nullable(),
      industry: z.string(),
      rank: z.array(z.number().int().nullable()),
      /** Laya net tone (positive − negative) on the session; null when there was no news (not 0). */
      net: z.array(z.number().nullable()),
      articles: z.array(z.number().int()),
      close: z.array(z.number().nullable()),
    }),
  ),
});
export type PocDaily = z.infer<typeof PocDaily>;

// ── Data & universe: live counts from the project database ──────────────────
const DataSpan = z.object({ rows: z.number().int(), first: IsoDate.nullable(), last: IsoDate.nullable() });
export const DataSummary = z.object({
  securities: z.number().int(),
  securitiesWithPrices: z.number().int(),
  prices: DataSpan,
  indices: z.array(DataSpan.extend({ name: z.string() })),
  news: DataSpan,
  newsBySource: z.array(DataSpan.extend({ name: z.string() })),
  indexPeriods: z.number().int(),
  poc: z.object({
    companies: z.number().int(), prices: DataSpan, articles: DataSpan, articleCompanyLinks: z.number().int(),
    llmArticles: z.number().int().nullable(), llmApprovedArticles: z.number().int().nullable(),
  }),
});
export type DataSummary = z.infer<typeof DataSummary>;

// ── Data & universe: index membership and news coverage, live from PostgreSQL ──
export const DataUniverse = z.object({
  periods: z.array(
    z.object({
      name: z.string(),
      index: z.string(),
      first: z.string(),
      last: z.string(),
      statedCount: z.number().int().nullable(),
      members: z.array(z.object({ companyId: z.string(), ticker: z.string(), hasPrices: z.boolean() })),
    }),
  ),
  securities: z.array(z.object({ companyId: z.string(), ticker: z.string(), name: z.string().nullable() })),
});
export type DataUniverse = z.infer<typeof DataUniverse>;

export const NewsCoverage = z.object({
  months: z.array(z.string()),
  bySource: z.array(z.object({ name: z.string(), counts: z.array(z.number().int()) })),
  byCompany: z.array(
    z.object({ companyId: z.string(), ticker: z.string(), name: z.string().nullable(), counts: z.array(z.number().int()), total: z.number().int() }),
  ),
  links: z.object({
    articles: z.number().int(),
    linkedArticles: z.number().int(),
    companies: z.number().int(),
    links: z.number().int(),
    methods: z.array(z.object({ method: z.string().nullable(), links: z.number().int() })),
  }),
  records: z.object({ sourceRecords: z.number().int(), articles: z.number().int(), withRejectionReasons: z.number().int() }),
});
export type NewsCoverage = z.infer<typeof NewsCoverage>;

// ── Naive baseline (/v1/baseline): a reference rule, not a model ────────────
const BaselineMetric = z.object({
  baseline: z.number(), price: z.number(), random: z.number(), difference: z.number(), low: z.number(), high: z.number(),
  daysBetter: z.number(), daysSame: z.number(), daysWorse: z.number(),
});
export const Baseline = z.object({
  rule: z.string(),
  horizonSessions: z.number().int(),
  samples: z.number().int(),
  periods: z.array(z.object({ key: z.string(), label: z.string(), first: IsoDate, last: IsoDate, dates: z.number().int(), metrics: z.record(z.string(), BaselineMetric) })),
  methods: z.array(z.object({ key: z.string(), label: z.string(), block: z.number().int(), wrap: z.boolean() })),
  sensitivity: z.array(
    z.object({
      comparison: z.string(), label: z.string(), period: z.string(), periodLabel: z.string(), days: z.number().int(), mean: z.number(),
      intervals: z.record(z.string(), z.tuple([z.number(), z.number()])),
    }),
  ),
});
export type Baseline = z.infer<typeof Baseline>;

// ── four models: catalogue, ranking history, weekly actual volatility ────────
export const ModelKeySchema = z.enum(["price", "sentiment", "analysis", "newsOnly"]);
export const PeriodKey = z.enum(["development", "final_test"]);
export type PeriodKey = z.infer<typeof PeriodKey>;
export const ModelEntry = z.object({
  key: ModelKeySchema,
  runLabel: z.string(),
  dates: z.array(IsoDate),
  periods: z.array(z.object({ key: PeriodKey, first: IsoDate, last: IsoDate, dates: z.number().int() })),
});
export type ModelEntry = z.infer<typeof ModelEntry>;
export const ModelCatalogue = z.object({
  studyStart: IsoDate,
  studyEnd: IsoDate,
  horizonSessions: z.number().int(),
  models: z.array(ModelEntry),
  sharedDates: z.array(IsoDate),
});
export type ModelCatalogue = z.infer<typeof ModelCatalogue>;
export const ModelHistory = z.object({
  model: ModelKeySchema,
  tickers: z.array(Ticker),
  days: z.array(z.object({
    date: IsoDate,
    period: PeriodKey.nullable(),
    ranks: z.array(z.number().int()),
    scores: z.array(z.number()),
    actual: z.array(z.number().int().nullable()),
  })),
});
export type ModelHistory = z.infer<typeof ModelHistory>;
export const WeeklyVolatility = z.object({
  tickers: z.array(Ticker),
  weeks: z.array(z.object({ start: IsoDate, end: IsoDate, sessions: z.number().int() })),
  values: z.array(z.array(z.number().nullable())),
  minReturns: z.number().int(),
});
export type WeeklyVolatility = z.infer<typeof WeeklyVolatility>;

// ── why did the rank change: exact Ridge parts between two prediction days ──
const ChangeSide = z.object({
  date: IsoDate,
  rank: z.number().int(),
  score: z.number(),
  intercept: z.number(),
  fit: z.number().int(),
  trainedThrough: IsoDate,
  trainDays: z.number().int(),
});
export const RankChange = z.object({
  model: ModelKeySchema,
  ticker: Ticker,
  companies: z.number().int(),
  before: ChangeSide,
  after: ChangeSide,
  refitted: z.boolean(),
  scoreChange: z.number(),
  inputTotal: z.number(),
  weightTotal: z.number(),
  interceptPart: z.number(),
  residual: z.number(),
  parts: z.array(z.object({
    feature: z.string(),
    label: z.string(),
    group: z.string(),
    kind: z.enum(["price", "news"]),
    unit: z.string(),
    inputFrom: z.number(),
    inputTo: z.number(),
    weightFrom: z.number(),
    weightTo: z.number(),
    inputPart: z.number(),
    weightPart: z.number(),
    total: z.number(),
    valueFrom: z.number().nullable(),
    valueTo: z.number().nullable(),
    placeFrom: z.number().int().nullable(),
    placeTo: z.number().int().nullable(),
  })),
  groups: z.array(z.object({ kind: z.enum(["price", "news"]), inputPart: z.number(), weightPart: z.number(), total: z.number() })),
  rank: z.object({
    before: z.number().int(),
    after: z.number().int(),
    counterfactual: z.number().int(),
    own: z.number().int(),
    others: z.number().int(),
    mainly: z.enum(["own", "others", "both", "none"]),
  }),
  summary: z.array(z.string()),
});
export type RankChange = z.infer<typeof RankChange>;
