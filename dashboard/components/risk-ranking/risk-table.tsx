import Link from "next/link";
import { useLocale, useTranslations } from "next-intl";
import { evidenceIn, reasonIn } from "@/i18n/data-ar";
import type { NewsContext, RiskRow } from "@/lib/data/schemas";
import { DASH, pct } from "@/lib/format";
import { MODEL_PARAM, type ModelKey } from "@/lib/models";
import { cn } from "@/lib/utils";
import { NewsCell } from "./news-cell";
import { RiskLightTag } from "./risk-light";

const thBase = "px-3 py-2 text-caption font-medium whitespace-nowrap text-muted-foreground";
const th = `${thBase} text-start`;
const thRight = `${thBase} text-end`; // not cn(): it would drop text-caption as a conflict with text-end
const td = "px-3 py-2.5 align-middle";

export function RiskTable({ date, rows, names, outcomeKnown, horizon, news, model = "price" }: { date: string; rows: RiskRow[]; names: Record<string, string | null>; outcomeKnown: boolean; horizon: number; news?: NewsContext["companies"] | null; model?: ModelKey }) {
  const view = MODEL_PARAM[model];
  const t = useTranslations("table");
  const locale = useLocale();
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
    <div className="overflow-x-auto" tabIndex={0} role="region" aria-label={t("region")}>
      <table className="w-full min-w-[1120px] border-collapse text-body">
        <caption className="sr-only">{t("caption", { n: horizon })}</caption>
        <thead className="border-b border-border">
          <tr>
            <th scope="col" className={th}>{t("rank")}</th>
            <th scope="col" className={th}>{t("company")}</th>
            <th scope="col" className={th}>{t("group")}</th>
            <th scope="col" className={th}>{t("reason")}</th>
            <th scope="col" className={thRight} title={t("dailyTitle")}>
              {t("daily")}
            </th>
            {news && (
              <th scope="col" className={`${th} border-s border-border`} title={t("newsTitle")}>
                {t("news")}
              </th>
            )}
            <th scope="col" className={`${thRight} border-s border-border`}>{t("actual")}</th>
            <th scope="col" className={thRight}>{t("fall")}</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.ticker} data-evidence-row={r.ticker} className="border-b border-border last:border-0 hover:bg-surface-2">
              <td className={cn(td, "num text-[15px] font-semibold text-foreground")}>{r.rank}</td>
              <th scope="row" className={cn(td, "text-start font-normal")}>
                {r.ticker in names ? (
                  <Link href={`/companies/${r.ticker}`} className="tap font-semibold text-foreground hover:text-link hover:underline">
                    {r.ticker}
                  </Link>
                ) : (
                  <span className="font-semibold text-foreground">{r.ticker}</span>
                )}
                <CompanyName english={r.nameEn ?? names[r.ticker] ?? null} arabic={r.nameAr} preferArabic={locale === "ar"} />
              </th>
              <td className={td}><RiskLightTag light={r.light} /></td>
              <td className={cn(td, "min-w-[280px]")}>
                <span className="font-medium text-foreground">{reasonIn(r.reason, locale)}</span>
                <span className="block text-caption text-muted-foreground">{evidenceIn(r.evidence, locale)}</span>
                <span className="flex flex-wrap gap-x-3">
                  <Link href={`${explain(r.ticker)}#why`} className="relative inline-flex min-w-6 justify-center text-caption font-medium text-link hover:underline">{t("why")}<span className="sr-only"> ({r.ticker})</span></Link>
                  <Link href={`${explain(r.ticker)}#change`} className="relative inline-flex min-w-6 justify-center text-caption font-medium text-link hover:underline">{t("change")}<span className="sr-only"> ({r.ticker})</span></Link>
                  <Link href={compare(r.ticker)} className="relative inline-flex min-w-6 justify-center text-caption font-medium text-link hover:underline">{t("compare")}<span className="sr-only"> ({r.ticker})</span></Link>
                </span>
              </td>
              <td className={cn(td, "num text-end")}><bdi>{r.dailyMove20 == null ? DASH : `±${pct(r.dailyMove20)}`}</bdi></td>
              {news && <td className={cn(td, "min-w-[220px] border-s border-border")}><NewsCell ticker={r.ticker} context={news[r.ticker]} /></td>}
              <td className={cn(td, "num border-s border-border text-end")}>{r.actualRank ?? DASH}</td>
              <td className={cn(td, "num text-end")}><bdi>{r.largestFall == null ? DASH : pct(-r.largestFall)}</bdi></td>
            </tr>
          ))}
        </tbody>
      </table>
      {!outcomeKnown && <p className="px-3 pt-3 text-caption text-muted-foreground">{t("emptyLater", { n: horizon })}</p>}
    </div>
  );
}

function CompanyName({ english, arabic, preferArabic }: { english: string | null; arabic: string | null; preferArabic?: boolean }) {
  if (preferArabic && arabic) return <span lang="ar" className="block text-caption text-muted-foreground">{arabic}</span>;
  if (english) return <span className="block text-caption text-muted-foreground">{english}</span>;
  if (arabic)
    return (
      <span className="block text-caption text-muted-foreground">
        <bdi lang="ar" dir="rtl" className="font-arabic">{arabic}</bdi>
      </span>
    );
  return null;
}
