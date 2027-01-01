import Link from "next/link";
import type { NewsContext, RiskRow } from "@/lib/data/schemas";
import { DASH, pct } from "@/lib/format";
import { MODEL_PARAM, type ModelKey } from "@/lib/models";
import { cn } from "@/lib/utils";
import { NewsCell } from "./news-cell";
import { RiskLightTag } from "./risk-light";

const thBase = "px-3 py-2 text-caption font-medium whitespace-nowrap text-muted-foreground";
const th = `${thBase} text-left`;
const thRight = `${thBase} text-right`; // not cn(): it would drop text-caption as a conflict with text-right
const td = "px-3 py-2.5 align-middle";

export function RiskTable({ date, rows, names, outcomeKnown, horizon, news, model = "price" }: { date: string; rows: RiskRow[]; names: Record<string, string | null>; outcomeKnown: boolean; horizon: number; news?: NewsContext["companies"] | null; model?: ModelKey }) {
  const view = MODEL_PARAM[model];
  // Compare a company with its neighbour in this ranking (the next place, or the previous one for the last).
  const sorted = [...rows].sort((a, b) => a.rank - b.rank);
  const compare = (t: string) => {
    const i = sorted.findIndex((r) => r.ticker === t);
    const other = sorted[i + 1] ?? sorted[i - 1];
    const list = other ? `${t},${other.ticker}` : t;
    return `/companies/compare?${new URLSearchParams({ ...(view ? { model: view } : {}), date, companies: list, company: t })}`;
  };
  const explain = (t: string) => `/explainability?${new URLSearchParams({ ...(MODEL_PARAM[model] ? { model: MODEL_PARAM[model]! } : {}), date, company: t })}`;
  return (
    <div className="overflow-x-auto" tabIndex={0} role="region" aria-label="Volatility ranking table">
      <table className="w-full min-w-[1120px] border-collapse text-body">
        <caption className="sr-only">Companies from the most volatile to the calmest expected over the next {horizon} sessions</caption>
        <thead className="border-b border-border">
          <tr>
            <th scope="col" className={th}>Rank</th>
            <th scope="col" className={th}>Company</th>
            <th scope="col" className={th}>Group</th>
            <th scope="col" className={th}>Main reason</th>
            <th scope="col" className={thRight} title="Standard deviation of daily returns over the last 20 sessions: how much the price typically moves in a day">
              Daily volatility
            </th>
            {news && (
              <th scope="col" className={`${th} border-l border-border`} title="Context only: the news did not change the ranking">
                News, last 5 sessions
              </th>
            )}
            <th scope="col" className={`${thRight} border-l border-border`}>Actual rank later</th>
            <th scope="col" className={thRight}>Largest fall later</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.ticker} data-evidence-row={r.ticker} className="border-b border-border last:border-0 hover:bg-surface-2">
              <td className={cn(td, "num text-[15px] font-semibold text-foreground")}>{r.rank}</td>
              <th scope="row" className={cn(td, "text-left font-normal")}>
                {r.ticker in names ? (
                  <Link href={`/companies/${r.ticker}`} className="font-semibold text-foreground hover:text-link hover:underline">
                    {r.ticker}
                  </Link>
                ) : (
                  <span className="font-semibold text-foreground">{r.ticker}</span>
                )}
                <CompanyName english={r.nameEn ?? names[r.ticker] ?? null} arabic={r.nameAr} />
              </th>
              <td className={td}><RiskLightTag light={r.light} /></td>
              <td className={cn(td, "min-w-[280px]")}>
                <span className="font-medium text-foreground">{r.reason}</span>
                <span className="block text-caption text-muted-foreground">{r.evidence}</span>
                <span className="flex flex-wrap gap-x-3">
                  <Link href={`${explain(r.ticker)}#why`} className="text-caption font-medium text-link hover:underline" aria-label={`Why ${r.ticker} ranks here`}>Why here?</Link>
                  <Link href={`${explain(r.ticker)}#change`} className="text-caption font-medium text-link hover:underline" aria-label={`Why did the rank of ${r.ticker} change?`}>Why did the rank change?</Link>
                  <Link href={compare(r.ticker)} className="text-caption font-medium text-link hover:underline" aria-label={`Compare ${r.ticker} with other companies`}>Compare</Link>
                </span>
              </td>
              <td className={cn(td, "num text-right")}>{r.dailyMove20 == null ? DASH : `±${pct(r.dailyMove20)}`}</td>
              {news && <td className={cn(td, "min-w-[220px] border-l border-border")}><NewsCell ticker={r.ticker} context={news[r.ticker]} /></td>}
              <td className={cn(td, "num border-l border-border text-right")}>{r.actualRank ?? DASH}</td>
              <td className={cn(td, "num text-right")}>{r.largestFall == null ? DASH : pct(-r.largestFall)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {!outcomeKnown && <p className="px-3 pt-3 text-caption text-muted-foreground">The last two columns are empty because {horizon} sessions have not passed yet in the data.</p>}
    </div>
  );
}

function CompanyName({ english, arabic }: { english: string | null; arabic: string | null }) {
  if (english) return <span className="block text-caption text-muted-foreground">{english}</span>;
  if (arabic)
    return (
      <span className="block text-caption text-muted-foreground">
        <bdi lang="ar" dir="rtl" className="font-arabic">{arabic}</bdi>
      </span>
    );
  return null;
}
