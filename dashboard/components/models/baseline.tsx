import { More } from "@/components/news-analysis/ux";
import type { Baseline } from "@/lib/data/schemas";
import { date, int, num } from "@/lib/format";
import { fmtMetric, METRICS, metricUnit, type MetricId } from "@/lib/metrics";
import { bi } from "@/lib/bi";
import { MODELS, PERIOD_LABEL, unseenNote } from "@/lib/models";

/** The rule is fixed (the API states it in English); the Arabic says the same. */
const RULE_AR = "رتّب الشركات الـ15 حسب تذبذبها الفعلي في آخر 20 يوم تداول: الانحراف المعياري لآخر 20 عائدًا يوميًا حتى يوم التوقع ضمنًا، وهو المقياس نفسه الذي يُتوقّع.";
const METHOD_AR: Record<string, string> = {
  "10-day blocks": "كتل من 10 أيام",
  "20-day blocks (main)": "كتل من 20 يومًا (الرئيسية)",
  "30-day blocks": "كتل من 30 يومًا",
  "20-day blocks, no wrap-around": "كتل من 20 يومًا، دون التفاف",
};
const periodName = (key: string, label: string) => (key in PERIOD_LABEL ? PERIOD_LABEL[key as keyof typeof PERIOD_LABEL] : label);
/** "analysis_vs_price" -> "Price + news events vs Price"; "price_vs_baseline" -> price model vs the simple rule. */
function comparisonName(key: string, label: string): string {
  if (key === "price_vs_baseline") return bi(`${MODELS.price.label} vs the simple rule`, `${MODELS.price.label} مقابل القاعدة البسيطة`);
  const k = key.replace("_vs_price", "") as keyof typeof MODELS;
  return k in MODELS ? bi(`${MODELS[k].label} vs ${MODELS.price.label}`, `${MODELS[k].label} مقابل ${MODELS.price.label}`) : label;
}

type BaselineMetric = Baseline["periods"][number]["metrics"][string];

/** Price model minus baseline on one metric: who ranked better, by the 95% range. */
export function baselineVerdict(m: BaselineMetric, metric: MetricId): string {
  const lower = METRICS[metric].lowerIsBetter;
  const priceBetter = lower ? m.high < 0 : m.low > 0;
  const baselineBetter = lower ? m.low > 0 : m.high < 0;
  if (priceBetter) return bi(`Model ${MODELS.price.letter} (${MODELS.price.label.toLowerCase()}) ranked better`, `رتّب النموذج ${MODELS.price.letter} (${MODELS.price.label}) أفضل`);
  if (baselineBetter) return bi("The simple rule ranked better", "رتّبت القاعدة البسيطة أفضل");
  return bi("No clear difference", "لا فرق واضح");
}

/** Every interval of the sensitivity table, read the same way: does the 95% range exclude zero? */
function side([low, high]: [number, number]): string {
  return low > 0 ? bi("above zero", "فوق الصفر") : high < 0 ? bi("below zero", "تحت الصفر") : bi("includes zero", "يشمل الصفر");
}

/**
 * The naive baseline (rank by the last 20 sessions' volatility) against the price model, on the
 * same days and actual ranks, plus the interval sensitivity table in a collapsed section.
 */
export function BaselineSection({ baseline, metric }: { baseline: Baseline; metric: MetricId }) {
  const info = METRICS[metric];
  const P = MODELS.price.label;
  const f = (v: number | null | undefined, sign = false) => `${fmtMetric(metric, v, sign)}${sign ? "" : metricUnit(metric)}`;
  const methods = baseline.methods;
  return (
    <div className="grid gap-5">
      <p className="max-w-[80ch] text-dense text-text-2">
        <span className="font-medium text-foreground">{bi("Rule, fixed before testing:", "القاعدة، وقد حُدّدت قبل الاختبار:")}</span>{" "}
        {bi(`${baseline.rule} Highest volatility ranks first. It needs no training, so any model worth using should beat it.`, `${RULE_AR} الأعلى تذبذبًا يأتي أولًا. لا تحتاج إلى تدريب، لذا يجب أن يتفوّق عليها أي نموذج يستحق الاستخدام.`)}
      </p>

      <div className="overflow-x-auto" tabIndex={0} role="region" aria-label={bi("Price model against the simple rule", "نموذج السعر مقابل القاعدة البسيطة")}>
        <table className="w-full min-w-[640px] border-collapse text-body">
          <caption className="sr-only">{bi(`${info.name} of the simple rule and the price model, with the difference and its 95% range`, `${info.name} للقاعدة البسيطة ولنموذج السعر، مع الفرق ونطاقه المرجّح (95%)`)}</caption>
          <thead className="border-b border-border text-start text-caption text-muted-foreground">
            <tr>
              <th scope="col" className="px-3 py-2 text-start font-medium">{bi("Period", "الفترة")}</th>
              <th scope="col" className="px-3 py-2 text-end font-medium">{bi("Simple rule", "القاعدة البسيطة")}</th>
              <th scope="col" className="px-3 py-2 text-end font-medium">{P}</th>
              <th scope="col" className="px-3 py-2 text-end font-medium">{bi("Random order", "ترتيب عشوائي")}</th>
              <th scope="col" className="px-3 py-2 text-start font-medium">{bi(`${P} minus the simple rule (95% range)`, `${P} ناقص القاعدة البسيطة (النطاق المرجّح 95%)`)}</th>
            </tr>
          </thead>
          <tbody>
            {baseline.periods.map((p) => {
              const m = p.metrics[metric];
              if (!m) return null;
              return (
                <tr key={p.key} className="border-b border-border last:border-0">
                  <th scope="row" className="px-3 py-2.5 text-start font-medium text-foreground">
                    {periodName(p.key, p.label)}
                    <span className="block text-caption font-normal text-muted-foreground">
                      {bi(`${int(p.dates)} days, ${date(p.first)} to ${date(p.last)}`, `${int(p.dates)} يوم، من ${date(p.first)} إلى ${date(p.last)}`)}
                    </span>
                  </th>
                  <td className="num px-3 py-2.5 text-end">{f(m.baseline)}</td>
                  <td className="num px-3 py-2.5 text-end font-semibold text-foreground">{f(m.price)}</td>
                  <td className="num px-3 py-2.5 text-end text-muted-foreground">{f(m.random)}</td>
                  <td className="px-3 py-2.5 text-dense">
                    <span className="font-medium text-foreground">{baselineVerdict(m, metric)}</span>
                    <span className="num block text-caption text-muted-foreground">
                      {bi(`${f(m.difference, true)}, from ${f(m.low, true)} to ${f(m.high, true)}`, `${f(m.difference, true)}، من ${f(m.low, true)} إلى ${f(m.high, true)}`)}
                    </span>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <p className="text-caption text-muted-foreground">{unseenNote()}</p>

      <More label={bi("Show how the likely ranges change with the resampling settings", "اعرض كيف تتغيّر النطاقات المرجّحة مع إعدادات إعادة المعاينة")}>
        <p className="mb-3 max-w-[80ch] text-dense text-text-2">
          {bi(
            `The main method resamples blocks of ${baseline.horizonSessions} consecutive days, the length of the target, wrapping from the last day back to the first (${int(baseline.samples)} draws). The same differences with 10- and 30-day blocks, and with 20-day blocks that never wrap around, are shown here. Every result is listed; none was picked. Top-3 ranking score (NDCG@3), the measure fixed in advance, to three decimals so that a range ending just below zero reads as such.`,
            `الطريقة الرئيسية تعيد معاينة كتل من ${baseline.horizonSessions} يومًا متتاليًا، وهو طول الفترة المتوقَّعة، مع الالتفاف من اليوم الأخير إلى الأول (${int(baseline.samples)} سحبة). وتُعرض هنا الفروق نفسها بكتل من 10 و30 يومًا، وبكتل من 20 يومًا دون التفاف. كل النتائج مذكورة، ولم يُنتقَ أي منها. المقياس هو دقة ترتيب أول 3 (NDCG@3)، المحدّد مسبقًا، بثلاث خانات عشرية حتى يظهر النطاق الذي ينتهي تحت الصفر بقليل كما هو.`,
          )}
        </p>
        <div className="overflow-x-auto" tabIndex={0} role="region" aria-label={bi("Likely ranges under each resampling setting", "النطاقات المرجّحة مع كل إعداد لإعادة المعاينة")}>
          <table className="w-full min-w-[880px] border-collapse text-dense">
            <caption className="sr-only">{bi("95% ranges of each NDCG@3 difference under four resampling settings", "النطاقات المرجّحة (95%) لكل فرق في NDCG@3 مع أربعة إعدادات لإعادة المعاينة")}</caption>
            <thead className="border-b border-border text-start text-caption text-muted-foreground">
              <tr>
                <th scope="col" className="px-3 py-2 text-start font-medium">{bi("Comparison", "المقارنة")}</th>
                <th scope="col" className="px-3 py-2 text-start font-medium">{bi("Period", "الفترة")}</th>
                <th scope="col" className="px-3 py-2 text-end font-medium">{bi("Difference", "الفرق")}</th>
                {methods.map((m) => (
                  <th key={m.key} scope="col" className="px-3 py-2 text-start font-medium">
                    {bi(m.label, METHOD_AR[m.label] ?? m.label)}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {baseline.sensitivity.map((r) => (
                <tr key={`${r.comparison}-${r.period}`} className="border-b border-border last:border-0">
                  <th scope="row" className="px-3 py-2 text-start font-medium text-foreground">{comparisonName(r.comparison, r.label)}</th>
                  <td className="px-3 py-2 text-muted-foreground">
                    {bi(`${periodName(r.period, r.periodLabel)}, ${int(r.days)} days`, `${periodName(r.period, r.periodLabel)}، ${int(r.days)} يوم`)}
                  </td>
                  <td className="num px-3 py-2 text-end font-semibold text-foreground">{num(r.mean, 3, true)}</td>
                  {methods.map((m) => {
                    const ci = r.intervals[m.key];
                    return (
                      <td key={m.key} className="num px-3 py-2">
                        {ci ? (
                          <>
                            {bi(`${num(ci[0], 3, true)} to ${num(ci[1], 3, true)}`, `${num(ci[0], 3, true)} إلى ${num(ci[1], 3, true)}`)}
                            <span className="block text-caption text-muted-foreground">{side(ci)}</span>
                          </>
                        ) : (
                          "—"
                        )}
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="mt-3 text-caption text-muted-foreground">
          {bi(`Differences are the first model minus the second, per day, then averaged. ${unseenNote()}`, `الفروق هي النموذج الأول ناقص الثاني، لكل يوم، ثم يؤخذ متوسطها. ${unseenNote()}`)}
        </p>
      </More>
    </div>
  );
}

/** The news models whose NDCG@3 difference against the price model is below zero on the unseen days under every bootstrap setting. */
export function lowerUnderEveryMethod(baseline: Baseline | null): string[] {
  if (!baseline) return [];
  return baseline.sensitivity
    .filter((r) => r.period === "final_test" && r.comparison.endsWith("_vs_price"))
    .filter((r) => baseline.methods.every((m) => (r.intervals[m.key]?.[1] ?? 0) < 0))
    .map((r) => r.comparison.replace("_vs_price", ""));
}
