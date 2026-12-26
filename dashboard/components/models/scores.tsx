import type { ComparePeriod } from "@/lib/data/schemas";
import { date, num, pct } from "@/lib/format";
import { MODELS } from "@/lib/models";
import { cn } from "@/lib/utils";

/** Plain-language verdict for one period, from the 95% interval of the daily score difference. */
export function verdict(p: ComparePeriod): { text: string; better: "price" | "sentiment" | null } {
  if (p.high < 0) return { text: "The price model ranked better", better: "price" };
  if (p.low > 0) return { text: "The price + sentiment model ranked better", better: "sentiment" };
  return { text: "No clear difference", better: null };
}

export function CompareScores({ periods }: { periods: ComparePeriod[] }) {
  return (
    <div className="grid gap-4 md:grid-cols-2">
      {periods.map((p) => {
        const v = verdict(p);
        return (
          <div key={p.key} className="grid gap-3 rounded-lg border border-border p-4">
            <div>
              <h3 className="text-dense font-semibold text-foreground">{p.label}</h3>
              <p className="text-caption text-muted-foreground">{date(p.first)} to {date(p.last)} · {p.dates} days</p>
            </div>
            <p className="text-[15px] font-semibold text-foreground">{v.text}</p>
            <dl className="grid grid-cols-2 gap-2">
              {(["price", "sentiment"] as const).map((k) => (
                <div key={k} className={cn("rounded-md px-3 py-2", v.better === k ? "bg-surface-2 ring-1 ring-[var(--series-news)]" : "bg-surface-2")}>
                  <dt className="text-caption text-muted-foreground">{MODELS[k].label}</dt>
                  <dd className="num text-[18px] font-semibold text-foreground">{num(k === "price" ? p.priceScore : p.newsScore, 2)}</dd>
                </div>
              ))}
            </dl>
            <DayBar better={p.daysBetter} same={p.daysSame} worse={p.daysWorse} />
          </div>
        );
      })}
    </div>
  );
}

function DayBar({ better, same, worse }: { better: number; same: number; worse: number }) {
  const parts = [
    { key: "better", label: "sentiment model better", value: better, color: "var(--series-news)" },
    { key: "same", label: "same", value: same, color: "var(--surface-3)" },
    { key: "worse", label: "sentiment model worse", value: worse, color: "var(--series-bench)" },
  ];
  return (
    <div className="grid gap-1.5">
      <div className="flex h-2.5 gap-0.5 overflow-hidden rounded-full" role="img" aria-label={parts.map((x) => `${pct(x.value, 0)} of days ${x.label}`).join(", ")}>
        {parts.map((x) => x.value > 0 && <div key={x.key} style={{ width: `${x.value * 100}%`, background: x.color }} />)}
      </div>
      <p className="flex flex-wrap gap-x-3 text-caption text-muted-foreground">
        {parts.map((x) => (
          <span key={x.key} className="inline-flex items-center gap-1">
            <span aria-hidden className="inline-block size-2 rounded-[2px]" style={{ background: x.color }} />
            {pct(x.value, 0)} of days {x.label}
          </span>
        ))}
      </p>
    </div>
  );
}
