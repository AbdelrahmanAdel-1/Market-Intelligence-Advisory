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
import { bi } from "@/lib/bi";
import { evidenceAr, FEATURE_AR, GROUP_AR, REASON_AR } from "@/i18n/data-ar";

/** API names and notes in the app language (English from the API; Arabic from fixed tables and templates). */
const groupName = (g: { id: string; label: string }) => bi(g.label, GROUP_AR[g.id] ?? g.label);
const featureName = (f: { id: string; label: string } | undefined, id: string) => (f ? bi(f.label, FEATURE_AR[f.id] ?? f.label) : id);
const headline = (h: string) => bi(h, REASON_AR[h] ?? h);
const evidenceText = (e: string) => bi(e, evidenceAr(e));

type Company = RiskExplanation["companies"][number];
const RISKIER = "var(--div-neg)";
const CALMER = "var(--div-pos)";
/** Score units ×100, so a push reads as "+12.3 points". */
const pts = (v: number) => num(v * 100, 1, true);

const VERDICT = (light: RiskLight) => ({
  red: bi("High expected volatility. Expect wider price swings than most peers over the next 20 sessions, in either direction.", "تذبذب متوقع مرتفع. توقّع تقلبات سعرية أوسع من معظم الشركات الأخرى خلال أيام التداول الـ20 القادمة، صعودًا أو هبوطًا."),
  yellow: bi("Medium expected volatility. Expect price swings close to the peer average over the next 20 sessions.", "تذبذب متوقع متوسط. توقّع تقلبات سعرية قريبة من متوسط الشركات الأخرى خلال أيام التداول الـ20 القادمة."),
  green: bi("Low expected volatility. Expect smaller price swings than most peers over the next 20 sessions. It can still fall.", "تذبذب متوقع منخفض. توقّع تقلبات سعرية أصغر من معظم الشركات الأخرى خلال أيام التداول الـ20 القادمة. ومع ذلك قد ينخفض السعر."),
})[light];

type Unit = RiskExplanation["features"][number]["unit"];
/** A measure in its own unit; null (a news measure on a day without news) reads as a dash, never as zero. */
const value = (unit: Unit, v: number | null) => {
  if (v == null) return DASH;
  if (unit === "egp") return v >= 1e6 ? `${egp(v / 1e6, 1)}m` : `${egp(v / 1e3, 0)}k`;
  if (unit === "count") return int(v);
  if (unit === "num") return num(v, 2, true);
  return pct(v);
};
const standing = (place: number | null, total: number) => (place == null ? DASH : bi(`${place} of ${total}`, `${place} من ${total}`));

/** What each model is fed, said once for the "what drives the model" footnote. */
const INPUTS = (model: ExplainedModel) => ({
  price: bi("The model uses prices and trading only, no news.", "يستخدم النموذج الأسعار والتداول فقط، دون أخبار."),
  sentiment: bi("The model uses prices and trading plus six measures of the tone of the news.", "يستخدم النموذج الأسعار والتداول إضافة إلى ستة مقاييس لنبرة الأخبار."),
  analysis: bi("The model uses prices and trading plus six measures of news tone and four measures of the news events found in approved articles.", "يستخدم النموذج الأسعار والتداول إضافة إلى ستة مقاييس لنبرة الأخبار وأربعة مقاييس لأحداث الأخبار الموجودة في المقالات المقبولة."),
  newsOnly: bi("The model uses no prices: only six measures of news tone and four measures of the news events found in approved articles.", "لا يستخدم النموذج أي أسعار: فقط ستة مقاييس لنبرة الأخبار وأربعة مقاييس لأحداث الأخبار الموجودة في المقالات المقبولة."),
})[model];

/** Why the biggest factor matters, said in one clause after "… carries 40% of the model:". */
const DRIVER = (id: string): string | undefined => ({
  usual: bi("companies that have been volatile for months are expected to stay volatile", "الشركات التي ظلت متذبذبة لشهور يُتوقع أن تبقى متذبذبة"),
  recent: bi("the last week's price swings weigh most", "تقلبات الأسعار في الأسبوع الأخير هي الأثقل وزنًا"),
  month: bi("the last month's price swings weigh most", "تقلبات الأسعار في الشهر الأخير هي الأثقل وزنًا"),
  trading: bi("how heavily a company is traded weighs most", "حجم تداول الشركة هو الأثقل وزنًا"),
  news: bi("the tone of each company's news weighs most", "نبرة أخبار كل شركة هي الأثقل وزنًا"),
  events: bi("what the news reports, and how much of it, weighs most", "ما تذكره الأخبار، وكمّيته، هو الأثقل وزنًا"),
} as Record<string, string>)[id];
const isNews = (group: string) => group === "news" || group === "events";

const groupPush = (c: Company, ex: RiskExplanation, group: string) => {
  const ids = new Set(ex.features.filter((f) => f.group === group).map((f) => f.id));
  return c.pushes.reduce((sum, p) => (ids.has(p.feature) ? sum + p.push : sum), 0);
};

const directionLegend = () => (
  <Legend
    items={[
      { key: "up", label: bi("Raises the volatility score", "يرفع درجة التذبذب"), marker: <SwatchKey color={RISKIER} /> },
      { key: "down", label: bi("Lowers the volatility score", "يخفض درجة التذبذب"), marker: <SwatchKey color={CALMER} /> },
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
  const groups = ex.groups.map((g) => ({ ...g, label: groupName(g), push: groupPush(company, ex, g.id) }));
  const direction = Math.sign(company.fromAverage) || 1;
  const main = groups.reduce((a, b) => (b.push * direction > a.push * direction ? b : a));
  const top = ex.groups.reduce((a, b) => (b.share > a.share ? b : a));
  const topName = groupName(top);
  const inputs = MODELS[model].inputs;
  const feature = new Map(ex.features.map((f) => [f.id, f]));
  const view = MODEL_PARAM[model];
  const mp = metricParam(metric);
  const rankingHref = `/risk-ranking?${new URLSearchParams({ ...(view ? { model: view } : {}), date: current, ...mp })}`;

  return (
    <div className="grid grid-cols-12 gap-6">
      <div className="col-span-12 flex flex-wrap items-center justify-between gap-x-6 gap-y-3">
        <p className="text-body text-text-2">
          {bi(`Explaining ${MODELS[model].name}’s ranking of `, `شرح ترتيب ${MODELS[model].name} ليوم `)}<span className="font-semibold text-foreground">{session(current)}</span>.{" "}
          <Link href={rankingHref} className="font-medium text-link hover:underline">{bi("See the full ranking", "اعرض الترتيب كاملًا")}</Link>
        </p>
      </div>

      <BusinessView ticker={company.ticker} rank={company.rank} total={ex.companies.length} light={company.light}
        row={dayRows.find((r) => r.ticker === company.ticker)} provenance={result.provenance} />

      <RankingCheck ex={ex} rows={dayRows} scorecard={scorecard} metric={metric} modelLabel={MODELS[model].label} provenance={result.provenance} />

      <Panel
        id="why"
        className="col-span-12 scroll-mt-20"
        title={bi(`Why ${company.ticker} ranks ${company.rank} of ${ex.companies.length}: the reasons in plain words`, `لماذا تأتي ${company.ticker} في المرتبة ${company.rank} من ${ex.companies.length}: الأسباب بكلمات بسيطة`)}
        description={bi("What the model saw on this day, compared with the other companies, and how much each factor moved the volatility score.", "ما رآه النموذج في هذا اليوم مقارنة بالشركات الأخرى، ومقدار ما حرّك كل عامل درجة التذبذب.")}
        provenance={result.provenance}
        footnote={bi(
          `${inputs.includes("prices") ? "Volatility: how much a price typically moves in a day, up or down. Annualised: the same figure scaled to a year. " : ""}Peer median: the middle value of the 15 companies that day. Points: 100 points is the full width of the volatility score scale.${inputs.includes("tone") ? " Net tone: the positive minus the negative probability of the day's articles, from -1 to +1. A dash means no news that day." : ""}${inputs.includes("events") ? " News events: business events an AI found in articles that passed the quality checks, over the last 20 trading days; pending means proposed, announced or approved but not yet done." : ""} This is not investment advice.`,
          `${inputs.includes("prices") ? "التذبذب: مقدار تحرك السعر عادةً في يوم واحد، صعودًا أو هبوطًا. سنويًا: الرقم نفسه محسوبًا على سنة. " : ""}الوسيط بين الشركات: القيمة الوسطى للشركات الـ15 في ذلك اليوم. النقاط: 100 نقطة هي العرض الكامل لمقياس درجة التذبذب.${inputs.includes("tone") ? " صافي النبرة: احتمال الإيجابية ناقص احتمال السلبية لمقالات اليوم، من -1 إلى +1. الشرطة تعني عدم وجود أخبار في ذلك اليوم." : ""}${inputs.includes("events") ? " أحداث الأخبار: أحداث أعمال وجدها الذكاء الاصطناعي في مقالات اجتازت فحوصات الجودة، خلال آخر 20 يوم تداول؛ و«لم تكتمل بعد» تعني مقترحة أو معلنة أو معتمدة لكنها لم تُنفَّذ بعد." : ""} هذه ليست نصيحة استثمارية.`,
        )}
      >
        <div className="mb-4 flex flex-wrap items-center gap-x-3 gap-y-2">
          <RiskLightTag light={company.light} />
          <p className="text-body font-medium text-foreground">{VERDICT(company.light)}</p>
        </div>
        <ul className="grid gap-3 main-md:grid-cols-2">
          {company.notes
            .map((n) => ({ ...n, push: groupPush(company, ex, n.group) }))
            .sort((a, b) => Math.abs(b.push) - Math.abs(a.push))
            .map(({ push, ...n }) => (
              <li key={n.group} className="rounded-md border border-border p-4">
                <h3 className="text-body font-semibold text-foreground">{headline(n.headline)}</h3>
                <p className="mt-1 text-dense text-text-2">{evidenceText(n.evidence)}</p>
                <p className="mt-2 text-dense text-muted-foreground">
                  {Math.abs(push) < 0.0005 ? (
                    bi("No effect on the volatility score", "لا أثر على درجة التذبذب")
                  ) : (
                    <>
                      {bi(`${push > 0 ? "Raises" : "Lowers"} the volatility score by `, `${push > 0 ? "يرفع" : "يخفض"} درجة التذبذب بمقدار `)}<span className="num font-semibold text-foreground">{bi(`${num(Math.abs(push) * 100, 1)} points`, `${num(Math.abs(push) * 100, 1)} نقطة`)}</span>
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
        title={bi(`How the volatility score of ${company.ticker} adds up`, `كيف تتكوّن درجة تذبذب ${company.ticker}`)}
        description={bi(
          `${company.ticker} scores ${num(Math.abs(company.fromAverage) * 100, 1)} points ${company.fromAverage >= 0 ? "above" : "below"} that day's average company. The biggest part comes from "${main.label}" (${pts(main.push)}).`,
          `تحصل ${company.ticker} على ${num(Math.abs(company.fromAverage) * 100, 1)} نقطة ${company.fromAverage >= 0 ? "فوق" : "تحت"} الشركة المتوسطة في ذلك اليوم. الجزء الأكبر يأتي من «${main.label}» (${pts(main.push)}).`,
        )}
        provenance={result.provenance}
        legend={directionLegend()}
        table={
          <DataTable
            caption={bi(`What pushed the score of ${company.ticker}`, `ما الذي حرّك درجة ${company.ticker}`)}
            head={[bi("Measure", "المقياس"), company.ticker, bi("Peer median", "الوسيط بين الشركات"), bi("Standing", "الترتيب"), bi("Effect (points)", "الأثر (نقاط)")]}
            rows={company.pushes.map((p) => [featureName(feature.get(p.feature), p.feature), value(feature.get(p.feature)?.unit ?? "pct", p.value), value(feature.get(p.feature)?.unit ?? "pct", p.median), standing(p.place, ex.companies.length), pts(p.push)])}
          />
        }
        footnote={bi("Read the factor totals in bold first. Several measures capture nearly the same thing, so a single one can point the other way to balance its neighbours.", "اقرأ مجاميع العوامل بالخط العريض أولًا. عدة مقاييس تقيس الشيء نفسه تقريبًا، لذا قد يشير مقياس واحد في الاتجاه المعاكس ليوازن جيرانه.")}
      >
        <PushBars company={company} ex={ex} groups={groups} />
      </ChartPanel>

      <ChartPanel
        id="drivers"
        className="col-span-12 main-lg:col-span-5"
        title={bi("What drives the model overall", "ما الذي يحرّك النموذج عمومًا")}
        description={bi(`${topName} carries ${pct(top.share, 0)} of the model: ${DRIVER(top.id) ?? "it weighs most"}.`, `${topName} يحمل ${pct(top.share, 0)} من النموذج: ${DRIVER(top.id) ?? "وهو الأثقل وزنًا"}.`)}
        provenance={result.provenance}
        table={
          <DataTable
            caption={bi("Average push of each feature over all days and companies", "متوسط أثر كل مقياس على كل الأيام والشركات")}
            head={[bi("Measure", "المقياس"), bi("Factor", "العامل"), bi("Average effect (points)", "متوسط الأثر (نقاط)")]}
            rows={[...ex.features].sort((a, b) => b.size - a.size).map((f) => { const g = ex.groups.find((x) => x.id === f.group); return [featureName(f, f.id), g ? groupName(g) : f.group, num(f.size * 100, 1)]; })}
          />
        }
        footnote={bi(`Share of the total effect per factor, averaged over all ${dates.length} days. ${INPUTS(model)}`, `حصة كل عامل من الأثر الكلي، في المتوسط على كل الأيام الـ${dates.length}. ${INPUTS(model)}`)}
      >
        <ul className="flex flex-col gap-4">
          {ex.groups.map((g) => (
            <li key={g.id}>
              <div className="mb-1.5 flex items-baseline justify-between gap-3 text-body">
                <span className="font-medium text-foreground">{groupName(g)}</span>
                <span className="num font-semibold text-foreground">{pct(g.share, 0)}</span>
              </div>
              <div className="h-3">
                <div className="h-full rounded-e-[4px]" style={{ width: `${(g.share / top.share) * 100}%`, background: isNews(g.id) ? "var(--series-news)" : "var(--series-price)" }} />
              </div>
              <p className="mt-1 text-caption text-muted-foreground">{MEANING(g.id)}</p>
            </li>
          ))}
        </ul>
      </ChartPanel>

      <Panel
        id="all-companies"
        className="col-span-12"
        title={bi("All companies on this day", "كل الشركات في هذا اليوم")}
        description={bi("How many points each factor added to or took off the volatility score, compared with the average company. Choose a company to see its detail above.", "كم نقطة أضاف كل عامل إلى درجة التذبذب أو أنقص منها، مقارنة بالشركة المتوسطة. اختر شركة لترى تفاصيلها أعلاه.")}
        provenance={result.provenance}
      >
        <AllCompanies ex={ex} selected={company.ticker} view={view} metric={metric} />
      </Panel>
    </div>
  );
}

const MEANING = (id: string): string | undefined => ({
  usual: bi("Daily price changes and high-low ranges over 60 sessions and the full history", "تغيّرات السعر اليومية والفرق بين الأعلى والأدنى على مدى 60 يوم تداول وكل التاريخ"),
  recent: bi("Daily price changes and high-low ranges over the last 5 sessions", "تغيّرات السعر اليومية والفرق بين الأعلى والأدنى في آخر 5 أيام تداول"),
  month: bi("Daily volatility, downside volatility and the largest one-day move over 10 to 20 sessions", "التذبذب اليومي وتذبذب الهبوط وأكبر تحرك في يوم واحد على مدى 10 إلى 20 يوم تداول"),
  trading: bi("Average daily trading value (EGP) over 20 sessions", "متوسط قيمة التداول اليومية (بالجنيه) على مدى 20 يوم تداول"),
  news: bi("Tone of the day's articles: net tone, negative probability, number of articles, disagreement, change and surprise", "نبرة مقالات اليوم: صافي النبرة، واحتمال السلبية، وعدد المقالات، والاختلاف بينها، والتغيّر، والمفاجأة"),
  events: bi("Events found in approved articles over the last 20 trading days: how many, how many still pending, how many strongly negative, and their tone", "الأحداث الموجودة في المقالات المقبولة خلال آخر 20 يوم تداول: عددها، وكم منها لم يكتمل بعد، وكم منها سلبي بشدة، ونبرتها"),
} as Record<string, string>)[id];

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
            <span className="num text-end text-body font-semibold text-foreground">{pts(g.push)}</span>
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
                        <span className="ps-3 text-caption text-muted-foreground">{featureName(f, f.id)}</span>
                        <DivergingBar value={p.push} max={max} className="h-4 opacity-60" />
                        <span className="num text-end text-caption text-muted-foreground">{pts(p.push)}</span>
                      </div>
                    </TooltipTrigger>
                    <TooltipContent className="border-0 bg-transparent p-0 shadow-none" side="top">
                      <TooltipCard title={featureName(f, f.id)}>
                        <TooltipRow label={company.ticker} value={value(f.unit, p.value)} />
                        <TooltipRow label={bi("Peer median", "الوسيط بين الشركات")} value={value(f.unit, p.median)} />
                        <TooltipRow label={bi("Standing (1 = highest)", "الترتيب (1 = الأعلى)")} value={standing(p.place, ex.companies.length)} />
                        <TooltipRow label={bi("Effect on the score", "الأثر على الدرجة")} value={bi(`${pts(p.push)} points`, `${pts(p.push)} نقطة`)} />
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
        <span className="text-body font-semibold text-foreground">{bi("Total, compared with average", "المجموع، مقارنة بالمتوسط")}</span>
        <span />
        <span className="num text-end text-body font-semibold text-foreground">{pts(company.fromAverage)}</span>
      </div>
    </div>
  );
}

function AllCompanies({ ex, selected, view, metric }: { ex: RiskExplanation; selected: string; view: string | null; metric: MetricId }) {
  const rows = ex.companies.map((c) => ({ c, cells: ex.groups.map((g) => groupPush(c, ex, g.id)) }));
  const max = Math.max(...rows.flatMap((r) => r.cells.map(Math.abs))) || 1;
  const th = "px-3 py-2 text-caption font-medium whitespace-nowrap text-muted-foreground";
  return (
    <div className="overflow-x-auto" tabIndex={0} role="region" aria-label={bi("Effects for all companies", "الآثار لكل الشركات")}>
      <table className="w-full min-w-[860px] border-collapse text-body">
        <caption className="sr-only">{bi("Points added by each factor for every company", "النقاط التي أضافها كل عامل لكل شركة")}</caption>
        <thead className="border-b border-border text-start">
          <tr>
            <th scope="col" className={`${th} text-start`}>{bi("Rank", "المرتبة")}</th>
            <th scope="col" className={`${th} text-start`}>{bi("Company", "الشركة")}</th>
            <th scope="col" className={`${th} text-start`}>{bi("Volatility group", "مجموعة التذبذب")}</th>
            {ex.groups.map((g) => <th key={g.id} scope="col" className="px-3 py-2 text-start align-bottom text-caption font-medium text-muted-foreground">{groupName(g)}</th>)}
            <th scope="col" className={`${th} text-end`}>{bi("Total", "المجموع")}</th>
          </tr>
        </thead>
        <tbody>
          {rows.map(({ c, cells }) => (
            <tr key={c.ticker} className={cn("border-b border-border last:border-0", c.ticker === selected ? "bg-surface-3" : "hover:bg-surface-2")}>
              <td className="num px-3 py-2 font-semibold text-foreground">{c.rank}</td>
              <th scope="row" className="px-3 py-2 text-start">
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
                    <span className="num text-end text-caption text-text-2">{pts(v)}</span>
                  </span>
                </td>
              ))}
              <td className="num px-3 py-2 text-end font-semibold text-foreground">{pts(c.fromAverage)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
