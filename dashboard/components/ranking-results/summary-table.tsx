import Link from "next/link";
import type { RankingRoundSummary, RankingStageResults } from "@/lib/data/schemas";
import { date, DASH, int } from "@/lib/format";
import { cn } from "@/lib/utils";
import { fmt } from "./format";

const COLUMNS: { label: string; hint: string; value: (r: RankingRoundSummary) => string }[] = [
  { label: "NDCG@3", hint: "Primary metric: quality of the top 3 against the actual relevance grades (1 = perfect)", value: (r) => fmt.ndcg(r.ndcgAt3) },
  { label: "NDCG@5", hint: "Supporting: quality of the top 5", value: (r) => fmt.ndcg(r.ndcgAt5) },
  { label: "NDCG@10", hint: "Supporting: quality of the top 10", value: (r) => fmt.ndcg(r.ndcgAt10) },
  { label: "IC", hint: "Mean daily Pearson correlation of score and realized risk-adjusted return", value: (r) => fmt.corr(r.ic.mean) },
  { label: "RankIC", hint: "Mean daily Spearman correlation of score and realized risk-adjusted return", value: (r) => fmt.corr(r.rankIc.mean) },
  { label: "RankIC IR", hint: "Mean RankIC divided by its daily standard deviation", value: (r) => fmt.ir(r.rankIc.ir) },
  { label: "Spread (risk-adj.)", hint: "Mean of top-3 minus bottom-3 realized risk-adjusted return", value: (r) => fmt.spreadTarget(r.spreadTarget.mean) },
  { label: "Spread (return)", hint: "Mean of top-3 minus bottom-3 realized forward return", value: (r) => fmt.spreadReturn(r.spreadReturn.mean) },
  { label: "Spread > 0", hint: "Share of dates where the top 3 beat the bottom 3 (risk-adjusted)", value: (r) => fmt.share(r.spreadTarget.positiveShare) },
];

function dates(r: RankingRoundSummary) {
  if (r.isMean) return <span className="text-subtle">Equal weight per round</span>;
  return (
    <>
      <span className="block whitespace-nowrap">
        {date(r.firstDate)} – {date(r.lastDate)}
      </span>
      <span className="block text-[12px] text-subtle">{int(r.nDates)} ranking dates</span>
    </>
  );
}

/** One row per round plus the stored stage mean row (served as the report wrote it). */
export function SummaryTable({ stage, selectedRound, roundHref }: { stage: RankingStageResults; selectedRound: number; roundHref: (round: number) => string }) {
  const rows = stage.mean ? [...stage.rounds, stage.mean] : stage.rounds;
  return (
    <div className="relative -mx-1 overflow-x-auto px-1" tabIndex={0} role="region" aria-label="Results by round, scrollable">
      <table className="w-full min-w-[880px] text-dense">
        <caption className="sr-only">Ranking quality per walk-forward round: NDCG at 3, 5 and 10, IC, RankIC and the top-3 minus bottom-3 spread</caption>
        <thead>
          <tr className="border-b border-border text-[12px] text-muted-foreground">
            <th scope="col" className="py-2 pr-3 text-left font-medium">Round</th>
            <th scope="col" className="py-2 pr-3 text-left font-medium">Evaluation dates</th>
            {COLUMNS.map((c) => (
              <th key={c.label} scope="col" className={cn("py-2 pl-3 text-right font-medium whitespace-nowrap", c.label === "NDCG@3" && "text-foreground")}>
                <span title={c.hint}>{c.label}</span>
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => {
            const selected = !r.isMean && r.round === selectedRound;
            return (
              <tr
                key={r.label}
                aria-current={selected ? "true" : undefined}
                className={cn("border-b border-border/60 last:border-0", r.isMean && "border-t border-border bg-surface-2/60 font-medium", selected && "bg-surface-2")}
              >
                <th scope="row" className="py-2.5 pr-3 text-left font-medium whitespace-nowrap">
                  {r.isMean || r.round == null ? (
                    r.label
                  ) : (
                    <Link href={roundHref(r.round)} scroll={false} className={cn("num hover:text-link hover:underline", selected ? "text-foreground" : "text-text-2")}>
                      {r.label}
                      {selected && <span className="sr-only"> (selected)</span>}
                    </Link>
                  )}
                </th>
                <td className="num py-2.5 pr-3 text-left text-muted-foreground">{dates(r)}</td>
                {COLUMNS.map((c) => {
                  const value = c.value(r);
                  return (
                    <td key={c.label} className={cn("num py-2.5 pl-3 text-right", c.label === "NDCG@3" && "font-semibold")}>
                      {value === DASH ? (
                        <>
                          <span className="text-subtle" aria-hidden>
                            {DASH}
                          </span>
                          <span className="sr-only">{r.isMean ? "not reported for the mean" : "undefined"}</span>
                        </>
                      ) : (
                        value
                      )}
                    </td>
                  );
                })}
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
