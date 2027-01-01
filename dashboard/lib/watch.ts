/**
 * Watchlist rows and alert matches from the real daily data of the 15 POC companies.
 * Pure functions: the server pages and the client views share them.
 */
import type { ModelHistory, PocDaily } from "@/lib/data/schemas";
import type { AlertKind, AlertRule } from "@/lib/local-store";
import { arN, bi } from "@/lib/bi";
import { byLocale } from "@/lib/by-locale";

export type DailyCompany = PocDaily["companies"][number];

export const HIGH_RISK_PLACES = 5;
export const PRICE_WINDOW = 60;

export interface WatchRow {
  ticker: string;
  name: string;
  nameAr: string | null;
  industry: string;
  /** Adjusted closes for up to the last 60 ranked sessions, gaps left out. */
  closes: number[];
  rank: number | null;
  rankPrev: number | null;
  /** Laya net tone that session; null = no news (not neutral). */
  net: number | null;
  articles: number;
  lastNews: string | null;
}

/**
 * The daily data with the volatility ranks of one model. Prices and news stay on every session; the rank
 * is null on sessions where that model made no prediction, so changes and rank alerts are only counted
 * between consecutive sessions that both have one.
 */
export function withModelRanks(daily: PocDaily, history: ModelHistory): PocDaily {
  const byDate = new Map(history.days.map((d) => [d.date, d]));
  const col = new Map(history.tickers.map((t, k) => [t, k]));
  return {
    ...daily,
    companies: daily.companies.map((c) => {
      const k = col.get(c.ticker);
      return { ...c, rank: daily.dates.map((d) => (k == null ? null : (byDate.get(d)?.ranks[k] ?? null))) };
    }),
  };
}

export function rowAt(c: DailyCompany, dates: string[], i: number): WatchRow {
  let lastNews: string | null = null;
  for (let k = i; k >= 0; k--) {
    if (c.articles[k] > 0) {
      lastNews = dates[k];
      break;
    }
  }
  return {
    ticker: c.ticker,
    name: c.nameEn,
    nameAr: c.nameAr,
    industry: c.industry,
    closes: c.close.slice(Math.max(0, i - PRICE_WINDOW + 1), i + 1).filter((v): v is number => v != null),
    rank: c.rank[i] ?? null,
    rankPrev: i > 0 ? (c.rank[i - 1] ?? null) : null,
    net: c.net[i] ?? null,
    articles: c.articles[i] ?? 0,
    lastNews,
  };
}

/** Places moved towards #1 since the previous session: positive = riskier. Null when a rank is missing. */
export const riskierBy = (r: Pick<WatchRow, "rank" | "rankPrev">) => (r.rank != null && r.rankPrev != null ? r.rankPrev - r.rank : null);

export const KIND_TEXT = byLocale<Record<AlertKind, { label: string; hint: string }>>(
  {
    "high-risk": { label: "Enters the high volatility group", hint: `The company moves into the ${HIGH_RISK_PLACES} places expected to swing the most.` },
    "rank-move": { label: "Volatility rank jumps", hint: "The volatility rank changes by at least this many places from one trading day to the next." },
    "negative-news": { label: "Negative news", hint: "The net news tone that trading day (positive minus negative, from −1 to +1) is at or below minus this value." },
    "new-article": { label: "New article", hint: "At least one article about the company passed the quality checks that trading day." },
  },
  () => ({
    "high-risk": { label: "تدخل مجموعة التذبذب المرتفع", hint: `تنتقل الشركة إلى المراكز الـ${HIGH_RISK_PLACES} المتوقع أن تتقلب أكثر من غيرها.` },
    "rank-move": { label: "قفزة في ترتيب التذبذب", hint: "يتغير ترتيب التذبذب بهذا العدد من المراكز على الأقل من يوم تداول إلى اليوم التالي." },
    "negative-news": { label: "أخبار سلبية", hint: "صافي نبرة الأخبار في ذلك اليوم (الإيجابي ناقص السلبي، من \u2066−1\u2069 إلى \u2066+1\u2069) عند سالب هذه القيمة أو أقل." },
    "new-article": { label: "مقال جديد", hint: "اجتاز مقال واحد على الأقل عن الشركة فحوصات الجودة في ذلك اليوم." },
  }),
);

const LTR = (s: string) => bi(s, `\u2066${s}\u2069`);

export function sentence(rule: AlertRule): string {
  if (rule.kind === "rank-move") return bi(`Volatility rank moves ${rule.threshold} or more places in one trading day`, `يتحرك ترتيب التذبذب ${rule.threshold} مراكز أو أكثر في يوم تداول واحد`);
  if (rule.kind === "negative-news") return bi(`News tone falls to −${rule.threshold.toFixed(2)} or below`, `تنخفض نبرة الأخبار إلى ${LTR(`−${rule.threshold.toFixed(2)}`)} أو أقل`);
  return KIND_TEXT[rule.kind].label;
}

export interface AlertHit {
  date: string;
  index: number;
  ticker: string;
  detail: string;
  ruleId: string;
}

/** Every session in [0, upTo] where the rule fires for a company in `tickers`, newest first. */
export function hitsFor(rule: AlertRule, daily: PocDaily, tickers: Set<string>, upTo = daily.dates.length - 1): AlertHit[] {
  const out: AlertHit[] = [];
  for (let i = upTo; i >= 0; i--) {
    for (const c of daily.companies) {
      if (!tickers.has(c.ticker)) continue;
      const now = c.rank[i];
      const prev = i > 0 ? c.rank[i - 1] : null;
      let detail: string | null = null;
      if (rule.kind === "high-risk") {
        if (now != null && prev != null && now <= HIGH_RISK_PLACES && prev > HIGH_RISK_PLACES) detail = LTR(`#${prev} → #${now}`);
      } else if (rule.kind === "rank-move") {
        if (now != null && prev != null && Math.abs(prev - now) >= rule.threshold) detail = LTR(`#${prev} → #${now}`);
      } else if (rule.kind === "negative-news") {
        const net = c.net[i];
        if (net != null && net <= -rule.threshold) detail = bi(`tone ${net.toFixed(2)} · ${c.articles[i]} ${c.articles[i] === 1 ? "article" : "articles"}`, `النبرة ${LTR(net.toFixed(2))} · ${arN(c.articles[i], "مقال", "مقالات")}`);
      } else if (c.articles[i] > 0) {
        detail = bi(`${c.articles[i]} ${c.articles[i] === 1 ? "article" : "articles"}`, arN(c.articles[i], "مقال", "مقالات"));
      }
      if (detail) out.push({ date: daily.dates[i], index: i, ticker: c.ticker, detail, ruleId: rule.id });
    }
  }
  return out;
}
