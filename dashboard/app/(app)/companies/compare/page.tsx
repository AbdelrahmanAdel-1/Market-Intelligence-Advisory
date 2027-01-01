import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";
import Link from "next/link";
import { Suspense } from "react";
import { ArrowRight, GitCompareArrows } from "lucide-react";
import { ChartPanel, DataTable } from "@/components/charts/chart-panel";
import { Legend, LineKey } from "@/components/charts/chart-parts";
import { CompareLines } from "@/components/compare/compare-lines";
import { CompanyPicker } from "@/components/compare/company-picker";
import { ContextBar } from "@/components/context/context-bar";
import { ModelTag } from "@/components/context/model-tag";
import { PageHeader } from "@/components/data/page-header";
import { Panel } from "@/components/data/panel";
import { EmptyState, PanelSkeleton } from "@/components/data/states";
import { RiskUnavailable } from "@/components/risk-ranking/unavailable";
import { getModelHistory, getPocDaily, getRiskDay, getRiskExplanation, getWeeklyVolatility, listPocCompanies } from "@/lib/data";
import type { RiskExplanation } from "@/lib/data";
import { COMPANY_STYLE, MAX_COMPARE, droppedCompanies, parseCompanies, summarise } from "@/lib/compare";
import { CONTEXT_KEYS, one } from "@/lib/context";
import { DASH, date as fmtDate, num, pct } from "@/lib/format";
import { MODEL_PARAM, MODELS } from "@/lib/models";
import { resolveContext, type SearchParams } from "@/lib/model-context";
import { cn } from "@/lib/utils";
import { arN, bi, listOf } from "@/lib/bi";
import { GROUP_AR } from "@/i18n/data-ar";

export async function generateMetadata(): Promise<Metadata> {
  return { title: (await getTranslations("pages"))("compare.title") };
}

const RAISES = "var(--div-neg)";
const LOWERS = "var(--div-pos)";

export default async function ComparePage({ searchParams }: { searchParams: Promise<SearchParams> }) {
  const tp = await getTranslations("pages");
  return (
    <>
      <PageHeader
        title={tp("compare.title")}
        description={tp("compare.description")}
      />
      <Suspense fallback={<PanelSkeleton height={640} />}>
        <View searchParams={searchParams} />
      </Suspense>
    </>
  );
}

/** Link to this page with other companies, keeping model and date. */
function compareHref(params: SearchParams, tickers: string[]) {
  const q = new URLSearchParams();
  for (const k of CONTEXT_KEYS) {
    const v = one(params[k]);
    if (v && k !== "company") q.set(k, v);
  }
  q.set("companies", tickers.join(","));
  q.set("company", tickers[0]);
  return `/companies/compare?${q}`;
}

const weekStart = (iso: string) => {
  const d = new Date(`${iso}T00:00:00Z`);
  d.setUTCDate(d.getUTCDate() - d.getUTCDay());
  return d.toISOString().slice(0, 10);
};
const mean = (v: number[]) => (v.length ? v.reduce((a, b) => a + b, 0) / v.length : null);

async function View({ searchParams }: { searchParams: Promise<SearchParams> }) {
  const params = await searchParams;
  const [ctx, list] = await Promise.all([resolveContext(params), listPocCompanies()]);
  if (!ctx.ok) return <RiskUnavailable problem={ctx.problem} />;
  if (!list.ok) return <RiskUnavailable problem={list.problem} />;
  const { model, date } = ctx;
  const m = MODELS[model];
  const options = list.data.map((c) => ({ ticker: c.ticker, name: c.nameEn }));
  const known = options.map((o) => o.ticker);
  let tickers = parseCompanies(params.companies, known);
  if (!tickers.length && ctx.company && known.includes(ctx.company)) tickers = [ctx.company];
  const name = new Map(options.map((o) => [o.ticker, o.name]));
  const dropped = droppedCompanies(params.companies, tickers, known);
  const droppedNote = [
    dropped.extra.length > 0 && bi(`${listOf(dropped.extra)} left out: up to ${MAX_COMPARE} companies can be compared at once.`,
      `تُركت ${listOf(dropped.extra)}: يمكن مقارنة ${MAX_COMPARE} شركات على الأكثر في المرة الواحدة.`),
    dropped.unknown.length > 0 && bi(`${listOf(dropped.unknown)} ${dropped.unknown.length === 1 ? "is" : "are"} not among the 15 companies in this prototype.`,
      `${listOf(dropped.unknown)} ليست ضمن الشركات الـ15 في هذا النموذج الأولي.`),
  ].filter(Boolean) as string[];

  const bar = (
    <ContextBar ctx={ctx} path="/companies/compare" params={params} />
  );
  const picker = (
    <div className="mb-6">
      <CompanyPicker selected={tickers} options={options} />
      {droppedNote.length > 0 && (
        <p role="note" data-compare-dropped className="mt-2 text-dense text-text-2">{droppedNote.join(" ")}</p>
      )}
    </div>
  );

  if (tickers.length < 2) {
    // Suggestions from the selected model's real ranking on this day.
    const day = await getRiskDay(date, model);
    const rows = day.ok ? [...day.data.rows].sort((a, b) => a.rank - b.rank) : [];
    const suggestions: { label: string; tickers: string[] }[] = [];
    if (rows.length >= 2) {
      if (tickers.length === 1) {
        const i = rows.findIndex((r) => r.ticker === tickers[0]);
        const near = [rows[i - 1], rows[i + 1]].filter(Boolean).map((r) => r.ticker);
        if (near.length) suggestions.push({ label: bi(`${tickers[0]} and its neighbours in model ${m.letter}'s ranking`, `${tickers[0]} وجيرانها في ترتيب النموذج ${m.letter}`), tickers: [tickers[0], ...near] });
        const far = rows[i < rows.length / 2 ? rows.length - 1 : 0].ticker;
        if (far !== tickers[0]) suggestions.push({ label: bi(`${tickers[0]} against the other end of the ranking (${far})`, `${tickers[0]} مقابل الطرف الآخر من الترتيب (${far})`), tickers: [tickers[0], far] });
      } else {
        suggestions.push({ label: bi(`Top two of model ${m.letter} on ${fmtDate(date)}`, `أول اثنتين في النموذج ${m.letter} يوم ${fmtDate(date)}`), tickers: [rows[0].ticker, rows[1].ticker] });
        suggestions.push({ label: bi(`First against last on ${fmtDate(date)}`, `الأولى مقابل الأخيرة يوم ${fmtDate(date)}`), tickers: [rows[0].ticker, rows.at(-1)!.ticker] });
      }
    }
    return (
      <>
        {bar}
        {picker}
        <div className="rounded-lg border border-border bg-surface-1">
          <EmptyState
            icon={GitCompareArrows}
            title={tickers.length ? bi(`Add one or two companies to compare with ${tickers[0]}`, `أضف شركة أو شركتين للمقارنة مع ${tickers[0]}`) : bi("Choose two or three companies", "اختر شركتين أو ثلاثًا")}
            action={
              suggestions.length ? (
                <ul className="mt-1 grid gap-2">
                  {suggestions.map((s) => (
                    <li key={s.label}>
                      <Link href={compareHref(params, s.tickers)} className="inline-flex items-center gap-1.5 text-body font-medium text-link hover:underline">
                        {s.label}: {s.tickers.join(", ")}
                        <ArrowRight className="size-4 rtl:-scale-x-100" aria-hidden />
                      </Link>
                    </li>
                  ))}
                </ul>
              ) : undefined
            }
          >
            {bi("Use “Add a company” above, or start from one of these suggestions.", "استخدم «أضف شركة» في الأعلى، أو ابدأ من أحد هذه الاقتراحات.")}
          </EmptyState>
        </div>
      </>
    );
  }

  const [history, daily, weekly, explanation] = await Promise.all([getModelHistory(model), getPocDaily(), getWeeklyVolatility(), getRiskExplanation(date, model)]);
  if (!history.ok) return <>{bar}<RiskUnavailable problem={history.problem} /></>;
  if (!daily.ok) return <>{bar}<RiskUnavailable problem={daily.problem} /></>;

  // One shared time axis for every chart: the study's ranked sessions.
  const sessions = daily.data.dates;
  const domain: [string, string] = [sessions[0], sessions.at(-1)!];

  const h = history.data;
  const col = tickers.map((t) => h.tickers.indexOf(t));
  const rankDates = h.days.map((d) => d.date);
  const places = tickers.map((_, k) => h.days.map((d) => (col[k] >= 0 ? d.ranks[col[k]] : null)));
  const todayIdx = rankDates.indexOf(date);
  const placeToday = tickers.map((_, k) => (todayIdx >= 0 ? places[k][todayIdx] : null));

  const daily15 = tickers.map((t) => daily.data.companies.find((c) => c.ticker === t)!);
  const base = daily15.map((c) => c.close.find((v) => v != null) ?? null);
  const indexed = daily15.map((c, k) => c.close.map((v) => (v == null || base[k] == null ? null : (v / base[k]!) * 100)));
  const lastClose = daily15.map((c) => [...c.close].reverse().find((v) => v != null) ?? null);
  const priceChange = tickers.map((_, k) => (base[k] && lastClose[k] ? lastClose[k]! / base[k]! - 1 : null));

  // News by EGX week on the same sessions: articles summed, tone averaged over sessions with news.
  const weeks = [...new Set(sessions.map(weekStart))];
  const newsWeeks = daily15.map((c) =>
    weeks.map((w) => {
      const idx = sessions.flatMap((s, i) => (weekStart(s) === w ? [i] : []));
      const tones = idx.flatMap((i) => (c.net[i] == null ? [] : [c.net[i]!]));
      return { articles: idx.reduce((s, i) => s + c.articles[i], 0), tone: mean(tones) };
    }),
  );
  const newsDays = daily15.map((c) => c.articles.filter((a) => a > 0).length);
  const tone = daily15.map((c) => mean(c.net.flatMap((v) => (v == null ? [] : [v]))));

  const wk = weekly.ok ? weekly.data : null;
  const wkIdx = wk ? wk.weeks.flatMap((w, i) => (w.end >= domain[0] && w.start <= domain[1] ? [i] : [])) : [];
  const wkDates = wk ? wkIdx.map((i) => wk.weeks[i].end) : [];
  const wkValues = wk ? tickers.map((t) => wkIdx.map((i) => wk.values[i][wk.tickers.indexOf(t)] ?? null)) : tickers.map(() => []);

  const ex = explanation.ok ? explanation.data : null;
  const drivers = ex ? driverRows(ex, tickers) : null;
  const driver = drivers?.filter((g) => g.id !== "total").reduce<{ label: string; pushes: number[] } | null>((best, g) => {
    const spread = Math.max(...g.pushes) - Math.min(...g.pushes);
    return !best || spread > Math.max(...best.pushes) - Math.min(...best.pushes) ? { label: g.label, pushes: g.pushes } : best;
  }, null) ?? null;

  const summary = summarise({
    letter: m.letter,
    day: fmtDate(date),
    companies: h.tickers.length,
    tickers,
    placeToday,
    places,
    weekly: wkValues,
    priceChange,
    priceFrom: fmtDate(domain[0]),
    priceTo: fmtDate(domain[1]),
    newsDays,
    sessions: sessions.length,
    tone,
    driver,
  });

  const legend = (
    <Legend items={tickers.map((t, k) => ({ key: t, label: `${t} (${COMPANY_STYLE[k].mark})`, marker: <LineKey series={COMPANY_STYLE[k]} /> }))} />
  );
  const view = MODEL_PARAM[model];
  const explainHref = (t: string) => `/explainability?${new URLSearchParams({ ...(view ? { model: view } : {}), date, company: t })}`;
  const tableOf = (dates: string[], values: (number | null)[][], f: (v: number) => string, caption: string) => (
    <DataTable caption={caption} head={[bi("Date", "التاريخ"), ...tickers]} rows={dates.map((d, i) => [fmtDate(d), ...values.map((v) => (v[i] == null ? DASH : f(v[i]!)))])} />
  );

  return (
    <>
      {bar}
      {picker}
      <div className="grid grid-cols-12 gap-6">
        <section id="differences" aria-labelledby="differences-title" className="col-span-12 scroll-mt-20 rounded-lg border border-border bg-surface-1 p-5 main-md:p-6" data-tour="compare-summary">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <h2 id="differences-title" className="text-title-lg font-semibold text-foreground">{bi("The main differences", "أهم الفروق")}</h2>
            <ModelTag model={model} size="sm" />
          </div>
          <ul className="mt-3 grid gap-2 text-lead text-text-2">
            {summary.map((s) => (
              <li key={s} className="flex gap-2.5"><span aria-hidden className="mt-2.5 size-1.5 shrink-0 rounded-full bg-accent-ink" />{s}</li>
            ))}
          </ul>
          <p className="mt-3 text-caption text-muted-foreground">
            {bi("Written by fixed rules from the values below, not by an AI model. A high place means larger expected price moves, up or down; it is not a forecast of losses and not investment advice.", "مكتوبة بقواعد ثابتة من القيم أدناه، لا بنموذج ذكاء اصطناعي. المركز المرتفع يعني تحركات سعرية متوقعة أكبر، صعودًا أو هبوطًا؛ وليس توقعًا للخسائر ولا نصيحة استثمارية.")}
          </p>
        </section>

        <ChartPanel
          id="rank-history"
          className="col-span-12 main-lg:col-span-7"
          title={bi(`Place in model ${m.letter}'s volatility ranking`, `المركز في ترتيب التذبذب للنموذج ${m.letter}`)}
          description={bi(
            `1 = largest expected moves among ${h.tickers.length}. ${rankDates.length} prediction days${model === "price" ? "" : "; the model has no predictions outside its two test periods, so the line has gaps"}.`,
            `1 = أكبر تحركات متوقعة بين ${h.tickers.length}. ${arN(rankDates.length, "يوم توقع", "أيام توقع", "يوما توقع")}${model === "price" ? "" : "؛ لا توقعات للنموذج خارج فترتي الاختبار، لذا في الخط فراغات"}.`,
          )}
          legend={legend}
          table={tableOf(rankDates, places, (v) => `${v}`, bi(`Place of each company in model ${m.letter}'s ranking`, `مركز كل شركة في ترتيب النموذج ${m.letter}`))}
        >
          <CompareLines dates={rankDates} tickers={tickers} values={places} format="rank" domain={domain} label={bi(`Place in model ${m.letter}'s ranking over time`, `المركز في ترتيب النموذج ${m.letter} عبر الزمن`)} marker={date} step nullNote={bi("no prediction", "لا توقع")} height={330} />
        </ChartPanel>

        <Panel
          id="drivers"
          className="col-span-12 main-lg:col-span-5"
          title={bi(`What drives model ${m.letter} on ${fmtDate(date)}`, `ما يحرّك النموذج ${m.letter} يوم ${fmtDate(date)}`)}
          description={bi("Points each factor adds to or takes off the score, compared with the average company that day.", "النقاط التي يضيفها كل عامل إلى الدرجة أو يطرحها منها، مقارنةً بالشركة المتوسطة في ذلك اليوم.")}
          footnote={bi("Points: the score ×100. Exact, because the model is linear.", "النقاط: الدرجة ×100. دقيقة، لأن النموذج خطّي.")}
        >
          {drivers ? (
            <DriverTable rows={drivers} tickers={tickers} />
          ) : (
            <p className="text-body text-text-2">{bi("The explanation for this day is not available. Try another prediction date.", "تفسير هذا اليوم غير متاح. جرّب تاريخ توقع آخر.")}</p>
          )}
          <ul className="mt-4 flex flex-wrap gap-x-4 gap-y-1 text-dense">
            {tickers.map((t) => (
              <li key={t}><Link href={`${explainHref(t)}#why`} className="font-medium text-link hover:underline">{bi(`Why ${t} ranks here`, `لماذا ${t} في هذا المركز`)}</Link></li>
            ))}
          </ul>
        </Panel>

        <ChartPanel
          id="actual-volatility"
          className="col-span-12 main-lg:col-span-6"
          title={bi("What actually happened: weekly volatility", "ما حدث فعلًا: التذبذب الأسبوعي")}
          description={bi("Standard deviation of daily returns in each EGX week (at least 3 returns). The same for every model.", "الانحراف المعياري للعوائد اليومية في كل أسبوع تداول في البورصة المصرية (3 عوائد على الأقل). واحد لكل النماذج.")}
          legend={legend}
          table={tableOf(wkDates, wkValues, (v) => pct(v), bi("Weekly volatility of each company", "التذبذب الأسبوعي لكل شركة"))}
        >
          {wk ? (
            <CompareLines dates={wkDates} tickers={tickers} values={wkValues} format="pct" domain={domain} label={bi("Weekly volatility of each company", "التذبذب الأسبوعي لكل شركة")} marker={date} nullNote={bi("too few trading days", "أيام تداول قليلة جدًا")} />
          ) : (
            <p className="text-body text-text-2">{bi("Weekly volatility is not available right now.", "التذبذب الأسبوعي غير متاح الآن.")}</p>
          )}
        </ChartPanel>

        <ChartPanel
          id="price"
          className="col-span-12 main-lg:col-span-6"
          title={bi("Price, indexed to 100", "السعر، منسوبًا إلى 100")}
          description={bi(`Adjusted close, ${fmtDate(domain[0])} = 100, so companies with different prices can be compared.`, `الإغلاق المعدّل، ${fmtDate(domain[0])} = 100، لتمكن مقارنة شركات بأسعار مختلفة.`)}
          legend={legend}
          table={tableOf(sessions, indexed, (v) => num(v, 1), bi("Adjusted close indexed to 100 on the first trading day", "الإغلاق المعدّل منسوبًا إلى 100 في أول يوم تداول"))}
        >
          <CompareLines dates={sessions} tickers={tickers} values={indexed} format="index" domain={domain} label={bi("Adjusted close indexed to 100", "الإغلاق المعدّل منسوبًا إلى 100")} marker={date} nullNote={bi("no price", "لا سعر")} />
        </ChartPanel>

        <ChartPanel
          id="news-coverage"
          className="col-span-12 main-lg:col-span-6"
          title={bi("News coverage", "التغطية الإخبارية")}
          description={bi("Articles about the company per EGX week, as linked to it by the news layer. Zero means no articles that week.", "المقالات عن الشركة في كل أسبوع تداول، كما ربطها بها نظام الأخبار. الصفر يعني لا مقالات في ذلك الأسبوع.")}
          legend={legend}
          table={tableOf(weeks, newsWeeks.map((c) => c.map((w) => w.articles)), (v) => num(v, 0), bi("Articles per week", "المقالات في كل أسبوع"))}
        >
          <CompareLines dates={weeks} tickers={tickers} values={newsWeeks.map((c) => c.map((w) => w.articles))} format="count" domain={domain} label={bi("Articles per week", "المقالات في كل أسبوع")} marker={date} step />
        </ChartPanel>

        <ChartPanel
          id="news-tone"
          className="col-span-12 main-lg:col-span-6"
          title={bi("News tone", "نبرة الأخبار")}
          description={bi("Average net news tone (positive minus negative, −1 to +1) over the week's trading days with news. Weeks without news are gaps, not neutral.", "متوسط صافي نبرة الأخبار (الإيجابي ناقص السلبي، من −1 إلى +1) في أيام التداول التي فيها أخبار من الأسبوع. الأسابيع بلا أخبار فراغات، وليست محايدة.")}
          legend={legend}
          table={tableOf(weeks, newsWeeks.map((c) => c.map((w) => w.tone)), (v) => num(v, 2, true), bi("Average net tone per week", "متوسط صافي النبرة في كل أسبوع"))}
        >
          <CompareLines dates={weeks} tickers={tickers} values={newsWeeks.map((c) => c.map((w) => w.tone))} format="tone" domain={domain} label={bi("Average net tone per week", "متوسط صافي النبرة في كل أسبوع")} marker={date} nullNote={bi("no news", "لا أخبار")} />
        </ChartPanel>

        <section className="col-span-12 flex flex-wrap items-center gap-x-6 gap-y-2 text-dense text-muted-foreground" aria-label={bi("Company pages", "صفحات الشركات")}>
          {tickers.map((t) => (
            <Link key={t} href={`/companies/${t}`} className="font-medium text-link hover:underline">{bi(`${t}: ${name.get(t)} company page`, `${t}: صفحة شركة ${name.get(t)}`)}</Link>
          ))}
        </section>
      </div>
    </>
  );
}

type DriverRow = { id: string; label: string; pushes: number[] };

function driverRows(ex: RiskExplanation, tickers: string[]): DriverRow[] | null {
  const companies = tickers.map((t) => ex.companies.find((c) => c.ticker === t));
  if (companies.some((c) => !c)) return null;
  const rows = ex.groups.map((g) => {
    const ids = new Set(ex.features.filter((f) => f.group === g.id).map((f) => f.id));
    return { id: g.id, label: bi(g.label, GROUP_AR[g.id] ?? g.label), pushes: companies.map((c) => c!.pushes.reduce((s, p) => (ids.has(p.feature) ? s + p.push : s), 0)) };
  });
  rows.push({ id: "total", label: bi("Total, against the average", "المجموع، مقارنةً بالمتوسط"), pushes: companies.map((c) => c!.fromAverage) });
  return rows;
}

function DriverTable({ rows, tickers }: { rows: DriverRow[]; tickers: string[] }) {
  // Bars are scaled to the factors; the total is a figure only, so one large total does not flatten the bars.
  const max = Math.max(...rows.filter((r) => r.id !== "total").flatMap((r) => r.pushes.map(Math.abs))) || 1;
  return (
    <div className="overflow-x-auto" tabIndex={0} role="region" aria-label={bi("Points per factor for each company", "النقاط لكل عامل لكل شركة")}>
      <table className="w-full min-w-[300px] border-collapse text-dense">
        <caption className="sr-only">{bi("Points each factor adds for each compared company", "النقاط التي يضيفها كل عامل لكل شركة مقارَنة")}</caption>
        <thead>
          <tr className="border-b border-border text-start">
            <th scope="col" className="py-2 pe-3 text-start text-caption font-medium text-muted-foreground">{bi("Factor", "العامل")}</th>
            {tickers.map((t, k) => (
              <th key={t} scope="col" className="px-1.5 py-2 text-caption font-medium text-muted-foreground">
                <span className="inline-flex items-center gap-1.5"><LineKey series={COMPANY_STYLE[k]} />{t}</span>
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.id} className={cn("border-b border-border last:border-0", r.id === "total" && "border-t-2 border-t-border-strong font-semibold")}>
              <th scope="row" className="min-w-[7.5rem] py-2 pe-2 text-start font-medium text-foreground">{r.label}</th>
              {r.id === "total" ? r.pushes.map((v, k) => (
                <td key={tickers[k]} className="num px-1.5 py-2 text-end text-foreground">{num(v * 100, 1, true)}</td>
              )) : r.pushes.map((v, k) => (
                <td key={tickers[k]} className="px-1.5 py-2">
                  <span className="grid grid-cols-[2.75rem] items-center gap-1.5 main-sm:grid-cols-[minmax(24px,1fr)_2.75rem]">
                    <span className="relative hidden h-4 main-sm:block">
                      <span aria-hidden className="absolute inset-y-0 left-1/2 w-px bg-border-strong" />
                      <span aria-hidden className={cn("absolute inset-y-[2px]", v >= 0 ? "left-1/2 rounded-r-[3px]" : "right-1/2 rounded-l-[3px]")} style={{ width: `${(Math.abs(v) / max) * 50}%`, background: v >= 0 ? RAISES : LOWERS }} />
                    </span>
                    <span className="num text-end text-text-2">{num(v * 100, 1, true)}</span>
                  </span>
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
      <p className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-caption text-muted-foreground">
        <span className="inline-flex items-center gap-1.5"><span aria-hidden className="size-2.5 rounded-sm" style={{ background: RAISES }} />{bi("+ raises the score", "+ يرفع الدرجة")}</span>
        <span className="inline-flex items-center gap-1.5"><span aria-hidden className="size-2.5 rounded-sm" style={{ background: LOWERS }} />{bi("− lowers the score", "− يخفض الدرجة")}</span>
      </p>
    </div>
  );
}

