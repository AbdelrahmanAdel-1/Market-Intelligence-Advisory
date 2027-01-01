"use client";

import { useTransition } from "react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { Loader2, Ruler } from "lucide-react";
import { Select, SelectContent, SelectGroup, SelectItem, SelectLabel, SelectSeparator, SelectTrigger, SelectValue } from "@/components/ui/select";
import { DEFAULT_METRIC, METRIC_GROUPS, METRIC_ORDER, METRICS, type MetricId } from "@/lib/metrics";
import { cn } from "@/lib/utils";
import { useTranslations } from "next-intl";

/**
 * Chooses the ranking metric for the whole page. The choice lives in the URL (?metric=…), so the
 * server renders every panel with it, a view can be shared, and the sidebar carries it along.
 * The chosen metric is explained in one line under the control; each option explains itself too.
 */
export function MetricSelect({ value, className }: { value: MetricId; className?: string }) {
  const router = useRouter();
  const pathname = usePathname();
  const params = useSearchParams();
  const [pending, start] = useTransition();
  const m = METRICS[value];
  const tr = useTranslations();

  const choose = (next: string) => {
    const q = new URLSearchParams(params?.toString());
    if (next === DEFAULT_METRIC) q.delete("metric");
    else q.set("metric", METRICS[next as MetricId].param);
    const qs = q.toString();
    start(() => router.push(qs ? `${pathname}?${qs}` : pathname, { scroll: false }));
  };

  return (
    <div className={cn("grid gap-1.5", className)}>
      <div className="flex flex-wrap items-center gap-2">
        <span id="metric-label" className="inline-flex items-center gap-1.5 text-dense font-medium text-foreground">
          <Ruler className="size-4 text-muted-foreground" aria-hidden />
          {tr("metric.measuredBy")}
        </span>
        <Select value={value} onValueChange={choose}>
          <SelectTrigger aria-labelledby="metric-label" aria-describedby="metric-line" className="h-9 min-w-[15rem] bg-surface-1 text-dense">
            <SelectValue>
              <span className="font-medium text-foreground">{m.name}</span>
              <span className="text-muted-foreground">{m.label}</span>
            </SelectValue>
          </SelectTrigger>
          <SelectContent position="popper" align="start" className="w-[min(26rem,calc(100vw-2rem))]">
            {METRIC_GROUPS.map((g, i) => (
              <SelectGroup key={g.id}>
                {i > 0 && <SelectSeparator />}
                <SelectLabel>{g.label}</SelectLabel>
                {METRIC_ORDER.filter((id) => METRICS[id].group === g.id).map((id) => (
                  <SelectItem key={id} value={id} className="items-start py-1.5">
                    <span className="grid gap-0.5 text-start">
                      <span className="flex items-baseline gap-2">
                        <span className="font-medium">{METRICS[id].name}</span>
                        <span className="text-caption text-muted-foreground">{METRICS[id].label}{id === DEFAULT_METRIC ? tr("metric.default") : ""}</span>
                      </span>
                      <span className="text-caption leading-snug whitespace-normal text-muted-foreground">{METRICS[id].line}</span>
                    </span>
                  </SelectItem>
                ))}
              </SelectGroup>
            ))}
          </SelectContent>
        </Select>
        {pending && <Loader2 className="size-4 text-muted-foreground motion-safe:animate-spin" aria-label={tr("replay.updating")} />}
      </div>
      <p id="metric-line" className="max-w-3xl text-caption text-muted-foreground" aria-live="polite">
        <span className="font-medium text-text-2">{m.label}:</span> {m.line} <span className="text-subtle">{m.business}</span>
      </p>
    </div>
  );
}
