import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";
import { Suspense } from "react";
import { ChartPanel, DataTable } from "@/components/charts/chart-panel";
import { PageHeader } from "@/components/data/page-header";
import { Panel } from "@/components/data/panel";
import { Segmented } from "@/components/data/segmented";
import { PanelSkeleton } from "@/components/data/states";
import { InputChips, ModelCard, ModelIcon } from "@/components/models/model-parts";
import { BaselineSection, baselineVerdict, lowerUnderEveryMethod } from "@/components/models/baseline";
import { AverageChart, ScoreChart } from "@/components/models/score-chart";
import { CompareScores, periodMetric, verdict, type PeriodMetric } from "@/components/models/scores";
import { MetricSelect } from "@/components/data/metric-select";
import { InShort, More } from "@/components/news-analysis/ux";
import { Limits } from "@/components/models/limits";
import { AblationRun } from "@/components/news-analysis/value";
import { RiskUnavailable } from "@/components/risk-ranking/unavailable";
import { getBaseline, getModelCompare, getNewsValue } from "@/lib/data";
import type { ModelCompare } from "@/lib/data";
import { bi, listOf } from "@/lib/bi";
import { date, int, pct } from "@/lib/format";
import { compareMetric, DEFAULT_METRIC, fmtMetric, METRICS, metricFromParam, metricParam, metricUnit, type MetricId } from "@/lib/metrics";
import { CHALLENGERS, challengerFromParam, MODEL_ORDER, MODELS, MODEL_PARAM, noEvidence, PERIOD_LABEL, unseenNote, type ChallengerKey, type ModelKey } from "@/lib/models";

export async function generateMetadata(): Promise<Metadata> {
  return { title: (await getTranslations("pages"))("comparison.title") };
}

type SearchParams = Record<string, string | string[] | undefined>;

export default async function ModelComparisonPage({ searchParams }: { searchParams: Promise<SearchParams> }) {
  const tp = await getTranslations("pages");
  return (
    <>
      <PageHeader
        title={tp("comparison.title")}
        description={tp("comparison.description")}
      />
      <Suspense fallback={<PanelSkeleton height={720} />}>
        <Comparison searchParams={searchParams} />
      </Suspense>
    </>
  );
}

/** Each tested model's scores against the price model on one period and metric. */
function scoresOf(c: ModelCompare | null, key: "final_test" | "development", metric: MetricId): PeriodMetric | null {
  const p = c?.periods.find((x) => x.key === key);
  return p ? periodMetric(p, metric) : null;
}

async function Comparison({ searchParams }: { searchParams: Promise<SearchParams> }) {
  const params = await searchParams;
  const [results, value, baselineResult] = await Promise.all([Promise.all(CHALLENGERS.map((k) => getModelCompare(k))), getNewsValue(), getBaseline()]);
  const baseline = baselineResult.ok ? baselineResult.data : null;
  const all = Object.fromEntries(CHALLENGERS.map((k, i) => [k, results[i].ok ? results[i].data : null])) as Record<ChallengerKey, ModelCompare | null>;
  const vs = challengerFromParam(params.vs);
  const chosen = results[CHALLENGERS.indexOf(vs)];
  if (!chosen.ok) return <RiskUnavailable problem={chosen.problem} />;

  const metric = metricFromParam(params.metric);
  const info = METRICS[metric];
  const { periods, daily, features, dates } = chosen.data;
  const unseenPeriod = periods.find((p) => p.key === "final_test");
  const devPeriod = periods.find((p) => p.key === "development");
  const unseen = scoresOf(chosen.data, "final_test", metric);
  const dev = scoresOf(chosen.data, "development", metric);

  // The line-up: every model's unseen score. The price model's comes with any comparison (same rows).
  const unseenOf = Object.fromEntries(CHALLENGERS.map((k) => [k, scoresOf(all[k], "final_test", metric)])) as Record<ChallengerKey, PeriodMetric | null>;
  const priceUnseen = unseen?.price ?? null;
  const scores: Record<ModelKey, number | null> = { price: priceUnseen, sentiment: unseenOf.sentiment?.news ?? null, analysis: unseenOf.analysis?.news ?? null, newsOnly: unseenOf.newsOnly?.news ?? null };
  const known = MODEL_ORDER.filter((k) => scores[k] != null);
  const best = known.length ? known.reduce((a, b) => (compareMetric(metric, scores[a]!, scores[b]!) >= 0 ? a : b)) : null;
  const beatPrice = CHALLENGERS.filter((k) => unseenOf[k] && verdict(unseenOf[k]!, metric, k).better === "challenger");
  // Stated as lower only when every bootstrap setting agrees (NDCG@3, the measure fixed in advance).
  const lowerEverywhere = lowerUnderEveryMethod(baseline).filter((k): k is ChallengerKey => (CHALLENGERS as readonly string[]).includes(k));
  const baselineOf = (key: "development" | "final_test") => baseline?.periods.find((p) => p.key === key)?.metrics[metric] ?? null;

  const ranker = value.ok ? value.data.ablation.runs.find((r) => r.key === "ridge20") : undefined;
  // The chosen metric, day by day, in the shape the charts take; older runs only have NDCG@3.
  const series = daily.flatMap((d) => {
    const v = d.scores[metric] ?? (metric === "ndcg_3" ? ([d.price, d.news] as const) : null);
    return v ? [{ date: d.date, period: d.period, price: v[0], news: v[1] }] : [];
  });
  // Full names ("model A (price)") in sentences; `cap` for a sentence start.
  const P = MODELS.price.name, S = MODELS[vs].name;
  const cap = (x: string) => x.charAt(0).toUpperCase() + x.slice(1);
  const lower = (x: string) => bi(x.charAt(0).toLowerCase() + x.slice(1), x);
  const range = (d: number, lo: number, hi: number) => bi(
    `Difference ${fmtMetric(metric, d, true)}, 95% range ${fmtMetric(metric, lo, true)} to ${fmtMetric(metric, hi, true)}`,
    `الفرق ${fmtMetric(metric, d, true)}، والنطاق المرجّح (95%) من ${fmtMetric(metric, lo, true)} إلى ${fmtMetric(metric, hi, true)}`,
  );
  const oneSide = bi("A difference counts only when its 95% range stays on one side of zero.", "لا يُحتسب الفرق إلا إذا بقي نطاقه المرجّح (95%) في جهة واحدة من الصفر.");
  const f = (v: number | null | undefined) => `${fmtMetric(metric, v)}${metricUnit(metric)}`;
  const keep = metricParam(metric);
  const rankingHref = (k: ModelKey) => {
    const q = new URLSearchParams({ ...(MODEL_PARAM[k] ? { model: MODEL_PARAM[k]! } : {}), ...keep }).toString();
    return q ? `/risk-ranking?${q}` : "/risk-ranking";
  };
  const vsHref = (k: ChallengerKey) => {
    const q = new URLSearchParams({ ...(k === "sentiment" ? {} : { vs: MODEL_PARAM[k]! }), ...keep }).toString();
    return q ? `/model-comparison?${q}#compare` : "/model-comparison#compare";
  };
  const tableRows = series.map((d) => {
    const c = compareMetric(metric, d.price, d.news);
    return [date(d.date), d.period === "final_test" ? PERIOD_LABEL.final_test : PERIOD_LABEL.development, fmtMetric(metric, d.price), fmtMetric(metric, d.news), c > 0 ? cap(P) : c < 0 ? cap(S) : bi("Same", "متساويان")];
  });
  const names = (ks: ChallengerKey[]) => listOf(ks.map((k) => MODELS[k].name));
  const dailyCaption = bi(`Daily ${info.name} of both models`, `${info.name} اليومي للنموذجين`);
  const head = [bi("Day", "اليوم"), bi("Period", "الفترة"), cap(P), cap(S)];

  return (
    <div className="grid gap-6">
      <MetricSelect value={metric} />

      <section aria-labelledby="lineup" className="grid gap-3">
        <h2 id="lineup" className="text-[15px] leading-6 font-semibold text-foreground">{bi("The models", "النماذج")}</h2>
        <div className="grid gap-4 main-sm:grid-cols-2 main-xl:grid-cols-4">
          {MODEL_ORDER.map((k) => (
            <ModelCard key={k} model={k} metric={metric} score={scores[k]} best={best === k} href={rankingHref(k)} />
          ))}
        </div>
        <p className="text-caption text-muted-foreground">
          {bi(
            `${info.name} on the ${unseenPeriod?.dates ?? ""} unseen days${unseen ? `; a random order scores ${f(unseen.random)}` : ""}${info.lowerIsBetter ? ", and lower is better" : ""}. Click a model to see its ranking.`,
            `${info.name} في أيام الاختبار النهائي الـ${unseenPeriod?.dates ?? ""}${unseen ? `؛ الترتيب العشوائي يحصل على ${f(unseen.random)}` : ""}${info.lowerIsBetter ? "، والأقل أفضل" : ""}. اضغط على نموذج لترى ترتيبه.`,
          )}
        </p>
      </section>

      {unseen && unseenPeriod && (
        <InShort
          items={[
            <>
              {bi(
                `${best === "price" ? "Prices alone rank best" : `${cap(MODELS[best ?? "price"].name)} ranks best`} on ${info.name.toLowerCase()}: ${P} scores ${f(priceUnseen)} on ${unseenPeriod.dates} unseen days.`,
                `${best === "price" ? "الأسعار وحدها تعطي أفضل ترتيب" : `${MODELS[best ?? "price"].name} يعطي أفضل ترتيب`} في ${info.name}: ${P} يحصل على ${f(priceUnseen)} في أيام الاختبار النهائي الـ${unseenPeriod.dates}.`,
              )}
            </>,
            beatPrice.length ? (
              <>{bi(
                `${names(beatPrice)} beat${beatPrice.length === 1 ? "s" : ""} ${P} by more than chance on these days.`,
                `${names(beatPrice)} ${beatPrice.length === 1 ? "تفوّق" : "تفوّقت"} على ${P} بأكثر مما تفسّره الصدفة في هذه الأيام.`,
              )}</>
            ) : (
              <>
                {bi(
                  `Adding news: ${noEvidence()}. No news model scores above ${P} on the unseen days${metric === DEFAULT_METRIC && lowerEverywhere.length ? `; ${names(lowerEverywhere)} ${lowerEverywhere.length === 1 ? "scores" : "score"} lower under every bootstrap setting in the interval check below` : ""}.`,
                  `إضافة الأخبار: ${noEvidence()}. لا يحصل أي نموذج أخبار على أكثر من ${P} في أيام الاختبار النهائي${metric === DEFAULT_METRIC && lowerEverywhere.length ? `؛ ويحصل ${names(lowerEverywhere)} على درجة أقل في كل إعدادات إعادة المعاينة المتكررة في فحص النطاق أدناه` : ""}.`,
                )}
              </>
            ),
            metric === DEFAULT_METRIC ? (
              <>{bi(
                `${METRICS[DEFAULT_METRIC].label} is the measure fixed in advance to decide between the models. A news model is adopted only if its 95% range of the daily gain stays above zero.`,
                `${METRICS[DEFAULT_METRIC].label} هو المقياس الذي حُدّد مسبقًا للحكم بين النماذج. لا يُعتمد نموذج أخبار إلا إذا بقي النطاق المرجّح (95%) لمكسبه اليومي فوق الصفر.`,
              )}</>
            ) : (
              <>{bi(
                `The decision rule was fixed in advance on ${METRICS[DEFAULT_METRIC].label}; ${info.label} is shown to check that the answer holds on another measure.`,
                `حُدّدت قاعدة القرار مسبقًا على ${METRICS[DEFAULT_METRIC].label}؛ ويُعرض ${info.label} للتحقق من أن الجواب يصمد على مقياس آخر.`,
              )}</>
            ),
            ...(baselineOf("final_test")
              ? [<>{bi(
                  `${cap(P)} scores ${f(baselineOf("final_test")!.price)} against ${f(baselineOf("final_test")!.baseline)} for a naive rule that ranks by the last 20 sessions' volatility: ${lower(baselineVerdict(baselineOf("final_test")!, metric))}.`,
                  `${P} يحصل على ${f(baselineOf("final_test")!.price)} مقابل ${f(baselineOf("final_test")!.baseline)} للقاعدة البسيطة التي ترتّب حسب تذبذب آخر 20 يوم تداول: ${baselineVerdict(baselineOf("final_test")!, metric)}.`,
                )}</>]
              : []),
          ]}
          note={unseenNote()}
        />
      )}

      <Panel
        id="all-models"
        title={bi("All four models at a glance", "النماذج الأربعة في لمحة")}
        description={bi(`Each news model against ${P}, on the same days and the same ${info.name}. ${oneSide}`, `كل نموذج أخبار مقابل ${P}، في الأيام نفسها وبمقياس ${info.name} نفسه. ${oneSide}`)}
        provenance={{ kind: "real", note: bi("Real results for all four models, each trained only on the past and scored the same way on the same days.", "نتائج حقيقية للنماذج الأربعة، كل منها يتدرّب على الماضي فقط ومقيّم بالطريقة نفسها في الأيام نفسها."), sources: ["PostgreSQL: model_runs, predictions"] }}
        footnote={bi(`The simple rule ranks companies by how much they moved recently; it is a reference, not a model. ${unseenNote()}`, `القاعدة البسيطة ترتّب الشركات حسب مقدار تحركها مؤخرًا؛ وهي مرجع وليست نموذجًا. ${unseenNote()}`)}
      >
        <div className="overflow-x-auto" tabIndex={0} role="region" aria-label={bi("All four models at a glance", "النماذج الأربعة في لمحة")}>
          <table className="w-full min-w-[760px] border-collapse text-body">
            <caption className="sr-only">{bi(`${info.name} of every model on the development and unseen days, with the verdict against the price model`, `${info.name} لكل نموذج في فترة التطوير وأيام الاختبار النهائي، مع الحكم مقابل نموذج السعر`)}</caption>
            <thead className="border-b border-border text-start text-caption text-muted-foreground">
              <tr>
                <th scope="col" className="px-3 py-2 text-start font-medium">{bi("Model", "النموذج")}</th>
                <th scope="col" className="px-3 py-2 text-start font-medium">{bi("Learns from", "يتعلّم من")}</th>
                <th scope="col" className="px-3 py-2 text-end font-medium">{PERIOD_LABEL.development}</th>
                <th scope="col" className="px-3 py-2 text-end font-medium">{PERIOD_LABEL.final_test}</th>
                <th scope="col" className="px-3 py-2 text-start font-medium">{bi(`Against model ${MODELS.price.letter} (unseen)`, `مقابل النموذج ${MODELS.price.letter} (الاختبار النهائي)`)}</th>
              </tr>
            </thead>
            <tbody>
              {MODEL_ORDER.map((k) => {
                const c = k === "price" ? null : all[k];
                const d = k === "price" ? dev?.price : scoresOf(c, "development", metric)?.news;
                const u = k === "price" ? priceUnseen : unseenOf[k]?.news;
                const v = k === "price" ? null : unseenOf[k];
                return (
                  <tr key={k} className="border-b border-border last:border-0">
                    <th scope="row" className="px-3 py-2.5 text-start font-medium text-foreground">
                      <span className="inline-flex items-center gap-2"><ModelIcon model={k} />{MODELS[k].label}</span>
                      <span className="block text-caption font-normal text-muted-foreground">{MODELS[k].question}</span>
                    </th>
                    <td className="px-3 py-2.5"><InputChips inputs={MODELS[k].inputs} /></td>
                    <td className="num px-3 py-2.5 text-end">{f(d)}</td>
                    <td className="num px-3 py-2.5 text-end font-semibold text-foreground">{f(u)}</td>
                    <td className="px-3 py-2.5 text-dense">
                      {k === "price" ? <span className="text-muted-foreground">{bi("The reference, in use", "المرجع، وهو المستخدم")}</span> : v ? (
                        <>
                          <span className="font-medium text-foreground">{verdict(v, metric, k).text}</span>
                          <span className="block text-caption text-muted-foreground">{range(v.difference, v.low, v.high)}</span>
                        </>
                      ) : <span className="text-muted-foreground">{bi("Not loaded", "غير محمّل")}</span>}
                    </td>
                  </tr>
                );
              })}
              {baseline && (
                <tr className="border-t-2 border-border">
                  <th scope="row" className="px-3 py-2.5 text-start font-medium text-foreground">
                    {bi("Simple rule", "القاعدة البسيطة")}
                    <span className="block text-caption font-normal text-muted-foreground">{bi("A reference rule, not a model: recent volatility persists", "قاعدة مرجعية وليست نموذجًا: التذبذب الأخير يستمر")}</span>
                  </th>
                  <td className="px-3 py-2.5 text-dense text-muted-foreground">{bi("Last 20 sessions' volatility only", "تذبذب آخر 20 يوم تداول فقط")}</td>
                  <td className="num px-3 py-2.5 text-end">{f(baselineOf("development")?.baseline)}</td>
                  <td className="num px-3 py-2.5 text-end font-semibold text-foreground">{f(baselineOf("final_test")?.baseline)}</td>
                  <td className="px-3 py-2.5 text-dense">
                    {baselineOf("final_test") ? (
                      <>
                        <span className="font-medium text-foreground">{baselineVerdict(baselineOf("final_test")!, metric)}</span>
                        <span className="block text-caption text-muted-foreground">{bi(
                          `${cap(P)} minus baseline ${fmtMetric(metric, baselineOf("final_test")!.difference, true)}, 95% range ${fmtMetric(metric, baselineOf("final_test")!.low, true)} to ${fmtMetric(metric, baselineOf("final_test")!.high, true)}`,
                          `${P} ناقص القاعدة البسيطة ${fmtMetric(metric, baselineOf("final_test")!.difference, true)}، والنطاق المرجّح (95%) من ${fmtMetric(metric, baselineOf("final_test")!.low, true)} إلى ${fmtMetric(metric, baselineOf("final_test")!.high, true)}`,
                        )}</span>
                      </>
                    ) : <span className="text-muted-foreground">{bi("Not loaded", "غير محمّل")}</span>}
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </Panel>

      {baseline ? (
        <Panel
          id="baseline"
          title={bi("Against a simple rule", "مقابل القاعدة البسيطة")}
          description={bi(`Does ${P} beat simply assuming that recent volatility persists? Same 15 companies, same days, same actual ranks.`, `هل يتفوّق ${P} على مجرد افتراض أن التذبذب الأخير سيستمر؟ الشركات الـ15 نفسها، والأيام نفسها، والمراتب الفعلية نفسها.`)}
          provenance={baselineResult.ok ? baselineResult.provenance : undefined}
        >
          <BaselineSection baseline={baseline} metric={metric} />
        </Panel>
      ) : null}

      <section id="compare" aria-labelledby="compare-title" className="grid scroll-mt-20 gap-3">
        <h2 id="compare-title" className="text-[15px] leading-6 font-semibold text-foreground">{bi(`Compare ${P} with`, `قارن ${P} مع`)}</h2>
        <Segmented
          label={bi(`Choose the model to compare with ${P}`, `اختر النموذج الذي تقارنه مع ${P}`)}
          value={vs}
          className="grid grid-cols-1 main-sm:w-full main-sm:grid-cols-3"
          options={CHALLENGERS.map((k) => ({ value: k, label: MODELS[k].label, hint: MODELS[k].question, href: vsHref(k), icon: <ModelIcon model={k} /> }))}
        />
        {unseen && dev && (
          <p className="text-dense text-text-2">
            {bi(
              `On this measure ${S} did better on ${pct(unseen.daysBetter, 0)} of unseen days, worse on ${pct(unseen.daysWorse, 0)}, and the same on ${pct(unseen.daysSame, 0)} (development: ${pct(dev.daysBetter, 0)} better, ${pct(dev.daysWorse, 0)} worse).`,
              `على هذا المقياس كان ${S} أفضل في ${pct(unseen.daysBetter, 0)} من أيام الاختبار النهائي، وأسوأ في ${pct(unseen.daysWorse, 0)}، ومساويًا في ${pct(unseen.daysSame, 0)} (فترة التطوير: ${pct(dev.daysBetter, 0)} أفضل، ${pct(dev.daysWorse, 0)} أسوأ).`,
            )}
          </p>
        )}
      </section>

      <ChartPanel
        id="overall-score"
        title={bi(`${info.name}, day after day`, `${info.name}، يومًا بعد يوم`)}
        description={bi("Each point is the model's average over every day so far. Where each line ends is its final result for that period.", "كل نقطة هي متوسط النموذج على كل الأيام حتى ذلك اليوم. وحيث ينتهي كل خط تكون نتيجته النهائية لتلك الفترة.")}
        provenance={chosen.provenance}
        table={<DataTable caption={dailyCaption} head={head} rows={tableRows.map((r) => r.slice(0, 4))} />}
      >
        <AverageChart daily={series} metric={metric} label={cap(S)} />
      </ChartPanel>

      <ChartPanel
        id="day-by-day"
        title={bi("Day by day: which model ranked better?", "يومًا بيوم: أي نموذج رتّب أفضل؟")}
        description={bi(
          `Each day, both models ranked the same 15 companies. Here is who did better on ${info.name.toLowerCase()}.${unseen && unseen.daysSame > 0.4 ? " On many days the two orders scored the same and tied." : ""}`,
          `في كل يوم رتّب النموذجان الشركات الـ15 نفسها. هنا من كان أفضل في ${info.name}.${unseen && unseen.daysSame > 0.4 ? " في كثير من الأيام حصل الترتيبان على الدرجة نفسها وتعادلا." : ""}`,
        )}
        provenance={chosen.provenance}
        table={<DataTable caption={dailyCaption} head={[...head, bi("Better that day", "الأفضل في ذلك اليوم")]} rows={tableRows} />}
      >
        <ScoreChart daily={series} metric={metric} label={cap(S)} />
      </ChartPanel>

      <Panel
        id="head-to-head"
        title={bi("Head to head", "وجهًا لوجه")}
        description={bi(`The design was fixed on the development days; the unseen days were scored once, afterwards. ${oneSide}`, `ثُبّت التصميم على أيام التطوير، ثم قُيّمت أيام الاختبار النهائي مرة واحدة بعد ذلك. ${oneSide}`)}
        provenance={chosen.provenance}
        footnote={bi(
          `${unseenNote()} ${cap(S)} ${vs === "newsOnly" ? "learns from news only, no prices," : "learns from past prices plus"} ${features.length} news measures: ${features.join(", ").toLowerCase()}. ${int(dates.length)} days in all. No model is a trading signal.`,
          `${unseenNote()} ${S} ${vs === "newsOnly" ? "يتعلّم من الأخبار فقط، دون أسعار، عبر" : "يتعلّم من الأسعار السابقة ومعها"} ${features.length} مقاييس للأخبار (بأسمائها التقنية): ${features.join("، ").toLowerCase()}. ${int(dates.length)} يوم في المجموع. لا يوجد نموذج يمثّل إشارة تداول.`,
        )}
      >
        <CompareScores periods={periods} metric={metric} challenger={vs} />
        {devPeriod && unseenPeriod && (
          <p className="mt-3 text-caption text-muted-foreground">
            {bi(
              `Development ${date(devPeriod.first)} to ${date(devPeriod.last)}; unseen test ${date(unseenPeriod.first)} to ${date(unseenPeriod.last)}.`,
              `التطوير من ${date(devPeriod.first)} إلى ${date(devPeriod.last)}؛ والاختبار النهائي من ${date(unseenPeriod.first)} إلى ${date(unseenPeriod.last)}.`,
            )}
          </p>
        )}
      </Panel>

      {ranker && (
        <Panel
          id="versions"
          title={bi("Lighter versions we also tried", "نسخ أخف جرّبناها أيضًا")}
          description={bi(
            `Instead of all six tone measures at once, adding them one by one, scored on ${METRICS[DEFAULT_METRIC].label}. None beat ${MODELS.price.name} by the rule fixed in advance.`,
            `بدلًا من مقاييس النبرة الستة معًا، أضفناها واحدًا تلو الآخر، وقُيّمت على ${METRICS[DEFAULT_METRIC].label}. لم تتفوّق أي منها على ${MODELS.price.name} وفق القاعدة المحدّدة مسبقًا.`,
          )}
          provenance={{ kind: "real", note: bi("Real experiments, each trained only on the past, read from their saved summaries.", "تجارب حقيقية، كل منها يتدرّب على الماضي فقط، مقروءة من ملخصاتها المحفوظة."), sources: ["data/processed/ranking/*/summary.json"] }}
        >
          <More label={bi("Show the versions, steps 0 to 6", "اعرض النسخ، الخطوات 0 إلى 6")}>
            <AblationRun run={ranker} />
          </More>
        </Panel>
      )}

      <Limits />
    </div>
  );
}
