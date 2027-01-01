import Link from "next/link";
import { useTranslations } from "next-intl";
import { TriangleAlert } from "lucide-react";
import { PolarityTag, STATUS_LABEL, eventType } from "@/components/news-analysis/parts";
import type { NewsContext } from "@/lib/data/schemas";
import { DASH, date, num } from "@/lib/format";

type Context = NewsContext["companies"][string] | undefined;

/** News beside a risk row: article count and Laya tone over 5 sessions, and the latest LLM event (*). */
export function NewsCell({ ticker, context }: { ticker: string; context: Context }) {
  const t = useTranslations("newsCell");
  if (!context || (context.articles5 === 0 && !context.latestEvent)) {
    return <span className="text-caption text-muted-foreground">{DASH} {t("none")}</span>;
  }
  const { articles5, net5, latestEvent: e } = context;
  const tone = net5 == null ? null : net5 > 0.15 ? "positive" : net5 < -0.15 ? "negative" : "neutral";
  return (
    <div className="grid gap-1 text-dense">
      <div className="flex flex-wrap items-center gap-2" title={net5 == null ? undefined : t("toneTitle", { value: num(net5, 2, true) })}>
        {articles5 ? (
          <Link href={`/news-analysis/${ticker}`} className="tap num justify-center font-medium text-link hover:underline" aria-label={t("articlesLabel", { ticker, count: articles5 })}>
            {t("articles", { count: articles5 })}
          </Link>
        ) : (
          <span className="text-muted-foreground">{DASH} {t("noArticles")}</span>
        )}
        {tone && <PolarityTag polarity={tone} />}
      </div>
      {e && (
        <span className="flex items-start gap-1 text-caption text-muted-foreground">
          {e.riskSignal && <TriangleAlert className="mt-0.5 size-3.5 shrink-0 text-warn" aria-label={t("risk")} />}
          <span><span className="text-text-2">{eventType(e.label)}*</span> · {STATUS_LABEL[e.status]?.toLowerCase() ?? e.status} · {date(e.date)}</span>
        </span>
      )}
    </div>
  );
}
