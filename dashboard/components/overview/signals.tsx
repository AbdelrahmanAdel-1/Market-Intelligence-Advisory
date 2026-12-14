import Link from "next/link";
import { ArrowDown, ArrowUp, Minus } from "lucide-react";
import type { OverviewResult } from "@/lib/data/schemas";
import { num, session } from "@/lib/format";
import { EVENT_LABEL, SOURCE_LABEL } from "@/lib/labels";
import { cn } from "@/lib/utils";

const DIRECTION = {
  positive: { icon: ArrowUp, label: "Positive", cls: "text-pos" },
  negative: { icon: ArrowDown, label: "Negative", cls: "text-neg" },
  mixed: { icon: Minus, label: "Mixed", cls: "text-muted-foreground" },
  unclear: { icon: Minus, label: "Unclear", cls: "text-muted-foreground" },
} as const;

/** Latest high-impact PASS signals in the 20 sessions up to the as-of date. */
export function SignalList({ signals }: { signals: OverviewResult["signals"] }) {
  if (!signals.length) return <p className="text-dense text-muted-foreground">No high-impact PASS signal in the 20 sessions before this date.</p>;
  return (
    <ol className="-my-2 divide-y divide-border/60">
      {signals.map((s) => {
        const d = DIRECTION[s.direction];
        const Icon = d.icon;
        return (
          <li key={`${s.articleId}-${s.ticker}`} className="py-2.5">
            <div className="flex items-center gap-2 text-caption">
              <Link href={`/companies/${s.ticker}`} className="num rounded-sm bg-surface-2 px-1.5 py-px font-semibold text-foreground hover:text-link">
                {s.ticker}
              </Link>
              <span className="text-muted-foreground">{EVENT_LABEL[s.event]}</span>
              <span className={cn("ml-auto inline-flex items-center gap-0.5 font-medium", d.cls)} aria-label={`${d.label} direction, sentiment ${num(s.score, 2, true)}`}>
                <Icon className="size-3.5" aria-hidden />
                <span className="num">{num(s.score, 2, true)}</span>
              </span>
            </div>
            <p dir="rtl" lang="ar" className="ar mt-1 line-clamp-2 text-right text-text-2">
              {s.title}
            </p>
            <div className="mt-0.5 text-caption text-subtle">
              {SOURCE_LABEL[s.source]}, affects {session(s.sessionDate)}
            </div>
          </li>
        );
      })}
    </ol>
  );
}
