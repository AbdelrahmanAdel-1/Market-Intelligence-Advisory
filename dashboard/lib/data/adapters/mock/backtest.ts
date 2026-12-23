/**
 * ILLUSTRATIVE backtest over the simulated market (see world.ts).
 *
 * Top-K equal-weight portfolio at each rebalance, held to the next rebalance.
 * Metrics: annualised return, Sharpe (rf = 0), max drawdown, Rank IC (Spearman of score vs
 * forward return), NDCG@30 (relevance = forward-return quintile), turnover, hit rate.
 * News contribution = news − quant, with a 95% moving-block bootstrap over rebalances.
 */
import "server-only";
import type { BacktestResult, Interval, ModelId, PeriodId, Rebalance, StrategyMetrics } from "../../schemas";
import { rebalancesInPeriod } from "./calendar";
import type { Variant } from "./model";
import { rng, round } from "./rng";
import { type World, ranksOf } from "./world";

export const BOOTSTRAP = { resamples: 1000, blockLength: 3, seed: 20261128 } as const;
const PERIODS_PER_YEAR = 250;

export interface RebalanceRun {
  rebalance: Rebalance;
  top: string[];
  scores: Map<string, number>;
  /** Daily portfolio returns over the holding period. */
  daily: number[];
  hold: number;
  ic: number;
  ndcg: number;
  turnover: number;
}

export interface StrategyRun {
  runs: RebalanceRun[];
  benchDaily: number[][];
  dates: string[][];
}

// ── statistics helpers ──────────────────────────────────────────────────────
export function spearman(a: number[], b: number[]): number {
  const rank = (x: number[]) => {
    const idx = x.map((v, i) => [v, i] as const).sort((p, q) => p[0] - q[0]);
    const r = new Array<number>(x.length);
    idx.forEach(([, i], k) => (r[i] = k));
    return r;
  };
  const ra = rank(a);
  const rb = rank(b);
  const n = a.length;
  const mean = (n - 1) / 2;
  let num = 0;
  let da = 0;
  let db = 0;
  for (let i = 0; i < n; i++) {
    num += (ra[i] - mean) * (rb[i] - mean);
    da += (ra[i] - mean) ** 2;
    db += (rb[i] - mean) ** 2;
  }
  return da && db ? num / Math.sqrt(da * db) : 0;
}

export function ndcgAt(k: number, scores: Map<string, number>, fwd: Map<string, number>): number {
  const tickers = [...fwd.keys()];
  const byRet = [...tickers].sort((a, b) => fwd.get(a)! - fwd.get(b)!);
  const rel = new Map(byRet.map((t, i) => [t, Math.floor((i / tickers.length) * 5)]));
  const gain = (r: number) => 2 ** r - 1;
  const ranked = [...tickers].sort((a, b) => scores.get(b)! - scores.get(a)!);
  const ideal = [...tickers].sort((a, b) => rel.get(b)! - rel.get(a)!);
  let dcg = 0;
  let idcg = 0;
  for (let i = 0; i < Math.min(k, tickers.length); i++) {
    dcg += gain(rel.get(ranked[i])!) / Math.log2(i + 2);
    idcg += gain(rel.get(ideal[i])!) / Math.log2(i + 2);
  }
  return idcg ? dcg / idcg : 0;
}

function annReturn(daily: number[]): number {
  if (!daily.length) return 0;
  const growth = daily.reduce((g, r) => g * (1 + r), 1);
  return growth ** (PERIODS_PER_YEAR / daily.length) - 1;
}
function sharpe(daily: number[]): number {
  const n = daily.length;
  if (n < 2) return 0;
  const m = daily.reduce((s, r) => s + r, 0) / n;
  const sd = Math.sqrt(daily.reduce((s, r) => s + (r - m) ** 2, 0) / (n - 1));
  return sd ? (m / sd) * Math.sqrt(PERIODS_PER_YEAR) : 0;
}
function maxDrawdown(daily: number[]): number {
  let level = 1;
  let peak = 1;
  let mdd = 0;
  for (const r of daily) {
    level *= 1 + r;
    peak = Math.max(peak, level);
    mdd = Math.min(mdd, level / peak - 1);
  }
  return mdd;
}
const mean = (x: number[]) => (x.length ? x.reduce((s, v) => s + v, 0) / x.length : 0);
const quantile = (sorted: number[], q: number) => {
  const pos = (sorted.length - 1) * q;
  const lo = Math.floor(pos);
  const hi = Math.ceil(pos);
  return sorted[lo] + (sorted[hi] - sorted[lo]) * (pos - lo);
};

// ── strategy runs ──────────────────────────────────────────────────────────
const runCache = new Map<string, StrategyRun>();

export function runStrategy(
  world: World,
  model: ModelId,
  variant: Variant,
  k: number,
  rebalances: Rebalance[],
  drop: string[] = [],
): StrategyRun {
  const key = `${model}|${variant}|${k}|${rebalances.map((r) => r.index).join(",")}|${drop.join(",")}`;
  const hit = runCache.get(key);
  if (hit) return hit;

  const topOf = (rb: Rebalance) => {
    const snap = world.snapshot(rb.date);
    const scores = world.score(snap, model, variant, drop);
    const ranks = ranksOf(scores);
    return { snap, scores, top: snap.members.filter((t) => ranks.get(t)! <= k) };
  };

  const runs: RebalanceRun[] = [];
  const benchDaily: number[][] = [];
  const dates: string[][] = [];
  let prevTop: Set<string> | null = rebalances[0]?.index > 0 ? new Set(topOf(world.rebalances[rebalances[0].index - 1]).top) : null;

  for (const rb of rebalances) {
    const { snap, scores, top } = topOf(rb);
    const daily: number[] = [];
    const bench: number[] = [];
    const ds: string[] = [];
    for (let i = snap.ti + 1; i <= snap.tNext; i++) {
      let r = 0;
      for (const t of top) r += world.returns.get(t)![i];
      daily.push(r / top.length);
      bench.push(world.indexRet[i]);
      ds.push(world.sessions[i]);
    }
    const members = snap.members;
    const ic = spearman(members.map((t) => scores.get(t)!), members.map((t) => snap.fwd.get(t)!));
    const turnover = prevTop ? top.filter((t) => !prevTop!.has(t)).length / top.length : 1;
    runs.push({
      rebalance: rb,
      top,
      scores,
      daily,
      hold: daily.reduce((g, r) => g * (1 + r), 1) - 1,
      ic,
      ndcg: ndcgAt(30, scores, snap.fwd),
      turnover,
    });
    benchDaily.push(bench);
    dates.push(ds);
    prevTop = new Set(top);
  }
  const out = { runs, benchDaily, dates };
  runCache.set(key, out);
  return out;
}

function metricsOf(run: StrategyRun): StrategyMetrics {
  const daily = run.runs.flatMap((r) => r.daily);
  const bench = run.benchDaily.map((b) => b.reduce((g, r) => g * (1 + r), 1) - 1);
  return {
    annReturn: annReturn(daily),
    sharpe: sharpe(daily),
    maxDrawdown: maxDrawdown(daily),
    rankIc: mean(run.runs.map((r) => r.ic)),
    ndcg30: mean(run.runs.map((r) => r.ndcg)),
    turnover: mean(run.runs.map((r) => r.turnover)),
    hitRate: mean(run.runs.map((r, i) => (r.hold > bench[i] ? 1 : 0))),
  };
}

type DeltaKey = "annReturn" | "sharpe" | "maxDrawdown" | "rankIc" | "ndcg30" | "turnover";
const DELTA_KEYS: DeltaKey[] = ["annReturn", "sharpe", "maxDrawdown", "rankIc", "ndcg30", "turnover"];

/** Paired moving-block bootstrap over rebalances: CI for (b − a) on every metric. */
export function bootstrapDelta(a: StrategyRun, b: StrategyRun, resamples: number = BOOTSTRAP.resamples): Record<DeltaKey, Interval> {
  const n = a.runs.length;
  const point = { a: metricsOf(a), b: metricsOf(b) };
  const draws: Record<DeltaKey, number[]> = { annReturn: [], sharpe: [], maxDrawdown: [], rankIc: [], ndcg30: [], turnover: [] };
  const r = rng("bootstrap", BOOTSTRAP.seed, n, a.runs[0]?.rebalance.index ?? 0);
  const L = Math.min(BOOTSTRAP.blockLength, n);
  for (let s = 0; s < resamples && n > 0; s++) {
    const idx: number[] = [];
    while (idx.length < n) {
      const start = r.int(0, n - L + 1);
      for (let j = 0; j < L && idx.length < n; j++) idx.push(start + j);
    }
    const pick = (run: StrategyRun) => {
      const runs = idx.map((i) => run.runs[i]);
      const daily = runs.flatMap((x) => x.daily);
      return {
        annReturn: annReturn(daily),
        sharpe: sharpe(daily),
        maxDrawdown: maxDrawdown(daily),
        rankIc: mean(runs.map((x) => x.ic)),
        ndcg30: mean(runs.map((x) => x.ndcg)),
        turnover: mean(runs.map((x) => x.turnover)),
      };
    };
    const ma = pick(a);
    const mb = pick(b);
    for (const key of DELTA_KEYS) draws[key].push(mb[key] - ma[key]);
  }
  const out = {} as Record<DeltaKey, Interval>;
  for (const key of DELTA_KEYS) {
    const sorted = draws[key].sort((x, y) => x - y);
    const value = (point.b[key] ?? 0) - (point.a[key] ?? 0);
    out[key] = {
      value: round(value, 5),
      lo: round(sorted.length ? quantile(sorted, 0.025) : value, 5),
      hi: round(sorted.length ? quantile(sorted, 0.975) : value, 5),
    };
  }
  return out;
}

// ── public: full backtest result ────────────────────────────────────────────
const resultCache = new Map<string, BacktestResult>();

export function backtest(world: World, model: ModelId, k: number, period: PeriodId): BacktestResult {
  const key = `${model}|${k}|${period}`;
  const hit = resultCache.get(key);
  if (hit) return hit;

  const rbs = rebalancesInPeriod(world.rebalances, period);
  const quant = runStrategy(world, model, "quant", k, rbs);
  const news = runStrategy(world, model, "news", k, rbs);

  const curve: BacktestResult["curve"] = [];
  const drawdown: BacktestResult["drawdown"] = [];
  const lvl = { egx30: 1, quant: 1, news: 1 };
  const peak = { egx30: 1, quant: 1, news: 1 };
  const firstSession = world.sessions[world.snapshot(rbs[0].date).ti];
  curve.push({ date: firstSession, egx30: 0, quant: 0, news: 0 });
  drawdown.push({ date: firstSession, egx30: 0, quant: 0, news: 0 });
  rbs.forEach((_, i) => {
    quant.dates[i].forEach((date, j) => {
      lvl.egx30 *= 1 + quant.benchDaily[i][j];
      lvl.quant *= 1 + quant.runs[i].daily[j];
      lvl.news *= 1 + news.runs[i].daily[j];
      for (const s of ["egx30", "quant", "news"] as const) peak[s] = Math.max(peak[s], lvl[s]);
      curve.push({ date, egx30: round(lvl.egx30 - 1), quant: round(lvl.quant - 1), news: round(lvl.news - 1) });
      drawdown.push({
        date,
        egx30: round(lvl.egx30 / peak.egx30 - 1),
        quant: round(lvl.quant / peak.quant - 1),
        news: round(lvl.news / peak.news - 1),
      });
    });
  });

  const benchDaily = quant.benchDaily.flat();
  const bench: StrategyMetrics = {
    annReturn: annReturn(benchDaily),
    sharpe: sharpe(benchDaily),
    maxDrawdown: maxDrawdown(benchDaily),
    rankIc: null,
    ndcg30: null,
    turnover: null,
    hitRate: null,
  };
  const delta = bootstrapDelta(quant, news);
  const perRebalance = rbs.map((rb, i) => ({
    date: rb.date,
    fold: rb.fold,
    egx30: round(quant.benchDaily[i].reduce((g, r) => g * (1 + r), 1) - 1, 5),
    quant: round(quant.runs[i].hold, 5),
    news: round(news.runs[i].hold, 5),
  }));
  const wins = perRebalance.filter((p) => p.news > p.quant).length;

  const result: BacktestResult = {
    period,
    model,
    k,
    rebalances: rbs,
    curve,
    drawdown,
    perRebalance,
    metrics: { egx30: roundMetrics(bench), quant: roundMetrics(metricsOf(quant)), news: roundMetrics(metricsOf(news)) },
    delta,
    winRate: { wins, total: perRebalance.length },
    bootstrap: { ...BOOTSTRAP },
  };
  resultCache.set(key, result);
  return result;
}

function roundMetrics(m: StrategyMetrics): StrategyMetrics {
  const r = (v: number | null) => (v === null ? null : round(v, 5));
  return {
    annReturn: r(m.annReturn),
    sharpe: r(m.sharpe),
    maxDrawdown: r(m.maxDrawdown),
    rankIc: r(m.rankIc),
    ndcg30: r(m.ndcg30),
    turnover: r(m.turnover),
    hitRate: r(m.hitRate),
  };
}
