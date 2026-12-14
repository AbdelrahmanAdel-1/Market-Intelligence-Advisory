import Link from "next/link";
import { Delta } from "@/components/data/delta";
import type { RankedList } from "@/lib/data/schemas";
import { date, DASH } from "@/lib/format";
import { cn } from "@/lib/utils";
import { fmt } from "./format";

const GRADE_HINT = "Actual relevance grade from the realized risk-adjusted return: 4 = top 3 that day, 0 = bottom 3";

/**
 * The 15 companies of one ranking date, ordered by the model's score.
 * `companyTickers` maps canonical company id → the dashboard's ticker (join on the id, data rule 5);
 * a company without a match is shown without a link.
 */
export function RankedListTable({ list, companyTickers }: { list: RankedList; companyTickers: Record<string, string> }) {
  const size = list.rows.length;
  return (
    <div className="relative -mx-1 overflow-x-auto px-1" tabIndex={0} role="region" aria-label="Ranked list, scrollable">
      <table className="w-full min-w-[760px] text-dense">
        <caption className="sr-only">
          The {size} companies ranked by predicted score on {date(list.date)}, with the outcomes that were realized after the ranking date
        </caption>
        <thead>
          <tr className="border-b border-border text-[12px] text-muted-foreground">
            <th scope="col" className="py-2 pr-3 text-right font-medium">Rank</th>
            <th scope="col" className="py-2 pr-3 text-left font-medium">Company</th>
            <th scope="col" className="py-2 pr-3 text-right font-medium">Score</th>
            <th scope="col" className="border-l border-border py-2 pr-3 pl-3 text-right font-medium" title={GRADE_HINT}>Actual grade</th>
            <th scope="col" className="py-2 pr-3 text-right font-medium">Risk-adj. return</th>
            <th scope="col" className="py-2 pr-3 text-right font-medium">Return t+1→t+6</th>
            <th scope="col" className="py-2 text-right font-medium">Exit</th>
          </tr>
          <tr className="text-[11px] text-subtle">
            <th colSpan={3} scope="colgroup" className="pb-1.5 text-left font-normal">
              Model: known on the ranking date
            </th>
            <th colSpan={4} scope="colgroup" className="border-l border-border pb-1.5 pl-3 text-left font-normal">
              Realized: known only after the exit date, never used for the ranking
            </th>
          </tr>
        </thead>
        <tbody>
          {list.rows.map((r) => {
            const ticker = companyTickers[r.companyId];
            const boundary = r.rank === 3 || r.rank === size - 3;
            return (
              <tr key={r.companyId} className={cn("border-b border-border/60 last:border-0", boundary && "border-b-2 border-b-border-strong", r.isTop3 && "bg-surface-2/60")}>
                <td className="num py-2 pr-3 text-right font-semibold">
                  {r.rank}
                  {r.isTop3 && <span className="sr-only">, top 3</span>}
                  {r.isBottom3 && <span className="sr-only">, bottom 3</span>}
                </td>
                <td className="py-2 pr-3">
                  <div className="flex items-center gap-2">
                    {ticker ? (
                      <Link href={`/companies/${ticker}`} className="num font-semibold text-foreground hover:text-link hover:underline">
                        {r.instrument}
                      </Link>
                    ) : (
                      <span className="num font-semibold" title="No company page for this id">{r.instrument}</span>
                    )}
                    {r.isTop3 && <Tag>Top 3</Tag>}
                    {r.isBottom3 && <Tag>Bottom 3</Tag>}
                    {r.scoreTieSize > 1 && (
                      <span className="text-[11px] text-warn" title={`${r.scoreTieSize} companies share this exact score; the order among them is by symbol`}>
                        tied ×{r.scoreTieSize}
                      </span>
                    )}
                  </div>
                  <div className="flex flex-wrap gap-x-3 text-[12px] text-muted-foreground">
                    <span>{r.nameEn ?? DASH}</span>
                    {r.nameAr && (
                      <span dir="rtl" lang="ar" className="ar">
                        {r.nameAr}
                      </span>
                    )}
                  </div>
                </td>
                <td className="num py-2 pr-3 text-right">{fmt.score(r.score)}</td>
                <td className="num border-l border-border py-2 pr-3 pl-3 text-right">{r.relevanceGrade}</td>
                <td className="py-2 pr-3 text-right">
                  <Delta value={r.riskAdjustedReturn} format={fmt.riskAdj} label="Realized risk-adjusted return" className="justify-end" />
                </td>
                <td className="py-2 pr-3 text-right">
                  <Delta value={r.forwardReturn5d} format={fmt.ret} label="Realized forward return" className="justify-end" />
                </td>
                <td className="num py-2 text-right text-muted-foreground">{r.targetExitDate ? date(r.targetExitDate) : DASH}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

function Tag({ children }: { children: React.ReactNode }) {
  return <span className="rounded-sm border border-border px-1 text-[10px] leading-4 font-medium text-muted-foreground">{children}</span>;
}
