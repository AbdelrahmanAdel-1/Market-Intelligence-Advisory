/**
 * DataSource — the one interface every page talks to (through lib/data/index.ts).
 *
 * Implementations:
 *   adapters/mock   real news from data/processed/ + seeded illustrative generator (today)
 *   adapters/http   FastAPI backend (later) — same methods, same schemas
 *
 * Every method returns an Envelope so provenance (real / illustrative / mixed)
 * travels with the data and the UI badges are driven by the data, not by page code.
 */
import type {
  AppMeta,
  ArticlePage,
  ArticleQuery,
  ArticleWithNlp,
  BacktestResult,
  CompanySummary,
  CompanyTimeseries,
  CoverageResult,
  DataQualityReport,
  ExplainabilityResult,
  ModelId,
  NlpQualityResult,
  OverviewResult,
  PeriodId,
  Provenance,
  RankMover,
  RankingSnapshot,
  ShapWaterfall,
  UniverseResult,
  WatchSummaries,
} from "./schemas";

export interface Envelope<T> {
  data: T;
  provenance: Provenance;
}

export interface RankingQuery {
  asOf: string;
  model: ModelId;
  k: number;
}

export interface BacktestQuery {
  period: PeriodId;
  model: ModelId;
  k: number;
}

export interface DataSource {
  getMeta(): Promise<Envelope<AppMeta>>;

  // news (real)
  searchArticles(query: ArticleQuery): Promise<Envelope<ArticlePage>>;
  getArticle(id: string): Promise<Envelope<ArticleWithNlp> | null>;

  // companies
  listCompanies(): Promise<Envelope<CompanySummary[]>>;
  getCompany(ticker: string): Promise<Envelope<CompanySummary> | null>;
  getCompanyTimeseries(ticker: string): Promise<Envelope<CompanyTimeseries> | null>;

  // research
  getOverview(asOf: string, model: ModelId, k: number): Promise<Envelope<OverviewResult>>;
  getRankings(query: RankingQuery): Promise<Envelope<RankingSnapshot>>;
  getBacktest(query: BacktestQuery): Promise<Envelope<BacktestResult>>;
  getRankMovers(query: RankingQuery & { limit: number }): Promise<Envelope<RankMover[]>>;
  getExplainability(model: ModelId, measure: "shap" | "gain"): Promise<Envelope<ExplainabilityResult>>;
  getShapWaterfall(ticker: string, asOf: string, model: ModelId): Promise<Envelope<ShapWaterfall> | null>;
  getWatchSummaries(asOf: string, model: ModelId): Promise<Envelope<WatchSummaries>>;

  // trust
  getNlpQuality(): Promise<Envelope<NlpQualityResult>>;
  getUniverse(): Promise<Envelope<UniverseResult>>;
  getCoverage(): Promise<Envelope<CoverageResult>>;
  getDataQuality(): Promise<Envelope<DataQualityReport>>;
}
