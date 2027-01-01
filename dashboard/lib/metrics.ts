/**
 * The ranking metrics, named and explained once for the whole app. Values come from the API
 * (egx_mi.evaluation.ranking_scorecard), which scores every model the same way. The choice is kept
 * in the URL as ?metric=…, so a view can be shared and the sidebar carries it from page to page.
 */
import { currentLocale } from "@/lib/locale";
import type { MetricId } from "@/lib/data/schemas";
import { num, pct } from "@/lib/format";
import { byLocale } from "@/lib/by-locale";
import { METRICS_AR, METRIC_GROUPS_AR } from "@/i18n/data-ar";

export type { MetricId };

export type MetricInfo = {
  id: MetricId;
  /** Short technical name, as in the research. */
  label: string;
  /** Plain name, shown first. */
  name: string;
  group: "top" | "hits" | "order";
  /** The one line shown when the metric is chosen: what it measures. */
  line: string;
  /** Why someone running a desk would care. */
  business: string;
  lowerIsBetter: boolean;
  /** URL value. */
  param: string;
};

const METRICS_EN: Record<MetricId, MetricInfo> = {
  ndcg_3: {
    id: "ndcg_3", label: "NDCG@3", name: "Top-3 ranking score", group: "top", lowerIsBetter: false, param: "ndcg3",
    line: "How well the 3 companies ranked most volatile match the 3 that really moved most, in the right order. 1.00 is perfect.",
    business: "Fits a desk that acts only on the top 3 alerts each day.",
  },
  ndcg_5: {
    id: "ndcg_5", label: "NDCG@5", name: "Top-5 ranking score", group: "top", lowerIsBetter: false, param: "ndcg5",
    line: "The same check on the top 5: are the 5 companies ranked most volatile really the most volatile, in order? 1.00 is perfect.",
    business: "Fits a short watch list of 5 names.",
  },
  ndcg_10: {
    id: "ndcg_10", label: "NDCG@10", name: "Top-10 ranking score", group: "top", lowerIsBetter: false, param: "ndcg10",
    line: "The same check on the top 10 of 15, with mistakes near the top costing more than near the bottom. 1.00 is perfect.",
    business: "Fits deciding which two thirds of the companies need attention.",
  },
  ndcg_15: {
    id: "ndcg_15", label: "NDCG@15", name: "Full ranking score", group: "top", lowerIsBetter: false, param: "ndcg15",
    line: "The whole order of all 15 companies against what really happened, with the top weighted most. 1.00 is perfect.",
    business: "Fits sizing every position by its expected volatility, not only the top names.",
  },
  hits_3: {
    id: "hits_3", label: "Hit rate @3", name: "Top-3 hit rate", group: "hits", lowerIsBetter: false, param: "hits3",
    line: "Of the 3 companies flagged most volatile, the share that really were among the 3 most volatile. Picking at random gets 20%.",
    business: "The plainest test of an alert list: how many alerts were right.",
  },
  hits_5: {
    id: "hits_5", label: "Hit rate @5", name: "Top-5 hit rate", group: "hits", lowerIsBetter: false, param: "hits5",
    line: "Of the 5 companies flagged most volatile, the share that really were among the 5 most volatile. Picking at random gets 33%.",
    business: "How many names on a 5-name watch list deserved to be there.",
  },
  rank_ic: {
    id: "rank_ic", label: "Rank IC", name: "Rank correlation", group: "order", lowerIsBetter: false, param: "ic",
    line: "How closely the whole order follows the real order, from −1 (reversed) to +1 (identical). A random order scores 0.",
    business: "The standard quant measure of a ranking signal; above 0.1 is usually seen as useful.",
  },
  rank_error: {
    id: "rank_error", label: "Rank error", name: "Average rank error", group: "order", lowerIsBetter: true, param: "error",
    line: "How many places, on average, a company's predicted rank was from its real rank. Lower is better; random is about 5.",
    business: "How far off a single company's volatility rank can be expected to be.",
  },
};

/** Each metric in the app language: the technical label stays, the plain name and explanations are Arabic in Arabic mode. */
export const METRICS: Record<MetricId, MetricInfo> = byLocale(METRICS_EN, () => Object.fromEntries(Object.entries(METRICS_EN).map(([k, v]) => [k, { ...v, ...METRICS_AR[k as MetricId] }])) as Record<MetricId, MetricInfo>);

export const METRIC_ORDER: MetricId[] = ["ndcg_3", "ndcg_5", "ndcg_10", "ndcg_15", "hits_3", "hits_5", "rank_ic", "rank_error"];
export const METRIC_GROUPS: { id: MetricInfo["group"]; label: string }[] = byLocale([
  { id: "top", label: "Ranking score (NDCG)" },
  { id: "hits", label: "Hit rate" },
  { id: "order", label: "Whole order" },
] as { id: MetricInfo["group"]; label: string }[], () => METRIC_GROUPS_AR);
/** The metric the experiments' decision rule was fixed on, in advance. */
export const DEFAULT_METRIC: MetricId = "ndcg_3";

export function metricFromParam(v: string | string[] | undefined): MetricId {
  const s = Array.isArray(v) ? v[0] : v;
  return METRIC_ORDER.find((m) => METRICS[m].param === s) ?? DEFAULT_METRIC;
}

/** URL params for a metric: the default is left out so plain links stay plain. */
export function metricParam(m: MetricId): Record<string, string> {
  return m === DEFAULT_METRIC ? {} : { metric: METRICS[m].param };
}

/** A value in the metric's own unit. */
export function fmtMetric(m: MetricId, v: number | null | undefined, signed = false): string {
  if (v == null || !Number.isFinite(v)) return "—";
  if (METRICS[m].group === "hits") return signed ? `${v > 0 ? "+" : v < 0 ? "−" : ""}${num(Math.abs(v) * 100, 0)} pts` : pct(v, 0);
  if (m === "rank_error") return `${num(v, 2, signed)}`;
  return num(v, 2, signed);
}

/** Unit word after a value, where it helps ("places"). */
export const metricUnit = (m: MetricId) => (m === "rank_error" ? " places" : "");

/** +1 when a is better than b, −1 when worse, 0 when equal. */
export function compareMetric(m: MetricId, a: number, b: number, eps = 1e-9): -1 | 0 | 1 {
  const d = METRICS[m].lowerIsBetter ? b - a : a - b;
  return Math.abs(d) <= eps ? 0 : d > 0 ? 1 : -1;
}

/** One day's value in business words, e.g. "2 of the 3 flagged companies were really among the 3 most volatile". */
export function dayInWords(m: MetricId, v: number): string {
  if (currentLocale() === "ar") return dayInWordsAr(m, v);
  switch (m) {
    case "hits_3":
    case "hits_5": {
      const k = m === "hits_3" ? 3 : 5;
      return `${Math.round(v * k)} of the ${k} companies flagged most volatile really were among the ${k} most volatile`;
    }
    case "rank_ic":
      return v >= 0.7 ? "The order closely followed what really happened" : v >= 0.4 ? "The order broadly followed what really happened" : v >= 0.1 ? "The order only loosely followed what really happened" : "The order did not follow what really happened";
    case "rank_error":
      return `Companies sat ${num(v, 1)} places from their real rank, on average`;
    default: {
      const k = m.split("_")[1];
      return v >= 0.9 ? `The top ${k} was close to perfect` : v >= 0.7 ? `The top ${k} was mostly right` : v >= 0.5 ? `The top ${k} was partly right` : `The top ${k} was mostly wrong`;
    }
  }
}

/** dayInWords in Arabic: the same thresholds and numbers. */
function dayInWordsAr(m: MetricId, v: number): string {
  switch (m) {
    case "hits_3":
    case "hits_5": {
      const k = m === "hits_3" ? 3 : 5;
      return `${Math.round(v * k)} من الشركات الـ${k} المصنّفة الأكثر تذبذبًا كانت فعلًا بين الـ${k} الأكثر تذبذبًا`;
    }
    case "rank_ic":
      return v >= 0.7 ? "اتبع الترتيب ما حدث فعلًا عن قرب" : v >= 0.4 ? "اتبع الترتيب ما حدث فعلًا بشكل عام" : v >= 0.1 ? "اتبع الترتيب ما حدث فعلًا بشكل ضعيف" : "لم يتبع الترتيب ما حدث فعلًا";
    case "rank_error":
      return `ابتعدت الشركات في المتوسط ${num(v, 1)} مرتبة عن مرتبتها الفعلية`;
    default: {
      const k = m.split("_")[1];
      return v >= 0.9 ? `كان ترتيب أول ${k} قريبًا من المثالي` : v >= 0.7 ? `كان ترتيب أول ${k} صحيحًا في معظمه` : v >= 0.5 ? `كان ترتيب أول ${k} صحيحًا جزئيًا` : `كان ترتيب أول ${k} خاطئًا في معظمه`;
    }
  }
}
