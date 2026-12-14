// Smoke test for the mock data layer: npx tsx --conditions=react-server scripts/smoke-data.ts
import { mockSource as s } from "../lib/data/adapters/mock";

const pct = (x: number | null) => (x === null ? "—" : `${(x * 100).toFixed(1)}%`);
async function main() {
  const t0 = Date.now();
  const meta = (await s.getMeta()).data;
  console.log("rebalances", meta.rebalances.length, "test", meta.rebalances.filter((r) => r.split === "test").length, "default asOf", meta.defaultAsOf, `(${Date.now() - t0} ms world build)`);
  for (const model of ["lambdamart", "listnet"] as const) {
    const bt = (await s.getBacktest({ period: "test", model, k: 20 })).data;
    const m = bt.metrics;
    console.log(model, "ann ret egx30/quant/news", pct(m.egx30.annReturn), pct(m.quant.annReturn), pct(m.news.annReturn),
      "| sharpe", m.quant.sharpe?.toFixed(2), m.news.sharpe?.toFixed(2), "| IC", m.quant.rankIc?.toFixed(3), m.news.rankIc?.toFixed(3),
      "| ndcg", m.quant.ndcg30?.toFixed(3), m.news.ndcg30?.toFixed(3), "| mdd", pct(m.quant.maxDrawdown), pct(m.news.maxDrawdown), "| to", pct(m.quant.turnover), pct(m.news.turnover));
    console.log("   delta ann", bt.delta.annReturn, "sharpe", bt.delta.sharpe, "wins", bt.winRate);
  }
  for (const p of ["fold1", "fold2", "fold3", "fold4", "train"] as const) {
    const bt = (await s.getBacktest({ period: p, model: "lambdamart", k: 20 })).data;
    console.log(p, "Δann", (bt.delta.annReturn.value * 100).toFixed(1), "CI", (bt.delta.annReturn.lo * 100).toFixed(1), (bt.delta.annReturn.hi * 100).toFixed(1));
  }
  const rk = (await s.getRankings({ asOf: meta.defaultAsOf, model: "lambdamart", k: 20 })).data;
  console.log("members", rk.members, "top3", rk.rows.slice(0, 3).map((r) => `${r.ticker} ${r.scoreNews} Δ${r.rankDelta} n=${r.newsCount} s=${r.sentimentAvg}`));
  console.log("with news (count>0):", rk.rows.filter((r) => r.newsCount > 0).length);
  const ex = (await s.getExplainability("lambdamart", "shap")).data;
  console.log("global top", ex.global.slice(0, 6).map((g) => `${g.feature}:${g.value.toFixed(3)}`).join(" "));
  console.log("share", ex.groupShare.map((g) => `${g.label} news ${pct(g.news)}`).join(", "));
  console.log("ablation", ex.ablation.map((a) => `${a.group} ndcg ${a.ndcg30.value.toFixed(3)} [${a.ndcg30.lo.toFixed(3)},${a.ndcg30.hi.toFixed(3)}]`).join(" | "));
  const mv = (await s.getRankMovers({ asOf: meta.defaultAsOf, model: "lambdamart", k: 20, limit: 5 })).data;
  console.log("movers", mv.map((m) => `${m.ticker} ${m.rankQuant}->${m.rankNews} drivers=${m.drivers.length}`).join(", "));
  const q = (await s.getNlpQuality()).data;
  console.log("routes", q.routes.total, "gates", q.gates.map((g) => `${g.id}:${pct(g.passRate)}`).join(" "), "pass precision", q.riskCoverage.precisionMetric.value.value);
  const a = (await s.searchArticles({ q: "البنك التجاري الدولي", pageSize: 3 })).data;
  console.log("search hits", a.total, a.items[0]?.title, a.items[0]?.url.slice(0, 60), a.items[0]?.nlp[0]?.route);
  const ov = (await s.getOverview(meta.defaultAsOf, "lambdamart", 20)).data;
  console.log("overview", pct(ov.portfolioReturn), pct(ov.benchmarkReturn), "articles", ov.articlesThisPeriod, ov.articlesPriorPeriod, "signals", ov.signals.length, "pass", pct(ov.passRate));
  const ts = (await s.getCompanyTimeseries("COMI"))!.data;
  console.log("COMI prices", ts.prices.length, "last", ts.prices.at(-1), "news sessions", ts.newsSessions.length, "events", ts.events.length);
  const wf = (await s.getShapWaterfall("COMI", meta.defaultAsOf, "lambdamart"))?.data;
  console.log("waterfall COMI rank", wf?.rank, "/", wf?.members, "articles", wf?.articles.length);
  const dq = (await s.getDataQuality()).data;
  console.log("dq unique", dq.uniqueArticles, "total ms", Date.now() - t0);
}
main().catch((e) => { console.error(e); process.exit(1); });
