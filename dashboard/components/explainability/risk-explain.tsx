import Link from "next/link";
import { ChartPanel, DataTable } from "@/components/charts/chart-panel";
import { Legend, SwatchKey, TooltipCard, TooltipRow } from "@/components/charts/chart-parts";
import { Panel } from "@/components/data/panel";
import { RiskLightTag } from "@/components/risk-ranking/risk-light";
import { RiskUnavailable } from "@/components/risk-ranking/unavailable";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { BusinessView, RankingCheck } from "@/components/explainability/business-view";
import { RankChange } from "@/components/explainability/rank-change";
import { getRiskDay, getRiskExplanation, getRiskScorecard, getRiskSummary } from "@/lib/data";
import type { ExplainedModel, RiskExplanation, RiskLight } from "@/lib/data";
import { DASH, egp, int, num, pct, session } from "@/lib/format";
import { DEFAULT_METRIC, metricParam, type MetricId } from "@/lib/metrics";
import { MODEL_PARAM, MODELS } from "@/lib/models";
import { cn } from "@/lib/utils";

type Company = RiskExplanation["companies"][number];
const RISKIER = "var(--div-neg)";
const CALMER = "var(--div-pos)";
/** Score units ×100, so a push reads as "+12.3 points". */
const pts = (v: number) => num(v * 100, 1, true);

const VERDICT: Record<RiskLight, string> = {
  red: "High expected volatility. Expect wider price swings than most peers over the next 20 sessions, in either direction.",
  yellow: "Medium expected volatility. Expect price swings close to the peer average over the next 20 sessions.",
  green: "Low expected volatility. Expect smaller price swings than most peers over the next 20 sessions. It can still fall.",
};

type Unit = RiskExplanation["features"][number]["unit"];
/** A measure in its own unit; null (a news measure on a day without news) reads as a dash, never as zero. */
const value = (unit: Unit, v: number | null) => {
  if (v == null) return DASH;
  if (unit === "egp") return v >= 1e6 ? `${egp(v / 1e6, 1)}m` : `${egp(v / 1e3, 0)}k`;
  if (unit === "count") return int(v);
  if (unit === "num") return num(v, 2, true);
  return pct(v);
};
const standing = (place: number | null, total: number) => (place == null ? DASH : `${place} of ${total}`);

/** What each model is fed, said once for the "what drives the model" footnote. */
const INPUTS: Record<ExplainedModel, string> = {
  price: "The model uses prices and trading only, no news.",
  sentiment: "The model uses prices and trading plus six measures of the tone of the news, from Laya.",
  analysis: "The model uses prices and trading plus six measures of news tone from Laya and four measures of the news events the JAIS LLM found in approved articles.",
  newsOnly: "The model uses no prices: only six measures of news tone from Laya and four measures of the news events the JAIS LLM found in approved articles.",
};

/** Why the biggest factor matters, said in one clause after "… carries 40% of the model:". */
const DRIVER: Record<string, string> = {
  usual: "companies that have been volatile for months are expected to stay volatile",
  recent: "the last week's price swings weigh most",
  month: "the last month's price swings weigh most",
  trading: "how heavily a company is traded weighs most",
  news: "the tone of each company's news weighs most",
  events: "what the news reports, and how much of it, weighs most",
};
const isNews = (group: string) => group === "news" || group === "events";

const groupPush = (c: Company, ex: RiskExplanation, group: string) => {
  const ids = new Set(ex.features.filter((f) => f.group === group).map((f) => f.id));
  return c.pushes.reduce((sum, p) => (ids.has(p.feature) ? sum + p.push : sum), 0);
};

const directionLegend = (
  <Legend
    items={[
      { key: "up", label: "Raises the volatility score", marker: <SwatchKey color={RISKIER} /> },
      { key: "down", label: "Lowers the volatility score", marker: <SwatchKey color={CALMER} /> },
    ]}
  />
);

/** Explains any of the four real models. Each is linear, so every push is exact, not estimated. */
export type ChangeOptions = { from: string | null; fromDates: string[]; fromMoved: string | null; defaultFrom: boolean; query: string };

/** `date` is already one of the model's prediction days (resolved by the shared context). */
export async function RiskExplain({ model = "price", date, ticker, metric = DEFAULT_METRIC, change }: { model?: ExplainedModel; date: string; ticker?: string; metric?: MetricId; change: ChangeOptions }) {
  const current = date;
  const [summary, card, result, day] = await Promise.all([getRiskSummary(model), getRiskScorecard(model), getRiskExplanation(current, model), getRiskDay(current)]);
  const scorecard = card.ok ? card.data : null;
  if (!summary.ok) return <RiskUnavailable problem={summary.problem} />;
  const { dates } = summary.data;
  // Prices and outcomes are the same whichever model ranked the day.
  const dayRows = day.ok ? day.data.rows : [];
  if (!result.ok) return <RiskUnavailable problem={result.problem} />;

  const ex = result.data;
  const wanted = ticker?.toUpperCase();
  const company = ex.companies.find((c) => c.ticker === wanted) ?? ex.companies[0];
  const groups = ex.groups.map((g) => ({ ...g, push: groupPush(company, ex, g.id) }));
  const direction = Math.sign(company.fromAverage) || 1;
  const main = groups.reduce((a, b) => (b.push * direction > a.push * direction ? b : a));
  const top = ex.groups.reduce((a, b) => (b.share > a.share ? b : a));
  const feature = new Map(ex.features.map((f) => [f.id, f]));
  const view = MODEL_PARAM[model];
  const mp = metricParam(metric);
  const rankingHref = `/risk-ranking?${new URLSearchParams({ ...(view ? { model: view } : {}), date: current, ...mp })}`;

  return (
    <div className="grid grid-cols-12 gap-6">
      <div className="col-span-12 flex flex-wrap items-center justify-between gap-x-6 gap-y-3">
        <p className="text-body text-text-2">
          Explaining {MODELS[model].name}&rsquo;s ranking of <span className="font-semibold text-foreground">{session(current)}</span>.{" "}
          <Link href={rankingHref} className="font-medium text-link hover:underline">See the full ranking</Link>
        </p>
      </div>

      <BusinessView ticker={company.ticker} rank={company.rank} total={ex.companies.length} light={company.light}
        row={dayRows.find((r) => r.ticker === company.ticker)} provenance={result.provenance} />

      <RankingCheck ex={ex} rows={dayRows} scorecard={scorecard} metric={metric} modelLabel={MODELS[model].label} provenance={result.provenance} />

      <Panel
        id="why"
        className="col-span-12 scroll-mt-20"
        title={`Why ${company.ticker} ranks ${company.rank} of ${ex.companies.length}: the reasons in plain words`}
        description="What the model saw on this day, compared with the other companies, and how much each factor moved the volatility score."
        provenance={result.provenance}
        footnote={`${MODELS[model].inputs.includes("prices") ? "Volatility: how much a price typically moves in a day, up or down. Annualised: the same figure scaled to a year. " : ""}Peer median: the middle value of the 15 companies that day. Points: 100 points is the full width of the volatility score scale.${MODELS[model].inputs.includes("tone") ? " Net tone: Laya's positive minus negative probability, from -1 to +1. A dash means no news that day." : ""}${MODELS[model].inputs.includes("events") ? " News events: events the JAIS LLM found in articles the Evaluation Layer approved, over the last 20 sessions; pending means proposed, announced or approved but not yet done." : ""} This is not investment advice.`}
      >
        <div className="mb-4 flex flex-wrap items-center gap-x-3 gap-y-2">
          <RiskLightTag light={company.light} />
          <p className="text-body font-medium text-foreground">{VERDICT[company.light]}</p>
        </div>
        <ul className="grid gap-3 main-md:grid-cols-2">
          {company.notes
            .map((n) => ({ ...n, push: groupPush(company, ex, n.group) }))
            .sort((a, b) => Math.abs(b.push) - Math.abs(a.push))
            .map(({ push, ...n }) => (
              <li key={n.group} className="rounded-md border border-border p-4">
                <h3 className="text-body font-semibold text-foreground">{n.headline}</h3>
                <p className="mt-1 text-dense text-text-2">{n.evidence}</p>
                <p className="mt-2 text-dense text-muted-foreground">
                  {Math.abs(push) < 0.0005 ? (
                    "No effect on the volatility score"
                  ) : (
                    <>
                      {push > 0 ? "Raises" : "Lowers"} the volatility score by <span className="num font-semibold text-foreground">{num(Math.abs(push) * 100, 1)} points</span>
                    </>
                  )}
                </p>
              </li>
            ))}
        </ul>
      </Panel>

      <RankChange model={model} ticker={company.ticker} to={current} groups={ex.groups} {...change} />

      <ChartPanel
        id="breakdown"
        className="col-span-12 main-lg:col-span-7"
        title={`How the volatility score of ${company.ticker} adds up`}
        description={`${company.ticker} scores ${num(Math.abs(company.fromAverage) * 100, 1)} points ${company.fromAverage >= 0 ? "above" : "below"} that day's average company. The biggest part comes from "${main.label}" (${pts(main.push)}).`}
        provenance={result.provenance}
        legend={directionLegend}
        table={
          <DataTable
            caption={`What pushed the score of ${company.ticker}`}
            head={["Measure", company.ticker, "Peer median", "Standing", "Effect (points)"]}
            rows={company.pushes.map((p) => [feature.get(p.feature)?.label ?? p.feature, value(feature.get(p.feature)?.unit ?? "pct", p.value), value(feature.get(p.feature)?.unit ?? "pct", p.median), standing(p.place, ex.companies.length), pts(p.push)])}
          />
        }
        footnote="Read the factor totals in bold first. Several measures capture nearly the same thing, so a single one can point the other way to balance its neighbours."
      >
        <PushBars company={company} ex={ex} groups={groups} />
      </ChartPanel>

      <ChartPanel
        id="drivers"
        className="col-span-12 main-lg:col-span-5"
        title="What drives the model overall"
        description={`${top.label} carries ${pct(top.share, 0)} of the model: ${DRIVER[top.id] ?? "it weighs most"}.`}
        provenance={result.provenance}
        table={
          <DataTable
            caption="Average push of each feature over all days and companies"
            head={["Measure", "Factor", "Average effect (points)"]}
            rows={[...ex.features].sort((a, b) => b.size - a.size).map((f) => [f.label, ex.groups.find((g) => g.id === f.group)?.label ?? f.group, num(f.size * 100, 1)])}
          />
        }
        footnote={`Share of the total effect per factor, averaged over all ${dates.length} days. ${INPUTS[model]}`}
      >
        <ul className="flex flex-col gap-4">
          {ex.groups.map((g) => (
            <li key={g.id}>
              <div className="mb-1.5 flex items-baseline justify-between gap-3 text-body">
                <span className="font-medium text-foreground">{g.label}</span>
                <span className="num font-semibold text-foreground">{pct(g.share, 0)}</span>
              </div>
              <div className="h-3">
                <div className="h-full rounded-r-[4px]" style={{ width: `${(g.share / top.share) * 100}%`, background: isNews(g.id) ? "var(--series-news)" : "var(--series-price)" }} />
              </div>
              <p className="mt-1 text-caption text-muted-foreground">{MEANING[g.id]}</p>
            </li>
          ))}
        </ul>
      </ChartPanel>

      <Panel
        id="all-companies"
        className="col-span-12"
        title="All companies on this day"
        description="How many points each factor added to or took off the volatility score, compared with the average company. Choose a company to see its detail above."
        provenance={result.provenance}
      >
        <AllCompanies ex={ex} selected={company.ticker} view={view} metric={metric} />
      </Panel>
    </div>
  );
}

const MEANING: Record<string, string> = {
  usual: "Daily price changes and high-low ranges over 60 sessions and the full history",
  recent: "Daily price changes and high-low ranges over the last 5 sessions",
  month: "Daily volatility, downside volatility and the largest one-day move over 10 to 20 sessions",
  trading: "Average daily trading value (EGP) over 20 sessions",
  news: "Tone of the day's articles from Laya: net tone, negative probability, number of articles, disagreement, change and surprise",
  events: "Events the JAIS LLM found in approved articles over the last 20 sessions: how many, how many still pending, how many strongly negative, and their tone",
};

/** Bar from a centre line: right = riskier, left = calmer. */
function DivergingBar({ value, max, className }: { value: number; max: number; className?: string }) {
  const width = `${(Math.abs(value) / max) * 50}%`;
  return (
    <span className={cn("relative block", className)}>
      <span aria-hidden className="absolute inset-y-0 left-1/2 w-px bg-border-strong" />
      <span
        aria-hidden
        className={cn("absolute inset-y-[3px]", value >= 0 ? "left-1/2 rounded-r-[4px]" : "right-1/2 rounded-l-[4px]")}
        style={{ width, background: value >= 0 ? RISKIER : CALMER }}
      />
    </span>
  );
}

function PushBars({ company, ex, groups }: { company: Company; ex: RiskExplanation; groups: { id: string; label: string; push: number }[] }) {
  const push = new Map(company.pushes.map((p) => [p.feature, p]));
  const max = Math.max(...groups.map((g) => Math.abs(g.push)), ...company.pushes.map((p) => Math.abs(p.push))) || 1;
  const row = "grid grid-cols-[minmax(0,15rem)_minmax(80px,1fr)_52px] items-center gap-3";
  return (
    <div className="flex flex-col gap-4">
      {groups.map((g) => (
        <div key={g.id}>
          <div className={row}>
            <span className="text-body font-semibold text-foreground">{g.label}</span>
            <DivergingBar value={g.push} max={max} className="h-6" />
            <span className="num text-right text-body font-semibold text-foreground">{pts(g.push)}</span>
          </div>
          <ul>
            {ex.features.filter((f) => f.group === g.id).map((f) => {
              const p = push.get(f.id);
              if (!p) return null;
              return (
                <li key={f.id}>
                  <Tooltip>
                    <TooltipTrigger asChild>
                      <div tabIndex={0} className={cn(row, "cursor-default rounded-sm hover:bg-surface-2")}>
                        <span className="pl-3 text-caption text-muted-foreground">{f.label}</span>
                        <DivergingBar value={p.push} max={max} className="h-4 opacity-60" />
                        <span className="num text-right text-caption text-muted-foreground">{pts(p.push)}</span>
                      </div>
                    </TooltipTrigger>
                    <TooltipContent className="border-0 bg-transparent p-0 shadow-none" side="top">
                      <TooltipCard title={f.label}>
                        <TooltipRow label={company.ticker} value={value(f.unit, p.value)} />
                        <TooltipRow label="Peer median" value={value(f.unit, p.median)} />
                        <TooltipRow label="Standing (1 = highest)" value={standing(p.place, ex.companies.length)} />
                        <TooltipRow label="Effect on the score" value={`${pts(p.push)} points`} />
                      </TooltipCard>
                    </TooltipContent>
                  </Tooltip>
                </li>
              );
            })}
          </ul>
        </div>
      ))}
      <div className={cn(row, "border-t border-border pt-3")}>
        <span className="text-body font-semibold text-foreground">Total, compared with average</span>
        <span />
        <span className="num text-right text-body font-semibold text-foreground">{pts(company.fromAverage)}</span>
      </div>
    </div>
  );
}

function AllCompanies({ ex, selected, view, metric }: { ex: RiskExplanation; selected: string; view: string | null; metric: MetricId }) {
  const rows = ex.companies.map((c) => ({ c, cells: ex.groups.map((g) => groupPush(c, ex, g.id)) }));
  const max = Math.max(...rows.flatMap((r) => r.cells.map(Math.abs))) || 1;
  const th = "px-3 py-2 text-caption font-medium whitespace-nowrap text-muted-foreground";
  return (
    <div className="overflow-x-auto" tabIndex={0} role="region" aria-label="Pushes for all companies">
      <table className="w-full min-w-[860px] border-collapse text-body">
        <caption className="sr-only">Points added by each feature group for every company</caption>
        <thead className="border-b border-border text-left">
          <tr>
            <th scope="col" className={th}>Rank</th>
            <th scope="col" className={th}>Company</th>
            <th scope="col" className={th}>Volatility group</th>
            {ex.groups.map((g) => <th key={g.id} scope="col" className="px-3 py-2 align-bottom text-caption font-medium text-muted-foreground">{g.label}</th>)}
            <th scope="col" className={`${th} text-right`}>Total</th>
          </tr>
        </thead>
        <tbody>
          {rows.map(({ c, cells }) => (
            <tr key={c.ticker} className={cn("border-b border-border last:border-0", c.ticker === selected ? "bg-surface-3" : "hover:bg-surface-2")}>
              <td className="num px-3 py-2 font-semibold text-foreground">{c.rank}</td>
              <th scope="row" className="px-3 py-2 text-left">
                <Link
                  href={`/explainability?${new URLSearchParams({ ...(view ? { model: view } : {}), date: ex.date, company: c.ticker, ...metricParam(metric) })}#business`}
                  aria-current={c.ticker === selected ? "true" : undefined}
                  className="font-semibold text-link hover:underline"
                >
                  {c.ticker}
                </Link>
              </th>
              <td className="px-3 py-2"><RiskLightTag light={c.light} /></td>
              {cells.map((v, i) => (
                <td key={ex.groups[i].id} className="px-3 py-2">
                  <span className="grid grid-cols-[1fr_44px] items-center gap-2">
                    <DivergingBar value={v} max={max} className="h-5 min-w-[70px]" />
                    <span className="num text-right text-caption text-text-2">{pts(v)}</span>
                  </span>
                </td>
              ))}
              <td className="num px-3 py-2 text-right font-semibold text-foreground">{pts(c.fromAverage)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
