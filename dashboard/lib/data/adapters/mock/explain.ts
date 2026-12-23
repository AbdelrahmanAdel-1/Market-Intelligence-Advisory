/**
 * ILLUSTRATIVE explainability for the linear stand-in model: SHAP_f = w_f · z_f (exact),
 * gain ∝ w_f² · E[z_f²]. Ablation re-runs the news model with a feature group removed.
 */
import "server-only";
import type { ExplainabilityResult, ModelId, ShapWaterfall } from "../../schemas";
import { rebalancesInPeriod } from "./calendar";
import { bootstrapDelta, runStrategy } from "./backtest";
import { ABLATION_GROUPS, FEATURES, FEATURE_BY_ID, FEATURE_IDS, displayScore } from "./model";
import { round } from "./rng";
import { type Snapshot, type World, ranksOf } from "./world";

const DEFAULT_K = 20;

function perFeature(world: World, snap: Snapshot, model: ModelId, measure: "shap" | "gain") {
  const w = world.weights(snap, model, "news");
  const out: Record<string, number> = {};
  for (const f of FEATURE_IDS) {
    let s = 0;
    for (const t of snap.members) {
      const z = snap.z.get(t)![f];
      if (z === null) continue;
      s += measure === "shap" ? Math.abs(w[f] * z) : w[f] * w[f] * z * z;
    }
    out[f] = s / snap.members.length;
  }
  if (measure === "gain") {
    const total = Object.values(out).reduce((a, b) => a + b, 0) || 1;
    for (const f of FEATURE_IDS) out[f] /= total;
  }
  return out;
}

const cache = new Map<string, ExplainabilityResult>();

export function explainability(world: World, model: ModelId, measure: "shap" | "gain"): ExplainabilityResult {
  const key = `${model}|${measure}`;
  const hit = cache.get(key);
  if (hit) return hit;

  const overTime = world.rebalances.map((rb) => {
    const vals = perFeature(world, world.snapshot(rb.date), model, measure);
    return { date: rb.date, split: rb.split, values: Object.fromEntries(FEATURE_IDS.map((f) => [f, round(vals[f], 5)])) };
  });
  const test = overTime.filter((o) => o.split === "test");
  const global = FEATURES.map((f) => ({
    feature: f.id,
    group: f.group,
    value: round(test.reduce((s, o) => s + o.values[f.id], 0) / test.length, 5),
  })).sort((a, b) => b.value - a.value);

  const share = (rows: typeof overTime, label: string) => {
    let price = 0;
    let news = 0;
    for (const o of rows)
      for (const f of FEATURE_IDS) {
        if (FEATURE_BY_ID.get(f)!.group === "price") price += o.values[f];
        else news += o.values[f];
      }
    const tot = price + news || 1;
    return { label, price: round(price / tot, 4), news: round(news / tot, 4) };
  };
  const groupShare = [
    share(overTime.filter((o) => o.split === "train"), "Training"),
    ...[1, 2, 3, 4].map((fold) =>
      share(
        overTime.filter((_, i) => world.rebalances[i].fold === fold),
        `Fold ${fold}`,
      ),
    ),
  ];

  const testRbs = rebalancesInPeriod(world.rebalances, "test");
  const full = runStrategy(world, model, "news", DEFAULT_K, testRbs);
  const ablation = ABLATION_GROUPS.map((g) => {
    const dropped = runStrategy(world, model, "news", DEFAULT_K, testRbs, g.features);
    const d = bootstrapDelta(full, dropped, 400);
    return { group: g.id, label: g.label, kind: g.kind, ndcg30: d.ndcg30, sharpe: d.sharpe, rankIc: d.rankIc };
  });

  const result: ExplainabilityResult = { model, measure, features: FEATURES, global, groupShare, overTime, ablation };
  cache.set(key, result);
  return result;
}

export async function waterfall(
  world: World,
  ticker: string,
  asOf: string,
  model: ModelId,
  urlOf: (articleId: string) => Promise<string>,
): Promise<ShapWaterfall | null> {
  const snap = world.snapshot(asOf);
  if (!snap.members.includes(ticker)) return null;
  const w = world.weights(snap, model, "news");
  const z = snap.z.get(ticker)!;
  const raw = snap.raw.get(ticker)!;
  const contributions = FEATURES.map((f) => ({
    feature: f.id,
    label: f.label,
    group: f.group,
    value: raw[f.id] === null ? null : round(raw[f.id]!, 4),
    shap: z[f.id] === null ? 0 : round(w[f.id] * z[f.id]!, 5),
  })).sort((a, b) => Math.abs(b.shap) - Math.abs(a.shap));
  const scores = world.score(snap, model, "news");
  const rank = ranksOf(scores).get(ticker)!;

  // Articles behind the news features: all records in the 60-session window, with route.
  const recs = (world.recordsByTicker.get(ticker) ?? []).filter((rec) => {
    const s = world.recordSession.get(rec) ?? -1;
    return s >= snap.ti - 59 && s <= snap.ti;
  });
  const articles = await Promise.all(
    recs
      .slice()
      .reverse()
      .slice(0, 12)
      .map(async (rec) => {
        const a = world.store.byId.get(rec.articleId)!;
        return {
          articleId: a.id,
          title: a.title,
          source: a.source,
          sessionDate: a.sessionDate,
          url: await urlOf(a.id),
          route: rec.route,
          score: rec.score,
        };
      }),
  );
  const company = world.store.companyByTicker.get(ticker);
  return {
    ticker,
    name: company?.nameEn ?? company?.nameAr ?? ticker,
    asOf: snap.rebalance.date,
    model,
    rank,
    members: snap.members.length,
    base: 0,
    score: round(scores.get(ticker)!, 5),
    contributions,
    articles,
  };
}

export { displayScore };
