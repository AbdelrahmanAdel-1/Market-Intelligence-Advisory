/**
 * Mock adapter: REAL news (data/processed/) + ILLUSTRATIVE generator.
 * Implements the same DataSource contract the FastAPI adapter will.
 */
import "server-only";
import type {
  AppMeta,
  ArticlePage,
  ArticleQuery,
  ArticleWithNlp,
  CompanyTimeseries,
  CoverageResult,
  DataQualityReport,
  ModelId,
  OverviewResult,
  Provenance,
  RankMover,
  RankingSnapshot,
  WatchSummary,
} from "../../schemas";
import { ArticleQuery as ArticleQuerySchema, DataQualityReport as DataQualitySchema } from "../../schemas";
import type { DataSource, Envelope } from "../../source";
import { backtest, bootstrapDelta, runStrategy } from "./backtest";
import { PERIOD_LABELS, rebalancesInPeriod, sessionIndexOnOrBefore } from "./calendar";
import { explainability, waterfall } from "./explain";
import { MODEL_LABELS, displayScore } from "./model";
import { publicRecord } from "./nlp";
import { nlpQuality } from "./quality";
import { rng, round } from "./rng";
import { SECTORS } from "./sectors";
import { SOURCE_NAMES, getStore, normalizeText } from "./store";
import { getWorld, ranksOf } from "./world";

const NEWS_SOURCES = Object.values(SOURCE_NAMES);

export const PROVENANCE = {
  real: {
    kind: "real",
    note: "Real articles from Amwal Al Ghad and Al Mal, Aug 2021 – Jul 2024, de-duplicated and mapped to EGX sessions.",
    sources: NEWS_SOURCES,
  },
  illustrative: {
    kind: "illustrative",
    note: "Illustrative — pending backtest. Produced by a seeded generator over the real tickers; not a research result.",
    sources: [],
  },
  mixed: {
    kind: "mixed",
    note: "Articles, dates, sources and company tags are real. Sentiment, events, routes and prices are illustrative.",
    sources: NEWS_SOURCES,
  },
} satisfies Record<string, Provenance>;

const wrap = <T>(data: T, provenance: Provenance): Envelope<T> => ({ data, provenance });

async function urlOf(id: string): Promise<string> {
  const store = await getStore();
  const a = store.byId.get(id);
  if (!a) return "";
  const shard = await store.shard(a.publishedAtUtc.slice(0, 7));
  return shard[id]?.url ?? "";
}

async function withNlp(ids: string[]): Promise<ArticleWithNlp[]> {
  const [store, world] = await Promise.all([getStore(), getWorld()]);
  return Promise.all(
    ids.map(async (id) => {
      const a = store.byId.get(id)!;
      const shard = await store.shard(a.publishedAtUtc.slice(0, 7));
      return {
        ...a,
        excerpt: shard[id]?.excerpt ?? "",
        url: shard[id]?.url ?? "",
        nlp: (world.recordsByArticle.get(id) ?? []).map(publicRecord),
      };
    }),
  );
}

const TICKER_RE = /^[A-Za-z]{3,5}$/;

export const mockSource: DataSource = {
  async getMeta() {
    const [store, world] = await Promise.all([getStore(), getWorld()]);
    const rbs = world.rebalances;
    const periods = (Object.keys(PERIOD_LABELS) as (keyof typeof PERIOD_LABELS)[]).map((id) => {
      const r = rebalancesInPeriod(rbs, id);
      return { id, label: PERIOD_LABELS[id], from: r[0].date, to: r[r.length - 1].date };
    });
    const data: AppMeta = {
      rebalances: rbs,
      defaultAsOf: rbs[rbs.length - 1].date,
      defaultK: 20,
      kOptions: [10, 20, 30],
      models: (["lambdamart", "listnet"] as const).map((id) => ({ id, label: MODEL_LABELS[id] })),
      periods,
      newsRange: { from: store.articles[store.articles.length - 1].publishedAtUtc.slice(0, 10), to: store.articles[0].publishedAtUtc.slice(0, 10) },
      counts: { articles: store.articles.length, companies: store.companies.length, sources: 2 },
    };
    return wrap(data, PROVENANCE.mixed);
  },

  async searchArticles(input: ArticleQuery) {
    const q = ArticleQuerySchema.parse(input);
    const [store, world] = await Promise.all([getStore(), getWorld()]);
    const needle = q.q?.trim() ? normalizeText(q.q.trim()) : null;
    const tickerNeedle = q.q && TICKER_RE.test(q.q.trim()) ? q.q.trim().toUpperCase() : null;
    const needsNlp = Boolean(q.sentiment || q.event || q.route);

    const matches = store.articles.filter((a) => {
      if (q.source && a.source !== q.source) return false;
      const day = a.publishedAtUtc.slice(0, 10);
      if (q.from && day < q.from) return false;
      if (q.to && day > q.to) return false;
      if (q.ticker && !a.companies.some((c) => c.ticker === q.ticker)) return false;
      if (q.tagged === "tagged" && !a.companies.length) return false;
      if (q.tagged === "untagged" && a.companies.length) return false;
      if (needle) {
        const inTitle = store.searchText.get(a.id)!.includes(needle);
        const inTicker = tickerNeedle ? a.companies.some((c) => c.ticker === tickerNeedle) : false;
        if (!inTitle && !inTicker) return false;
      }
      if (needsNlp) {
        const recs = (world.recordsByArticle.get(a.id) ?? []).filter((r) => !q.ticker || r.ticker === q.ticker);
        if (!recs.some((r) => (!q.sentiment || (r.route === "PASS" && r.label === q.sentiment)) && (!q.event || r.event.type === q.event) && (!q.route || r.route === q.route)))
          return false;
      }
      return true;
    });
    const start = (q.page - 1) * q.pageSize;
    const items = await withNlp(matches.slice(start, start + q.pageSize).map((a) => a.id));
    const page: ArticlePage = { items, total: matches.length, page: q.page, pageSize: q.pageSize };
    return wrap(page, PROVENANCE.mixed);
  },

  async getArticle(id) {
    const store = await getStore();
    if (!store.byId.has(id)) return null;
    const [item] = await withNlp([id]);
    return wrap(item, PROVENANCE.mixed);
  },

  async listCompanies() {
    const store = await getStore();
    return wrap(store.companies, {
      ...PROVENANCE.real,
      note: "Companies and article counts are real (from news tags). Sector labels are illustrative.",
    });
  },

  async getCompany(ticker) {
    const store = await getStore();
    const c = store.companyByTicker.get(ticker.toUpperCase());
    return c ? wrap(c, PROVENANCE.real) : null;
  },

  async getCompanyTimeseries(tickerIn) {
    const ticker = tickerIn.toUpperCase();
    const world = await getWorld();
    const close = world.close.get(ticker);
    if (!close) return null;
    const p = world.params.get(ticker)!;
    const r = rng("ohlc", ticker);
    const prices: CompanyTimeseries["prices"] = world.sessions.map((date, i) => {
      const c = close[i];
      const o = i === 0 ? c : close[i - 1] * (1 + 0.3 * p.idioVol * r.normal());
      const hi = Math.max(o, c) * (1 + Math.abs(r.normal()) * 0.4 * p.idioVol);
      const lo = Math.min(o, c) * (1 - Math.abs(r.normal()) * 0.4 * p.idioVol);
      return { date, open: round(o, 3), high: round(hi, 3), low: round(lo, 3), close: round(c, 3) };
    });

    const recs = world.recordsByTicker.get(ticker) ?? [];
    const bySession = new Map<number, typeof recs>();
    for (const rec of recs) {
      const s = world.recordSession.get(rec) ?? -1;
      if (s < 0) continue;
      const list = bySession.get(s) ?? [];
      list.push(rec);
      bySession.set(s, list);
    }
    const newsSessions = [...bySession.entries()]
      .sort(([a], [b]) => a - b)
      .map(([s, list]) => ({ date: world.sessions[s], count: list.length, pass: list.filter((x) => x.route === "PASS").length }));

    // Rolling Level-2 dynamics from PASS records only; null where there is no news.
    const pass = recs.filter((x) => x.route === "PASS");
    const startIdx = sessionIndexOnOrBefore(world.sessions, "2021-08-01") + 1;
    const avgIn = (from: number, to: number) => {
      let sw = 0;
      let s = 0;
      for (const rec of pass) {
        const si = world.recordSession.get(rec) ?? -1;
        if (si >= from && si <= to) {
          sw += rec.confidence;
          s += rec.confidence * rec.score;
        }
      }
      return sw ? s / sw : null;
    };
    const sentiment: CompanyTimeseries["sentiment"] = [];
    for (let i = startIdx; i < world.sessions.length; i++) {
      const avg = avgIn(i - 19, i);
      const prior = avgIn(i - 59, i - 20);
      const last5 = avgIn(i - 4, i);
      const avg60 = avgIn(i - 59, i);
      sentiment.push({
        date: world.sessions[i],
        avg: avg === null ? null : round(avg, 3),
        trend: avg !== null && prior !== null ? round(avg - prior, 3) : null,
        shock: last5 !== null && avg60 !== null ? round((last5 - avg60) / 0.35, 3) : null,
      });
    }

    const events = pass
      .filter((x) => world.recordSession.get(x)! >= 0)
      .map((x) => ({ date: x.sessionDate, articleId: x.articleId, type: x.event.type, direction: x.event.direction, horizon: x.event.horizon }));

    const rankHistory = world.rebalances.map((rb) => {
      const snap = world.snapshot(rb.date);
      if (!snap.members.includes(ticker)) return { date: rb.date, rankQuant: null, rankNews: null, members: snap.members.length };
      return {
        date: rb.date,
        rankQuant: ranksOf(world.score(snap, "lambdamart", "quant")).get(ticker)!,
        rankNews: ranksOf(world.score(snap, "lambdamart", "news")).get(ticker)!,
        members: snap.members.length,
      };
    });

    return wrap({ ticker, prices, newsSessions, sentiment, events, rankHistory }, PROVENANCE.mixed);
  },

  async getOverview(asOf, model, k) {
    const [store, world] = await Promise.all([getStore(), getWorld()]);
    const snap = world.snapshot(asOf);
    const rb = snap.rebalance;
    const bt = backtest(world, model, k, rb.split === "test" ? "test" : "train");
    const upto = bt.curve.filter((p) => p.date <= world.sessions[snap.ti]);
    const last = upto[upto.length - 1] ?? bt.curve[0];

    // Point-in-time edge: only holding periods that finished on or before asOf.
    const split = rb.split === "test" ? "test" : "train";
    const done = rebalancesInPeriod(world.rebalances, split).filter((r) => r.date < rb.date);
    const newsEdge =
      done.length >= 3 ? bootstrapDelta(runStrategy(world, model, "quant", k, done), runStrategy(world, model, "news", k, done)).annReturn : null;

    const prevRb = world.rebalances[rb.index - 1];
    const prev2 = world.rebalances[rb.index - 2];
    const inRange = (from: string | undefined, to: string) =>
      store.articles.filter((a) => (!from || a.sessionDate > from) && a.sessionDate <= to).length;
    const articlesThisPeriod = inRange(prevRb?.date, rb.date);
    const articlesPriorPeriod = prevRb ? inRange(prev2?.date, prevRb.date) : 0;

    const months = store.coverage.months;
    const mIdx = months.indexOf(rb.date.slice(0, 7));
    const articlesMonthly = months
      .slice(Math.max(0, mIdx - 11), mIdx + 1)
      .map((month) => ({
        month,
        count: (store.coverage.by_source.amwal?.[months.indexOf(month)] ?? 0) + (store.coverage.by_source.almal?.[months.indexOf(month)] ?? 0),
      }));

    const periodRecs = world.records.filter((x) => (!prevRb || x.sessionDate > prevRb.date) && x.sessionDate <= rb.date);
    const passRate = periodRecs.length ? periodRecs.filter((x) => x.route === "PASS").length / periodRecs.length : 0;

    const signals = world.records
      .filter((x) => {
        const s = world.recordSession.get(x) ?? -1;
        return x.route === "PASS" && s > snap.ti - 20 && s <= snap.ti && Math.abs(x.score) >= 0.45;
      })
      .sort((a, b) => Math.abs(b.score) * b.confidence - Math.abs(a.score) * a.confidence)
      .slice(0, 8)
      .map((x) => {
        const a = store.byId.get(x.articleId)!;
        return { articleId: a.id, ticker: x.ticker, title: a.title, source: a.source, sessionDate: a.sessionDate, event: x.event.type, direction: x.event.direction, score: x.score };
      });

    // Sentiment heat strip: 26 weekly buckets ending at asOf, per sector (PASS only).
    const weeks: string[] = [];
    const end = new Date(`${world.sessions[snap.ti]}T00:00:00Z`).getTime();
    for (let w = 25; w >= 0; w--) weeks.push(new Date(end - w * 7 * 86_400_000).toISOString().slice(0, 10));
    const rows = SECTORS.map((sector) => ({
      sector,
      cells: weeks.map((wEnd, wi) => {
        const wStart = wi === 0 ? new Date(new Date(`${wEnd}T00:00:00Z`).getTime() - 7 * 86_400_000).toISOString().slice(0, 10) : weeks[wi - 1];
        const recs = world.records.filter(
          (x) => x.route === "PASS" && x.sessionDate > wStart && x.sessionDate <= wEnd && world.params.get(x.ticker)?.sector === sector,
        );
        return { avg: recs.length ? round(recs.reduce((s, x) => s + x.score, 0) / recs.length, 3) : null, count: recs.length };
      }),
    }));

    const data: OverviewResult = {
      asOf: rb.date,
      portfolioReturn: last.news,
      benchmarkReturn: last.egx30,
      newsEdge: newsEdge && { value: round(newsEdge.value, 5), lo: round(newsEdge.lo, 5), hi: round(newsEdge.hi, 5) },
      newsEdgeRebalances: done.length,
      split,
      since: bt.curve[0].date,
      passRate: round(passRate, 4),
      articlesThisPeriod,
      articlesPriorPeriod,
      articlesMonthly,
      signals,
      heat: { weeks, rows },
    };
    return wrap(data, PROVENANCE.mixed);
  },

  async getRankings({ asOf, model, k }) {
    const world = await getWorld();
    const snap = world.snapshot(asOf);
    const sq = world.score(snap, model, "quant");
    const sn = world.score(snap, model, "news");
    const rq = ranksOf(sq);
    const rn = ranksOf(sn);
    const rows = snap.members
      .map((t) => {
        const c = world.store.companyByTicker.get(t);
        const raw = snap.raw.get(t)!;
        return {
          ticker: t,
          name: c?.nameEn ?? c?.nameAr ?? t,
          nameAr: c?.nameAr ?? null,
          sector: world.params.get(t)!.sector,
          inEgx30: snap.egx30.has(t),
          scoreQuant: round(displayScore(sq.get(t)!), 4),
          scoreNews: round(displayScore(sn.get(t)!), 4),
          rankQuant: rq.get(t)!,
          rankNews: rn.get(t)!,
          rankDelta: rq.get(t)! - rn.get(t)!,
          newsCount: (raw.news_count_20s as number) ?? 0,
          sentimentAvg: raw.sent_avg_20s === null ? null : round(raw.sent_avg_20s, 3),
          inPortfolio: rn.get(t)! <= k,
        };
      })
      .sort((a, b) => a.rankNews - b.rankNews);
    const data: RankingSnapshot = { asOf: snap.rebalance.date, model, k, members: rows.length, rows };
    return wrap(data, PROVENANCE.illustrative);
  },

  async getBacktest({ period, model, k }) {
    const world = await getWorld();
    return wrap(backtest(world, model, k, period), PROVENANCE.illustrative);
  },

  async getRankMovers({ asOf, model, k, limit }) {
    const world = await getWorld();
    const snap = world.snapshot(asOf);
    const rq = ranksOf(world.score(snap, model, "quant"));
    const rn = ranksOf(world.score(snap, model, "news"));
    const movers = snap.members
      .map((t) => ({ t, d: rq.get(t)! - rn.get(t)! }))
      .filter(({ t, d }) => d !== 0 && (rq.get(t)! <= k * 2 || rn.get(t)! <= k * 2))
      .sort((a, b) => Math.abs(b.d) - Math.abs(a.d))
      .slice(0, limit);
    const data: RankMover[] = await Promise.all(
      movers.map(async ({ t, d }) => {
        const c = world.store.companyByTicker.get(t);
        const raw = snap.raw.get(t)!;
        const win = (snap.window.get(t) ?? []).slice().sort((a, b) => Math.abs(b.score) - Math.abs(a.score)).slice(0, 3);
        const drivers = await Promise.all(
          win.map(async (rec) => {
            const a = world.store.byId.get(rec.articleId)!;
            return { articleId: a.id, title: a.title, source: a.source, sessionDate: a.sessionDate, url: await urlOf(a.id), score: rec.score, event: rec.event.type };
          }),
        );
        const n = (v: number | null) => (v === null ? null : round(v, 3));
        return {
          ticker: t,
          name: c?.nameEn ?? c?.nameAr ?? t,
          nameAr: c?.nameAr ?? null,
          rankQuant: rq.get(t)!,
          rankNews: rn.get(t)!,
          rankDelta: d,
          sentAvg: n(raw.sent_avg_20s),
          sentTrend: n(raw.sent_trend),
          sentShock: n(raw.sent_shock),
          newsCount: (raw.news_count_20s as number) ?? 0,
          drivers,
        };
      }),
    );
    return wrap(data, PROVENANCE.mixed);
  },

  async getExplainability(model, measure) {
    const world = await getWorld();
    return wrap(explainability(world, model, measure), PROVENANCE.illustrative);
  },

  async getShapWaterfall(ticker, asOf, model: ModelId) {
    const world = await getWorld();
    const data = await waterfall(world, ticker.toUpperCase(), asOf, model, urlOf);
    return data ? wrap(data, PROVENANCE.mixed) : null;
  },

  async getWatchSummaries(asOf, model) {
    const world = await getWorld();
    const rbs = world.rebalances;
    const at = rbs.findIndex((r) => r.date === asOf);
    const prevAsOf = at > 0 ? rbs[at - 1].date : null;
    const snap = world.snapshot(asOf);
    const rankNow = ranksOf(world.score(snap, model, "news"));
    const rankPrev = prevAsOf ? ranksOf(world.score(world.snapshot(prevAsOf), model, "news")) : null;
    const si = sessionIndexOnOrBefore(world.sessions, asOf);
    const prevSi = prevAsOf ? sessionIndexOnOrBefore(world.sessions, prevAsOf) : -1;
    const rows: WatchSummary[] = world.store.companies.map((c) => {
      const t = c.ticker;
      const close = world.close.get(t);
      const recs = world.recordsByTicker.get(t) ?? [];
      let last: string | null = null;
      let pass = 0;
      for (const rec of recs) {
        const s = world.recordSession.get(rec) ?? -1;
        if (s < 0 || s > si) continue;
        last = world.sessions[s];
        if (s > prevSi && rec.route === "PASS") pass++;
      }
      const shock = snap.raw.get(t)?.sent_shock;
      return {
        ticker: t,
        name: c.nameEn ?? c.nameAr ?? t,
        nameAr: c.nameAr ?? null,
        closes: close && si >= 0 ? Array.from(close.slice(Math.max(0, si - 59), si + 1), (v) => round(v, 3)) : [],
        rank: rankNow.get(t) ?? null,
        rankPrev: rankPrev?.get(t) ?? null,
        sentShock: typeof shock === "number" ? round(shock, 3) : null,
        passSincePrev: pass,
        lastNewsSession: last,
      };
    });
    return wrap({ asOf, prevAsOf, members: snap.members.length, rows }, {
      kind: "mixed",
      note: "Last article sessions are real. Prices, ranks, PASS routing and sentiment shocks come from the seeded generator.",
      sources: NEWS_SOURCES,
    });
  },

  async getNlpQuality() {
    const world = await getWorld();
    return wrap(nlpQuality(world), PROVENANCE.illustrative);
  },

  async getUniverse() {
    const world = await getWorld();
    return wrap(
      {
        reviews: world.reviews,
        securityMaster: { securities: 155, priceRows: 128_097, egx30Days: 1_289, source: "Project overview, 25 Nov 2026 (data layer built, validation pending)" },
      },
      {
        kind: "mixed",
        note: "Review periods and tagged members come from the real Al Mal index snapshots; other members and EGX30 composition are illustrative.",
        sources: ["Al Mal"],
      },
    );
  },

  async getCoverage() {
    const store = await getStore();
    const cov = store.coverage;
    const data: CoverageResult = {
      months: cov.months,
      bySource: { amwal: cov.by_source.amwal ?? [], almal: cov.by_source.almal ?? [] },
      byCompany: Object.entries(cov.by_company)
        .map(([ticker, v]) => {
          const c = store.companyByTicker.get(ticker);
          return { ticker, name: c?.nameEn ?? c?.nameAr ?? ticker, verified: v.verified, aliasDerived: v.alias_derived };
        })
        .sort((a, b) => b.verified.reduce((s, x) => s + x, 0) + b.aliasDerived.reduce((s, x) => s + x, 0) - (a.verified.reduce((s, x) => s + x, 0) + a.aliasDerived.reduce((s, x) => s + x, 0))),
    };
    return wrap(data, PROVENANCE.real);
  },

  async getDataQuality() {
    const store = await getStore();
    const r = store.report as Record<string, unknown>;
    const camel = Object.fromEntries(Object.entries(r).map(([key, v]) => [key.replace(/_([a-z])/g, (_, ch: string) => ch.toUpperCase()), v]));
    const data: DataQualityReport = DataQualitySchema.parse(camel);
    return wrap(data, PROVENANCE.real);
  },
};
