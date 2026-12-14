/**
 * ILLUSTRATIVE market simulation, built once per server process.
 *
 *  - Universe: the 104 REAL tickers from the news tags. EGX100 membership per review uses
 *    the REAL index-review snapshots (lower bound) plus generated members (flagged).
 *  - Prices: factor model (market + sector + persistent alpha + idiosyncratic) plus a
 *    post-news drift driven by the latent tone of each REAL article–company link.
 *    So news is genuinely (but modestly) informative inside the simulation — the size of
 *    that effect is a generator setting, NOT a research finding.
 *  - Features at each rebalance use only data up to and including that session
 *    (point-in-time). Only PASS records feed news features.
 */
import "server-only";
import type { Rebalance } from "../../schemas";
import { buildRebalances, buildSessions, sessionIndexOnOrBefore } from "./calendar";
import { FEATURE_IDS, type Variant, type Weights, displayScore, weightsFor } from "./model";
import { type GenRecord, generateRecords } from "./nlp";
import { clamp, hash32, rng } from "./rng";
import { SECTORS, type SectorName } from "./sectors";
import { type NewsStore, getStore } from "./store";

export interface TickerParams {
  ticker: string;
  sector: SectorName;
  beta: number;
  idioVol: number;
  logSize0: number;
  pb0: number;
  liquidity: number;
  price0: number;
}

export interface ReviewMembers {
  label: string;
  from: string;
  to: string;
  egx100: { ticker: string; source: "snapshot" | "generated" }[];
  egx30: string[];
}

export type FeatureRow = Record<string, number | null>;

export interface Snapshot {
  rebalance: Rebalance;
  ti: number;
  /** Session index of the next rebalance (or last session). */
  tNext: number;
  members: string[];
  egx30: Set<string>;
  raw: Map<string, FeatureRow>;
  z: Map<string, FeatureRow>;
  /** Forward holding-period return to the next rebalance. */
  fwd: Map<string, number>;
  /** PASS records inside the 20-session window, per ticker (newest first). */
  window: Map<string, GenRecord[]>;
}

export interface World {
  store: NewsStore;
  sessions: string[];
  rebalances: Rebalance[];
  tickers: string[];
  params: Map<string, TickerParams>;
  /** Daily simple returns; index 0 is 0. */
  returns: Map<string, Float64Array>;
  close: Map<string, Float64Array>;
  indexLevel: Float64Array;
  indexRet: Float64Array;
  records: GenRecord[];
  recordsByTicker: Map<string, GenRecord[]>;
  recordsByArticle: Map<string, GenRecord[]>;
  /** Session index for each record (−1 if outside the price calendar). */
  recordSession: Map<GenRecord, number>;
  reviews: ReviewMembers[];
  snapshot(date: string): Snapshot;
  score(snap: Snapshot, model: "lambdamart" | "listnet", variant: Variant, drop?: string[]): Map<string, number>;
  weights(snap: Snapshot, model: "lambdamart" | "listnet", variant: Variant, drop?: string[]): Weights;
}

const NEWS_JUMP = 0.006;
const NEWS_DRIFT = 0.0011;
const NEWS_DRIFT_SESSIONS = 15;

async function build(): Promise<World> {
  const store = await getStore();
  const sessions = buildSessions();
  const sessionIdx = new Map(sessions.map((s, i) => [s, i]));
  const rebalances = buildRebalances(sessions);
  const N = sessions.length;
  const tickers = store.companies.map((c) => c.ticker).sort();

  // ── per-ticker parameters ──────────────────────────────────────────────────
  const params = new Map<string, TickerParams>();
  for (const c of store.companies) {
    const r = rng("params", c.ticker);
    params.set(c.ticker, {
      ticker: c.ticker,
      sector: c.sector as SectorName,
      beta: clamp(1 + 0.25 * r.normal(), 0.5, 1.6),
      idioVol: r.range(0.011, 0.026),
      logSize0: 7 + 0.45 * Math.log1p(c.articlesTotal) + 0.7 * r.normal(),
      pb0: Math.exp(0.3 + 0.5 * r.normal()),
      liquidity: r.range(0.2, 1),
      price0: Math.round(Math.exp(r.range(0.2, 4.2)) * 100) / 100,
    });
  }

  // ── NLP records for every REAL article–company link ───────────────────────
  const records: GenRecord[] = [];
  const recordsByTicker = new Map<string, GenRecord[]>();
  const recordsByArticle = new Map<string, GenRecord[]>();
  const recordSession = new Map<GenRecord, number>();
  for (const a of store.articles) {
    const recs = generateRecords(a);
    if (!recs.length) continue;
    recordsByArticle.set(a.id, recs);
    for (const rec of recs) {
      records.push(rec);
      recordSession.set(rec, sessionIdx.get(rec.sessionDate) ?? -1);
      const list = recordsByTicker.get(rec.ticker);
      if (list) list.push(rec);
      else recordsByTicker.set(rec.ticker, [rec]);
    }
  }
  for (const list of recordsByTicker.values()) list.sort((x, y) => (x.sessionDate < y.sessionDate ? -1 : 1));

  // ── news impulse per ticker (true effect, from latent tone of ALL records) ─
  const impulse = new Map<string, Float64Array>();
  for (const t of tickers) impulse.set(t, new Float64Array(N));
  for (const rec of records) {
    const s = recordSession.get(rec) ?? -1;
    const arr = impulse.get(rec.ticker);
    if (s < 0 || !arr) continue;
    arr[s] += NEWS_JUMP * rec.latent;
    for (let k = 1; k <= NEWS_DRIFT_SESSIONS && s + k < N; k++) arr[s + k] += NEWS_DRIFT * rec.latent;
  }

  // ── daily returns ─────────────────────────────────────────────────────────
  const mkt = rng("market");
  const secR = rng("sectors");
  const returns = new Map<string, Float64Array>();
  const close = new Map<string, Float64Array>();
  const alpha = new Map<string, number>();
  const idioR = new Map(tickers.map((t) => [t, rng("idio", t)]));
  for (const t of tickers) {
    returns.set(t, new Float64Array(N));
    const c = new Float64Array(N);
    c[0] = params.get(t)!.price0;
    close.set(t, c);
    alpha.set(t, 0.0006 * rng("alpha0", t).normal());
  }
  for (let i = 1; i < N; i++) {
    const m = 0.00085 + 0.0115 * mkt.normal();
    const sec = new Map<SectorName, number>(SECTORS.map((s) => [s, 0.0055 * secR.normal()]));
    for (const t of tickers) {
      const p = params.get(t)!;
      const ir = idioR.get(t)!;
      const a = 0.997 * alpha.get(t)! + 0.00005 * ir.normal();
      alpha.set(t, a);
      const r = clamp(p.beta * m + sec.get(p.sector)! + a + p.idioVol * ir.normal() + impulse.get(t)![i], -0.2, 0.2);
      returns.get(t)![i] = r;
      const c = close.get(t)!;
      c[i] = Math.max(0.05, c[i - 1] * (1 + r));
    }
  }

  // ── index reviews: EGX100 (snapshot + generated) and EGX30 (top 30 by cap) ─
  const realReviews = store.reviews;
  const reviews: ReviewMembers[] = realReviews.map((rv) => {
    const snap = new Set(rv.tickers);
    const egx100: ReviewMembers["egx100"] = tickers
      .filter((t) => snap.has(t) || rng("member", rv.label, t).next() < 0.78)
      .map((t) => ({ ticker: t, source: snap.has(t) ? "snapshot" : "generated" }));
    const si = Math.max(0, sessionIndexOnOrBefore(sessions, rv.period_start));
    const cap = (t: string) => Math.exp(params.get(t)!.logSize0) * (close.get(t)![si] / params.get(t)!.price0);
    const egx30 = egx100
      .map((m) => m.ticker)
      .sort((a, b) => cap(b) - cap(a))
      .slice(0, 30);
    return { label: rv.label, from: rv.period_start, to: rv.period_end, egx100: egx100.slice(0, 100), egx30 };
  });
  const reviewFor = (date: string) =>
    reviews.find((rv) => date >= rv.from && date <= rv.to) ?? (date < reviews[0].from ? reviews[0] : reviews[reviews.length - 1]);

  // EGX30 index: cap-weighted at each review start, level 10,500 at the first session.
  const indexRet = new Float64Array(N);
  const indexLevel = new Float64Array(N);
  indexLevel[0] = 10500;
  let currentReview: ReviewMembers | null = null;
  let w: [string, number][] = [];
  for (let i = 1; i < N; i++) {
    const rv = reviewFor(sessions[i]);
    if (rv !== currentReview) {
      currentReview = rv;
      const caps = rv.egx30.map((t) => [t, Math.exp(params.get(t)!.logSize0) * (close.get(t)![i - 1] / params.get(t)!.price0)] as [string, number]);
      const total = caps.reduce((s, [, c]) => s + c, 0);
      w = caps.map(([t, c]) => [t, c / total]);
    }
    let r = 0;
    for (const [t, wt] of w) r += wt * returns.get(t)![i];
    indexRet[i] = r;
    indexLevel[i] = indexLevel[i - 1] * (1 + r);
  }

  // ── point-in-time snapshots ───────────────────────────────────────────────
  const snaps = new Map<string, Snapshot>();
  const recAt = (t: string, from: number, to: number) =>
    (recordsByTicker.get(t) ?? []).filter((rec) => {
      const s = recordSession.get(rec) ?? -1;
      return rec.route === "PASS" && s >= from && s <= to;
    });
  const wavg = (recs: GenRecord[]) => {
    if (!recs.length) return null;
    let sw = 0;
    let s = 0;
    for (const r of recs) {
      sw += r.confidence;
      s += r.confidence * r.score;
    }
    return s / sw;
  };

  function computeSnapshot(rb: Rebalance): Snapshot {
    const ti = sessionIndexOnOrBefore(sessions, rb.date);
    const next = rebalances[rb.index + 1];
    const tNext = next ? sessionIndexOnOrBefore(sessions, next.date) : N - 1;
    const rv = reviewFor(rb.date);
    const members = rv.egx100.map((m) => m.ticker);
    const raw = new Map<string, FeatureRow>();
    const window = new Map<string, GenRecord[]>();
    for (const t of members) {
      const c = close.get(t)!;
      const ret = returns.get(t)!;
      const p = params.get(t)!;
      const momentum = (a: number, b: number) => (ti - a >= 0 ? c[ti - b] / c[ti - a] - 1 : null);
      let s1 = 0;
      let s2 = 0;
      for (let i = ti - 19; i <= ti; i++) {
        s1 += ret[i];
        s2 += ret[i] * ret[i];
      }
      const vol = Math.sqrt(Math.max(0, s2 / 20 - (s1 / 20) ** 2)) * Math.sqrt(250);
      let cov = 0;
      let varM = 0;
      let mr = 0;
      let mi = 0;
      for (let i = ti - 59; i <= ti; i++) {
        mr += ret[i];
        mi += indexRet[i];
      }
      mr /= 60;
      mi /= 60;
      for (let i = ti - 59; i <= ti; i++) {
        cov += (ret[i] - mr) * (indexRet[i] - mi);
        varM += (indexRet[i] - mi) ** 2;
      }
      const absRet = Math.abs(s1);
      const turnoverNoise = rng("turnover", t, rb.date);

      const w20 = recAt(t, ti - 19, ti);
      const prior40 = recAt(t, ti - 59, ti - 20);
      const w60 = recAt(t, ti - 59, ti);
      const last5 = recAt(t, ti - 4, ti);
      const avg20 = wavg(w20);
      const avgPrior = wavg(prior40);
      const avg60 = wavg(w60);
      let shock: number | null = null;
      if (last5.length && avg60 !== null) {
        const sd = Math.sqrt(w60.reduce((s, r) => s + (r.score - avg60) ** 2, 0) / w60.length);
        shock = (wavg(last5)! - avg60) / (sd + 0.15);
      }
      const ev = (type: string) =>
        w60.length ? w60.filter((r) => r.event.type === type).reduce((s, r) => s + (r.event.direction === "negative" ? -1 : r.event.direction === "positive" ? 1 : 0), 0) : null;
      window.set(t, [...w20].reverse());
      raw.set(t, {
        mom_12_1: momentum(252, 21),
        mom_3m: momentum(63, 0),
        mom_1m: momentum(21, 0),
        reversal_5d: momentum(5, 0),
        vol_20d: vol,
        beta_60d: varM > 0 ? cov / varM : null,
        turnover_20d: p.liquidity * (1 + 8 * absRet) * Math.exp(0.2 * turnoverNoise.normal()),
        size_log: p.logSize0 + Math.log(c[ti] / p.price0),
        value_pb: p.pb0 * (c[ti] / p.price0) ** 0.6,
        sent_avg_20s: avg20,
        sent_trend: avg20 !== null && avgPrior !== null ? avg20 - avgPrior : null,
        sent_shock: shock,
        news_count_20s: w20.length,
        event_earnings: ev("earnings"),
        event_financing: ev("financing"),
        event_transaction: ev("transaction"),
        event_regulatory: ev("regulatory"),
      });
    }
    // cross-sectional z-scores (winsorised); nulls stay null → contribute nothing
    const z = new Map<string, FeatureRow>(members.map((t) => [t, {}]));
    for (const f of FEATURE_IDS) {
      const vals = members.map((t) => raw.get(t)![f]).filter((v): v is number => v !== null);
      const mean = vals.reduce((s, v) => s + v, 0) / (vals.length || 1);
      const sd = Math.sqrt(vals.reduce((s, v) => s + (v - mean) ** 2, 0) / (vals.length || 1)) || 1;
      for (const t of members) {
        const v = raw.get(t)![f];
        z.get(t)![f] = v === null ? null : clamp((v - mean) / sd, -3, 3);
      }
    }
    const fwd = new Map(members.map((t) => [t, close.get(t)![tNext] / close.get(t)![ti] - 1]));
    return { rebalance: rb, ti, tNext, members, egx30: new Set(rv.egx30), raw, z, fwd, window };
  }

  const world: World = {
    store,
    sessions,
    rebalances,
    tickers,
    params,
    returns,
    close,
    indexLevel,
    indexRet,
    records,
    recordsByTicker,
    recordsByArticle,
    recordSession,
    reviews,
    snapshot(date) {
      const rb = [...rebalances].reverse().find((r) => r.date <= date) ?? rebalances[0];
      let s = snaps.get(rb.date);
      if (!s) {
        s = computeSnapshot(rb);
        snaps.set(rb.date, s);
      }
      return s;
    },
    weights(snap, model, variant, drop = []) {
      return weightsFor(model, variant, snap.rebalance.fold, drop);
    },
    score(snap, model, variant, drop = []) {
      const wts = weightsFor(model, variant, snap.rebalance.fold, drop);
      const out = new Map<string, number>();
      for (const t of snap.members) {
        const zt = snap.z.get(t)!;
        let s = 0;
        for (const f of FEATURE_IDS) {
          const v = zt[f];
          if (v !== null && wts[f]) s += wts[f] * v;
        }
        // tiny deterministic tie-breaker so ranks are stable
        out.set(t, s + (hash32(t) % 1000) * 1e-9);
      }
      return out;
    },
  };
  return world;
}

let worldPromise: Promise<World> | null = null;
export function getWorld(): Promise<World> {
  worldPromise ??= build().catch((err) => {
    worldPromise = null;
    throw err;
  });
  return worldPromise;
}

/** Ranks (1 = best) from a score map. */
export function ranksOf(scores: Map<string, number>): Map<string, number> {
  const sorted = [...scores.entries()].sort((a, b) => b[1] - a[1]);
  return new Map(sorted.map(([t], i) => [t, i + 1]));
}

export { displayScore };
