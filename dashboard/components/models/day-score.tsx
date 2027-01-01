import { CircleCheck, Clock } from "lucide-react";
import { useTranslations } from "next-intl";
import type { RiskScorecard } from "@/lib/data";
import { dayInWords, fmtMetric, METRICS, metricUnit, type MetricId } from "@/lib/metrics";

/** How right one day's ranking turned out on the chosen metric, or why it is not known yet. */
export function DayScore({ scorecard, date, metric }: { scorecard: RiskScorecard | null; date: string; metric: MetricId }) {
  const t = useTranslations("dayScore");
  if (!scorecard) return null;
  const v = scorecard.daily.find((d) => d.date === date)?.scores[metric];
  const m = METRICS[metric];
  if (v == null) {
    return (
      <p className="flex items-center gap-2 text-dense text-muted-foreground">
        <Clock className="size-4 shrink-0" aria-hidden />
        {t("notYet")}
      </p>
    );
  }
  const period = scorecard.periods.find((p) => date >= p.first && date <= p.last);
  return (
    <p className="flex flex-wrap items-center gap-x-2 gap-y-1 text-dense text-text-2">
      <CircleCheck className="size-4 shrink-0 text-muted-foreground" aria-hidden />
      <span>
        {t("howRight")}<span className="font-semibold text-foreground">{m.name} <span className="num">{fmtMetric(metric, v)}</span>{metricUnit(metric)}</span>
        {period ? t("average", { avg: fmtMetric(metric, period.scores[metric]), random: fmtMetric(metric, period.random[metric]) }) : null}.{" "}
        {dayInWords(metric, v)}.
      </span>
    </p>
  );
}
