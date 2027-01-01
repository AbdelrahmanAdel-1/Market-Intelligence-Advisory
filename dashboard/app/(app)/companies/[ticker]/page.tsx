import type { Metadata } from "next";
import { evidenceIn, GROUP_AR, reasonIn, sourceIn } from "@/i18n/data-ar";
import { currentLocale } from "@/lib/locale";
import { ArabicSource } from "@/components/news/arabic-source";
import { getLocale, getTranslations } from "next-intl/server";
import { industryIn } from "@/i18n/data-ar";
import Link from "next/link";
import { notFound } from "next/navigation";
import { Suspense } from "react";
import { ArrowLeft, ArrowRight, ExternalLink, GitCompareArrows } from "lucide-react";
import { ChartPanel, DataTable } from "@/components/charts/chart-panel";
import { PriceChart, ToneMonthsChart } from "@/components/company/poc-charts";
import { Legend, LineKey } from "@/components/charts/chart-parts";
import { CompareLines } from "@/components/compare/compare-lines";
import { ContextBar } from "@/components/context/context-bar";
import { Change, ToneTag } from "@/components/company/poc-parts";
import { PageHeader } from "@/components/data/page-header";
import { Panel } from "@/components/data/panel";
import { SegmentedLinks } from "@/components/data/segmented-links";
import { PanelSkeleton } from "@/components/data/states";
import { KpiTile } from "@/components/overview/kpi";
import { LIGHTS, RiskLightTag } from "@/components/risk-ranking/risk-light";
import { RiskUnavailable } from "@/components/risk-ranking/unavailable";
import { WatchButton } from "@/components/workspace/watch-button";
import { getModelHistory, getPocCompany, getRiskDay, getRiskExplanation, listPocCompanies } from "@/lib/data";
import type { ModelHistory, PocCompanyDetail, Provenance, RiskExplanation, RiskRow } from "@/lib/data/schemas";
import { MODEL_COLOR, MODEL_PARAM, MODELS } from "@/lib/models";
import { resolveContext, type ModelContext } from "@/lib/model-context";
import { DASH, date, egp, int, month, pct, session } from "@/lib/format";
import { cn } from "@/lib/utils";
import { arN, bi } from "@/lib/bi";

export async function generateMetadata(): Promise<Metadata> {
  return { title: (await getTranslations("pages"))("company.title") };
}

type SearchParams = Record<string, string | string[] | undefined>;

const REAL: Provenance = {
  kind: "real",
  // Shown through the provenance tag, which reads NOTE_AR in Arabic.
  note: "Real EGX prices, each model's daily volatility rank and reasons, and news tone for the study year (1 Aug 2021 to 31 Jul 2022).",
  sources: ["PostgreSQL: poc_stock_prices_daily, model_runs, predictions", "Laya output"],
};

const TABS = [{ id: "summary" }, { id: "price" }, { id: "risk" }, { id: "news" }] as const;
type Tab = (typeof TABS)[number]["id"];
const tabLabels = () => [
  { id: "summary", label: bi("Summary", "ملخص") },
  { id: "price", label: bi("Price", "السعر") },
  { id: "risk", label: bi("Volatility", "التذبذب") },
  { id: "news", label: bi("News", "الأخبار") },
];

const linkCls = "inline-flex items-center gap-1 text-dense font-medium text-link hover:underline";

export default function CompanyPage({ params, searchParams }: { params: Promise<{ ticker: string }>; searchParams: Promise<SearchParams> }) {
  return (
    <Suspense fallback={<PanelSkeleton height={560} />}>
      <CompanyBody params={params} searchParams={searchParams} />
    </Suspense>
  );
}

async function CompanyBody({ params, searchParams }: { params: Promise<{ ticker: string }>; searchParams: Promise<SearchParams> }) {
  const [{ ticker: raw }, query] = await Promise.all([params, searchParams]);
  const ticker = decodeURIComponent(raw).toUpperCase();
  const [result, list, ctx] = await Promise.all([getPocCompany(ticker), listPocCompanies(), resolveContext(query)]);
  if (!result.ok && result.problem === "empty") notFound();
  if (!result.ok) return <RiskUnavailable problem={result.problem} />;
  if (!ctx.ok) return <RiskUnavailable problem={ctx.problem} />;
  const detail = result.data;
  const { company: c } = detail;
  const tab: Tab = TABS.some((t) => t.id === query.tab) ? (query.tab as Tab) : "summary";
  const tickers = list.ok ? list.data.map((x) => x.ticker).sort() : [];
  // Tabs and company links keep the model and date.
  const keep = new URLSearchParams();
  if (MODEL_PARAM[ctx.model]) keep.set("model", MODEL_PARAM[ctx.model]!);
  if (typeof query.date === "string") keep.set("date", ctx.date);
  const withTab = (t: string, tk = c.ticker) => {
    const q = new URLSearchParams(keep);
    if (t !== "summary") q.set("tab", t);
    const qs = q.toString();
    return `/companies/${tk}${qs ? `?${qs}` : ""}`;
  };
  const href = (t: string) => withTab(t);
  const modelBased = tab === "summary" || tab === "risk";
  const [day, history, explanation] = modelBased
    ? await Promise.all([getRiskDay(ctx.date, ctx.model), tab === "risk" ? getModelHistory(ctx.model) : null, tab === "risk" ? getRiskExplanation(ctx.date, ctx.model) : null])
    : [null, null, null];
  const row = day?.ok ? day.data.rows.find((r) => r.ticker === c.ticker) ?? null : null;
  const [tn, locale] = await Promise.all([getTranslations("nav"), getLocale()]);
  // Arabic mode leads with the official Arabic name from our data, and shows the English one beside it.
  const [mainName, otherName, otherLang] = locale === "ar" && c.nameAr ? [c.nameAr, c.nameEn, "en"] : [c.nameEn, c.nameAr, "ar"];

  return (
    <>
      <Link href="/companies" className="mb-3 inline-flex items-center gap-1 text-dense text-muted-foreground hover:text-link">
        <ArrowLeft className="size-3.5 rtl:-scale-x-100" aria-hidden /> {tn("allCompanies")}
      </Link>
      <PageHeader
        title={<>{c.ticker} <span className="font-normal text-muted-foreground">· {mainName}</span></>}
        description={
          <span className="flex flex-wrap items-center gap-x-3 gap-y-1">
            <span>{industryIn(c.industry, locale)}</span>
            {otherName && <span dir={otherLang === "ar" ? "rtl" : "ltr"} lang={otherLang} className={otherLang === "ar" ? "ar" : undefined}>{otherName}</span>}
            <span className="num text-caption text-subtle">ISIN {c.isin}</span>
          </span>
        }
        provenance={REAL}
        actions={
          <>
            <Link
              href={`/companies/compare?${new URLSearchParams({ ...Object.fromEntries(keep), companies: c.ticker, company: c.ticker })}`}
              className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-border bg-surface-1 px-3 text-[13px] font-medium text-text-2 hover:border-border-strong"
            >
              <GitCompareArrows className="size-4" aria-hidden />
              {bi("Compare", "قارن")}<span className="sr-only">{bi(` ${c.ticker} with other companies`, ` ${c.ticker} بشركات أخرى`)}</span>
            </Link>
            <WatchButton ticker={c.ticker} />
          </>
        }
      />

      <div className="mb-6 flex flex-wrap items-center justify-between gap-3">
        <SegmentedLinks label={bi("Section", "القسم")} hideLabel options={tabLabels()} current={tab} href={href} />
        {tickers.length > 0 && (
          <nav aria-label={bi("Other companies", "شركات أخرى")} className="flex flex-wrap gap-1">
            {tickers.map((t) => (
              <Link key={t} href={withTab(tab, t)} aria-current={t === c.ticker ? "page" : undefined}
                className={cn("tap num justify-center rounded-md border px-1.5 py-0.5 text-[11px] font-medium", t === c.ticker ? "border-primary/60 bg-surface-3 text-foreground" : "border-transparent text-muted-foreground hover:border-border hover:text-foreground")}>
                {t}
              </Link>
            ))}
          </nav>
        )}
      </div>

      {modelBased && <ContextBar ctx={ctx} path={`/companies/${c.ticker}`} params={query} />}
      {tab === "summary" && <Summary d={detail} href={href} ctx={ctx} row={row} />}
      {tab === "price" && <PriceTab d={detail} />}
      {tab === "risk" && <RiskTab d={detail} ctx={ctx} row={row} history={history?.ok ? history.data : null} ex={explanation?.ok ? explanation.data : null} />}
      {tab === "news" && <NewsTab d={detail} />}
    </>
  );
}

function Summary({ d, href, ctx, row }: { d: PocCompanyDetail; href: (t: string) => string; ctx: ModelContext; row: RiskRow | null }) {
  const { company: c, news, prices } = d;
  const m = MODELS[ctx.model];
  return (
    <div className="grid gap-6">
      <div className="grid grid-cols-1 gap-4 main-sm:grid-cols-2 main-xl:grid-cols-4">
        <KpiTile label={bi("Last close", "آخر إغلاق")} provenance={REAL} value={egp(c.lastClose)} sub={c.lastDate ? bi(`On ${session(c.lastDate)}.`, `يوم ${session(c.lastDate)}.`) : undefined} />
        <KpiTile label={bi("Change over the year", "التغيّر خلال السنة")} provenance={REAL} value={<Change value={c.yearChange} className="text-[30px] leading-9 font-semibold [&_svg]:size-6" />} sub={bi("1 Aug 2021 to 31 Jul 2022, adjusted for dividends and splits.", "من 1 أغسطس 2021 إلى 31 يوليو 2022، معدّلًا للتوزيعات وتجزئة الأسهم.")} />
        <KpiTile label={bi(`Place in model ${m.letter}'s ranking`, `المركز في ترتيب النموذج ${m.letter}`)} provenance={REAL} value={row ? <span className="flex items-center gap-2">{row.rank}<span className="text-[15px] font-normal text-muted-foreground">{bi("of 15", "من 15")}</span></span> : DASH}
          sub={row ? <span className="flex flex-wrap items-center gap-1.5"><RiskLightTag light={row.light} /> {bi(`${LIGHTS[row.light].meaning.toLowerCase()}, on ${session(ctx.date)}.`, `${LIGHTS[row.light].meaning}، يوم ${session(ctx.date)}.`)}</span> : bi(`Model ${m.letter} has no prediction for this company on ${session(ctx.date)}.`, `لا يوجد توقع للنموذج ${m.letter} لهذه الشركة يوم ${session(ctx.date)}.`)} />
        <KpiTile label={bi("News", "الأخبار")} provenance={REAL} value={news.articles ? bi(`${int(news.articles)} articles`, arN(news.articles, "مقالة", "مقالات", "مقالتان")) : DASH} sub={news.articles ? bi(`${pct(news.negativeShare, 0)} read as negative, on ${int(news.newsDays)} days.`, `${pct(news.negativeShare, 0)} بدت سلبية، في ${arN(news.newsDays, "يوم", "أيام", "يومين")}.`) : bi("No articles in the study year (not the same as neutral news).", "لا مقالات في سنة الدراسة (وهذا ليس مثل الأخبار المحايدة).")} />
      </div>

      <div className="grid grid-cols-1 gap-6 main-lg:grid-cols-5">
        {row && (
          <Panel id="why" className="main-lg:col-span-2" title={bi("Why it ranks here", "لماذا هذا المركز")} description={bi(`${m.name[0].toUpperCase()}${m.name.slice(1)} after the close of ${session(ctx.date)}, for the next 20 trading days.`, `${m.name} بعد إغلاق ${session(ctx.date)}، لأيام التداول الـ20 التالية.`)}
            footnote={<Link href={href("risk")} className={linkCls}>{bi("Rank history and all reasons", "سجل المركز وكل الأسباب")} <ArrowRight className="size-3.5 rtl:-scale-x-100" aria-hidden /></Link>}>
            <p className="text-[15px] font-semibold text-foreground">{reasonIn(row.reason, currentLocale())}</p>
            <p className="mt-1 text-dense text-text-2">{evidenceIn(row.evidence, currentLocale())}</p>
            <p className="mt-3 text-caption text-muted-foreground">{bi("The rank measures expected price swings, not expected profit or loss. Place 1 is the company expected to swing the most.", "يقيس المركز تأرجح السعر المتوقع، لا الربح أو الخسارة المتوقعة. المركز 1 هو الشركة المتوقع أن تتأرجح أكثر.")}</p>
          </Panel>
        )}
        <Panel id="price-glance" className={row ? "main-lg:col-span-3" : "main-lg:col-span-5"} title={bi("Price over the year", "السعر خلال السنة")} description={bi("Adjusted closing price, EGP.", "سعر الإغلاق المعدّل، بالجنيه.")}
          footnote={<Link href={href("price")} className={linkCls}>{bi("Price details", "تفاصيل السعر")} <ArrowRight className="size-3.5 rtl:-scale-x-100" aria-hidden /></Link>}>
          <PriceChart prices={prices} height={180} />
        </Panel>
      </div>

      <Panel id="latest-news" title={bi("Latest news", "آخر الأخبار")} description={bi("The three most recent articles about the company, with the tone the AI read in each.", "أحدث ثلاث مقالات عن الشركة، مع النبرة التي قرأها الذكاء الاصطناعي في كل منها.")}
        footnote={<Link href={href("news")} className={linkCls}>{bi("News by month and more articles", "الأخبار حسب الشهر ومقالات أخرى")} <ArrowRight className="size-3.5 rtl:-scale-x-100" aria-hidden /></Link>}>
        <Headlines items={news.latest.slice(0, 3)} />
      </Panel>
    </div>
  );
}

function PriceTab({ d }: { d: PocCompanyDetail }) {
  const { prices, company: c } = d;
  if (prices.length === 0) return <Panel><p className="text-dense text-muted-foreground">{bi("No usable prices for this company in the study year.", "لا أسعار صالحة لهذه الشركة في سنة الدراسة.")}</p></Panel>;
  const hi = prices.reduce((a, b) => (b.adjClose > a.adjClose ? b : a));
  const lo = prices.reduce((a, b) => (b.adjClose < a.adjClose ? b : a));
  let peak = prices[0].adjClose;
  let drawdown = 0;
  for (const p of prices) {
    peak = Math.max(peak, p.adjClose);
    drawdown = Math.min(drawdown, p.adjClose / peak - 1);
  }
  const stats: [string, React.ReactNode, string][] = [
    [bi("Change over the year", "التغيّر خلال السنة"), <Change key="c" value={c.yearChange} />, bi("First to last trading day, adjusted.", "من أول يوم تداول إلى آخره، معدّلًا.")],
    [bi("Highest close", "أعلى إغلاق"), egp(hi.adjClose), session(hi.date)],
    [bi("Lowest close", "أدنى إغلاق"), egp(lo.adjClose), session(lo.date)],
    [bi("Largest fall from a peak", "أكبر هبوط من قمة"), pct(drawdown, 1, true), bi("Worst drop from a previous high.", "أسوأ انخفاض من أعلى سابق.")],
    [bi("Trading days", "أيام التداول"), int(prices.length), bi("Trading days with a usable price.", "أيام تداول لها سعر صالح.")],
  ];
  return (
    <div className="grid gap-6">
      <ChartPanel id="price" title={bi("Adjusted closing price", "سعر الإغلاق المعدّل")} description={bi("Every trading day of the study year, adjusted for dividends and splits so the moves are comparable. Hover for the price as traded.", "كل يوم تداول في سنة الدراسة، معدّلًا للتوزيعات وتجزئة الأسهم لتكون الحركات قابلة للمقارنة. مرّر المؤشر لترى السعر كما جرى تداوله.")}
        provenance={REAL}
        table={<DataTable caption={bi("Daily closing price", "سعر الإغلاق اليومي")} head={bi(["Trading day", "Adjusted close (EGP)", "Close as traded (EGP)"], ["يوم التداول", "الإغلاق المعدّل (جنيه)", "الإغلاق كما جرى تداوله (جنيه)"])}
          rows={[...prices].reverse().map((p) => [date(p.date), egp(p.adjClose), egp(p.close)])} />}
        footnote={bi("Missing trading days are left as gaps; no price is filled in.", "أيام التداول الناقصة تُترك فراغات؛ ولا يُملأ أي سعر.")}>
        <PriceChart prices={prices} height={300} />
      </ChartPanel>
      <dl className="grid grid-cols-2 gap-3 main-md:grid-cols-3 main-xl:grid-cols-5">
        {stats.map(([term, value, note]) => (
          <div key={term} className="rounded-lg border border-border bg-surface-1 p-3.5">
            <dt className="text-caption font-medium text-muted-foreground">{term}</dt>
            <dd className="num mt-1 text-[17px] font-semibold text-foreground">{value}</dd>
            <dd className="mt-0.5 text-caption text-subtle">{note}</dd>
          </div>
        ))}
      </dl>
    </div>
  );
}

function RiskTab({ d, ctx, row, history, ex }: { d: PocCompanyDetail; ctx: ModelContext; row: RiskRow | null; history: ModelHistory | null; ex: RiskExplanation | null }) {
  const { company: c } = d;
  const m = MODELS[ctx.model];
  if (!history) return <RiskUnavailable problem="empty" />;
  const col = history.tickers.indexOf(c.ticker);
  const dates = history.days.map((x) => x.date);
  const ranks = history.days.map((x) => (col >= 0 ? x.ranks[col] : null));
  const actual = history.days.map((x) => (col >= 0 ? x.actual[col] : null));
  const styles = [{ color: MODEL_COLOR[ctx.model] }, { color: "var(--series-bench)", dash: "2 3" }];
  const names = [bi(`Model ${m.letter}`, `النموذج ${m.letter}`), bi("Actual", "الفعلي")];
  const notes = ex?.companies.find((x) => x.ticker === c.ticker)?.notes ?? [];
  const view = MODEL_PARAM[ctx.model];
  const explain = `/explainability?${new URLSearchParams({ ...(view ? { model: view } : {}), date: ctx.date, company: c.ticker })}`;
  const ranking = `/risk-ranking?${new URLSearchParams({ ...(view ? { model: view } : {}), date: ctx.date })}`;
  return (
    <div className="grid gap-6">
      <ChartPanel id="rank-history" title={bi(`Place in model ${m.letter}'s volatility ranking, day by day`, `المركز في ترتيب التذبذب للنموذج ${m.letter}، يومًا بيوم`)} description={bi(`Where ${m.name} placed ${c.ticker} among the 15 on each of its ${dates.length} prediction days, and what happened next: its actual place 20 trading days later.`, `أين وضع ${m.name} شركة ${c.ticker} بين الـ15 في كل يوم من أيام توقعه الـ${dates.length}، وماذا حدث بعدها: مركزها الفعلي بعد 20 يوم تداول.`)}
        provenance={REAL}
        legend={<Legend items={[{ key: "m", label: bi(`Model ${m.letter}: predicted place`, `النموذج ${m.letter}: المركز المتوقع`), marker: <LineKey series={styles[0]} /> }, { key: "a", label: bi("What happened next: actual place 20 trading days later", "ماذا حدث بعدها: المركز الفعلي بعد 20 يوم تداول"), marker: <LineKey series={styles[1]} /> }]} />}
        table={<DataTable caption={bi(`Place of ${c.ticker} in model ${m.letter}'s ranking`, `مركز ${c.ticker} في ترتيب النموذج ${m.letter}`)} head={bi(["Trading day", `Model ${m.letter}`, "Actual, 20 trading days later"], ["يوم التداول", `النموذج ${m.letter}`, "الفعلي، بعد 20 يوم تداول"])}
          rows={[...dates.keys()].reverse().map((i) => [date(dates[i]), ranks[i] ?? DASH, actual[i] ?? bi("not known yet", "لم يُعرف بعد")])} />}
        footnote={bi("1 = largest expected moves, up or down. The actual place is known only 20 trading days later, so the last weeks have none. Gaps are days without a prediction.", "1 = أكبر تحركات متوقعة، صعودًا أو هبوطًا. المركز الفعلي لا يُعرف إلا بعد 20 يوم تداول، لذا لا يظهر في الأسابيع الأخيرة. الفراغات أيام بلا توقع.")}>
        <CompareLines dates={dates} tickers={["model", "actual"]} names={names} styles={styles} values={[ranks, actual]} format="rank" domain={[dates[0], dates.at(-1)!]} label={bi(`Place of ${c.ticker} in model ${m.letter}'s ranking, and its actual place`, `مركز ${c.ticker} في ترتيب النموذج ${m.letter}، ومركزها الفعلي`)} marker={ctx.date} step nullNote="none" height={280} />
      </ChartPanel>

      <Panel id="reasons" title={bi(`What model ${m.letter} saw on ${session(ctx.date)}`, `ما رآه النموذج ${m.letter} يوم ${session(ctx.date)}`)} description={bi("The factors the model uses, from the one that weighed most for this company.", "العوامل التي يستخدمها النموذج، بدءًا بالأكثر تأثيرًا لهذه الشركة.")}
        footnote={
          <span className="flex flex-wrap gap-x-5 gap-y-1">
            <Link href={`${explain}#why`} className={linkCls}>{bi("See how each input moved the score", "اعرف كيف حرّك كل مُدخل الدرجة")} <ArrowRight className="size-3.5 rtl:-scale-x-100" aria-hidden /></Link>
            <Link href={`${explain}#change`} className={linkCls}>{bi("Why did the rank change?", "لماذا تغيّر المركز؟")} <ArrowRight className="size-3.5 rtl:-scale-x-100" aria-hidden /></Link>
            <Link href={ranking} className={linkCls}>{bi("All 15 companies that day", "الشركات الـ15 كلها في ذلك اليوم")} <ArrowRight className="size-3.5 rtl:-scale-x-100" aria-hidden /></Link>
          </span>
        }>
        {row ? (
          <>
            <div className="mb-4 flex flex-wrap items-center gap-2">
              <RiskLightTag light={row.light} />
              <span className="text-dense text-text-2">{bi(`${row.rank} of 15`, `${row.rank} من 15`)} · <span className="font-medium text-foreground">{reasonIn(row.reason, currentLocale())}</span></span>
            </div>
            <ul className="grid gap-3 main-sm:grid-cols-2">
              {notes.map((n) => (
                <li key={n.group} className="rounded-md border border-border/70 p-3">
                  <div className="text-caption font-medium text-muted-foreground">{(currentLocale() === "ar" ? GROUP_AR[n.group] : undefined) ?? ex?.groups.find((g) => g.id === n.group)?.label ?? n.group}</div>
                  <div className="mt-0.5 text-dense font-medium text-foreground">{reasonIn(n.headline, currentLocale())}</div>
                  <div className="mt-1 text-caption text-text-2">{evidenceIn(n.evidence, currentLocale())}</div>
                </li>
              ))}
            </ul>
          </>
        ) : (
          <p className="text-dense text-text-2">{bi(`Model ${m.letter} has no prediction for ${c.ticker} on ${session(ctx.date)}. Choose another prediction date above.`, `لا يوجد توقع للنموذج ${m.letter} لشركة ${c.ticker} يوم ${session(ctx.date)}. اختر تاريخ توقع آخر في الأعلى.`)}</p>
        )}
      </Panel>
    </div>
  );
}

function NewsTab({ d }: { d: PocCompanyDetail }) {
  const { news, company: c } = d;
  const totals = news.months.reduce((a, m) => ({ positive: a.positive + m.positive, neutral: a.neutral + m.neutral, negative: a.negative + m.negative }), { positive: 0, neutral: 0, negative: 0 });
  return (
    <div className="grid gap-6">
      <div className="grid grid-cols-1 gap-4 main-sm:grid-cols-3">
        {(["positive", "neutral", "negative"] as const).map((k) => (
          <div key={k} className="flex items-center justify-between rounded-lg border border-border bg-surface-1 p-3.5">
            <ToneTag tone={k} />
            <span className="text-dense text-text-2"><span className="num text-[17px] font-semibold text-foreground">{int(totals[k])}</span> {bi("articles", "مقالة")}{news.articles ? <span className="text-muted-foreground"> · {pct(totals[k] / news.articles, 0)}</span> : null}</span>
          </div>
        ))}
      </div>

      <ChartPanel id="tone-months" title={bi("News tone by month", "نبرة الأخبار حسب الشهر")} description={bi("Articles about the company each month, split by the tone the AI read in them.", "المقالات عن الشركة في كل شهر، مقسّمة حسب النبرة التي قرأها الذكاء الاصطناعي فيها.")}
        provenance={REAL}
        table={<DataTable caption={bi("Articles per month by tone", "المقالات في كل شهر حسب النبرة")} head={bi(["Month", "Positive", "Neutral", "Negative"], ["الشهر", "إيجابية", "محايدة", "سلبية"])}
          rows={news.months.map((m) => [month(`${m.month}-01`), int(m.positive), int(m.neutral), int(m.negative)])} />}
        footnote={bi("A month without articles is empty, not neutral.", "الشهر الذي بلا مقالات فارغ، وليس محايدًا.")}>
        <ToneMonthsChart months={news.months} />
      </ChartPanel>

      <Panel id="headlines" title={bi("Latest articles", "أحدث المقالات")} description={bi(`The ${news.latest.length} most recent of ${int(news.articles)}. Headline and link only; the full text stays with the publisher.`, `أحدث ${news.latest.length} من ${int(news.articles)}. العنوان والرابط فقط؛ والنص الكامل يبقى لدى الناشر.`)}
        footnote={
          <span className="flex flex-wrap gap-x-5 gap-y-1">
            <Link href={`/news?company=${c.ticker}`} className={linkCls}>{bi(`Search all of ${c.ticker}'s articles`, `ابحث في كل مقالات ${c.ticker}`)} <ArrowRight className="size-3.5 rtl:-scale-x-100" aria-hidden /></Link>
            <Link href={`/news-analysis/${c.ticker}`} className={linkCls}>{bi("Full news profile", "ملف الأخبار الكامل")} <ArrowRight className="size-3.5 rtl:-scale-x-100" aria-hidden /></Link>
          </span>
        }>
        <Headlines items={news.latest} />
      </Panel>
    </div>
  );
}

function Headlines({ items }: { items: PocCompanyDetail["news"]["latest"] }) {
  if (items.length === 0) return <p className="text-dense text-muted-foreground">{bi("No articles about this company in the study year.", "لا مقالات عن هذه الشركة في سنة الدراسة.")}</p>;
  return (
    <ul className="divide-y divide-border/60">
      {items.map((a) => (
        <li key={a.id} className="flex flex-wrap items-center gap-x-3 gap-y-1 py-2.5 first:pt-0 last:pb-0">
          <ToneTag tone={a.tone} />
          <span className="num text-caption whitespace-nowrap text-muted-foreground">{date(a.date)} · {sourceIn(a.source, currentLocale())}</span>
          <ArabicSource />
          <a href={a.url} target="_blank" rel="noopener noreferrer" dir="rtl" lang="ar" className="ar group ms-auto flex min-w-0 max-w-full flex-1 basis-[280px] items-center justify-end gap-1.5 text-right text-dense text-text-2 hover:text-link rtl:justify-start">
            <span className="truncate group-hover:underline" title={a.title}>{a.title}</span>
            <ExternalLink className="size-3.5 shrink-0" aria-hidden />
            <span className="sr-only">{bi("(opens the publisher’s site)", "(يفتح موقع الناشر)")}</span>
          </a>
        </li>
      ))}
    </ul>
  );
}
