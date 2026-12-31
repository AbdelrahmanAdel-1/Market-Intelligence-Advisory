import Link from "next/link";
import { ArrowDown, ArrowUp, Equal } from "lucide-react";
import type { ModelCompareDay, NewsContext } from "@/lib/data/schemas";
import { DASH } from "@/lib/format";
import { cn } from "@/lib/utils";
import { NewsCell } from "./news-cell";

const th = "px-3 py-2 text-caption font-medium whitespace-nowrap text-muted-foreground text-left";
const td = "px-3 py-2.5 align-middle";

/** How a tested model moved a company against the price model. */
function Move({ price, news }: { price: number; news: number }) {
  const d = price - news;
  if (d === 0) return <span className="inline-flex items-center gap-1 text-caption text-muted-foreground"><Equal className="size-3.5" aria-hidden />same place</span>;
  const up = d > 0;
  const Icon = up ? ArrowUp : ArrowDown;
  return (
    <span className="inline-flex items-center gap-1 text-dense font-medium text-foreground">
      <Icon className={cn("size-3.5", up ? "text-warn" : "text-muted-foreground")} aria-hidden />
      {Math.abs(d)} {up ? "riskier" : "calmer"}
      <span className="text-caption font-normal text-muted-foreground">(was #{price})</span>
    </span>
  );
}

export function CompareTable({ day, names, news, label = "Price + sentiment model" }: { day: ModelCompareDay; names: Record<string, string | null>; news: NewsContext["companies"] | null; label?: string }) {
  return (
    <div className="overflow-x-auto" tabIndex={0} role="region" aria-label={`${label} ranking`}>
      <table className="w-full min-w-[760px] border-collapse text-body">
        <caption className="sr-only">{`Companies ranked by the ${label.toLowerCase()}, riskiest first, with the change against the price model`}</caption>
        <thead className="border-b border-border">
          <tr>
            <th scope="col" className={th}>Rank</th>
            <th scope="col" className={th}>Company</th>
            <th scope="col" className={th}>Against the price model</th>
            {news && <th scope="col" className={th}>News, last 5 sessions</th>}
            <th scope="col" className={`${th} border-l border-border text-right`}>Actual rank later</th>
          </tr>
        </thead>
        <tbody>
          {day.rows.map((r) => (
            <tr key={r.ticker} className="border-b border-border last:border-0 hover:bg-surface-2">
              <td className={cn(td, "num text-[15px] font-semibold text-foreground")}>{r.rank}</td>
              <th scope="row" className={cn(td, "text-left font-normal")}>
                <Link href={`/news-analysis/${r.ticker}`} className="font-semibold text-foreground hover:text-link hover:underline">{r.ticker}</Link>
                {names[r.ticker] && <span className="block text-caption text-muted-foreground">{names[r.ticker]}</span>}
              </th>
              <td className={td}><Move price={r.priceRank} news={r.rank} /></td>
              {news && <td className={cn(td, "min-w-[200px]")}><NewsCell ticker={r.ticker} context={news[r.ticker]} /></td>}
              <td className={cn(td, "num border-l border-border text-right")}>
                {r.actualRank ?? DASH}
                {r.actualRank != null && <span className="block text-caption text-muted-foreground">{r.actualRank === r.rank ? "spot on" : `off by ${Math.abs(r.actualRank - r.rank)}`}</span>}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
