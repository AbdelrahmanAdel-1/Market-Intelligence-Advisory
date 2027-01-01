import { CircleMinus, CirclePlus, DatabaseZap, Minus, Radar, ServerOff } from "lucide-react";
import { useTranslations } from "next-intl";
import { Panel } from "@/components/data/panel";
import { EmptyState } from "@/components/data/states";
import type { NewsInterval, Polarity } from "@/lib/data/schemas";
import { DASH, num } from "@/lib/format";
import { cn } from "@/lib/utils";
import { bi } from "@/lib/bi";
import { byLocale } from "@/lib/by-locale";

/** The news API, its database or its data is missing: say what to start. */
export function NewsUnavailable({ problem }: { problem: "api" | "database" | "empty" }) {
  const states = {
    api: { icon: ServerOff, title: bi("The data service (API) is not running", "خدمة البيانات (API) لا تعمل"), command: "uvicorn --factory egx_mi.api.risk_ranking:create_app --port 8000" },
    database: { icon: DatabaseZap, title: bi("The database is not reachable", "تعذّر الوصول إلى قاعدة البيانات"), command: "docker compose up -d db" },
    empty: { icon: Radar, title: bi("No news analysis is loaded yet", "لم يُحمَّل تحليل الأخبار بعد"), command: "python -m egx_mi.models.news_analysis" },
  }[problem];
  return (
    <Panel>
      <EmptyState icon={states.icon} title={states.title}>
        {bi("Run this from the project folder, then reload the page:", "شغّل هذا الأمر من مجلد المشروع، ثم أعد تحميل الصفحة:")}
        <pre dir="ltr" className="mt-3 overflow-x-auto rounded-md bg-surface-2 p-3 text-left text-[12px]">{states.command}</pre>
      </EmptyState>
    </Panel>
  );
}

const POLARITY: Record<Polarity, { label: string; icon: typeof CirclePlus; tone: string }> = {
  positive: { label: "Positive", icon: CirclePlus, tone: "text-pos" },
  neutral: { label: "Neutral", icon: Minus, tone: "text-muted-foreground" },
  negative: { label: "Negative", icon: CircleMinus, tone: "text-neg" },
};

/** Sentiment label with an icon, never colour alone. `null` = no view (not neutral). */
export function PolarityTag({ polarity, className }: { polarity: Polarity | null; className?: string }) {
  if (polarity == null) return <span className={cn("text-muted-foreground", className)}>{DASH}</span>;
  const { icon: Icon, tone } = POLARITY[polarity];
  const label = <PolarityLabel polarity={polarity} />;
  return (
    <span className={cn("inline-flex items-center gap-1 text-[12px] font-medium", tone, className)}>
      <Icon className="size-3.5" aria-hidden />
      {label}
    </span>
  );
}

function PolarityLabel({ polarity }: { polarity: Polarity }) {
  const t = useTranslations("tone");
  return <>{t(polarity)}</>;
}

/**
 * One difference with its 95% interval, around zero (a forest-plot row). Units: places in the
 * ranking of 15; > 0 = riskier than Quant said. The interval is drawn; the numbers sit beside it.
 */
type Interval = Pick<NewsInterval, "difference" | "low" | "high">;
export function ForestRow({ value, span = 1.6, label, format = (v) => num(v, 2, true), unit = "places" }: { value: Interval; span?: number; label: string; format?: (v: number | null) => string; unit?: string }) {
  const w = 200;
  const x = (v: number) => ((Math.max(-span, Math.min(span, v)) + span) / (2 * span)) * w;
  const { difference: d, low, high } = value;
  const clear = low != null && high != null && (low > 0 || high < 0);
  return (
    <div className="flex items-center gap-3">
      <svg width={w} height={22} viewBox={`0 0 ${w} 22`} role="img" aria-label={bi(`${label}: ${format(d)} ${unit}, 95% interval ${format(low)} to ${format(high)}`, `${label}: ${format(d)} ${unit}، النطاق المرجّح (95%) من ${format(low)} إلى ${format(high)}`)} className="shrink-0 overflow-visible">
        <title>{bi(`${format(d)} ${unit} (95% interval ${format(low)} to ${format(high)})`, `${format(d)} ${unit} (النطاق المرجّح (95%) من ${format(low)} إلى ${format(high)})`)}</title>
        <line x1={x(0)} x2={x(0)} y1={0} y2={22} stroke="var(--border-strong)" />
        {d != null && low != null && high != null && (
          <>
            <line x1={x(low)} x2={x(high)} y1={11} y2={11} stroke={clear ? "var(--series-news)" : "var(--series-bench)"} strokeWidth={2} strokeLinecap="round" />
            <circle cx={x(d)} cy={11} r={4.5} fill={clear ? "var(--series-news)" : "var(--surface-1)"} stroke={clear ? "var(--surface-1)" : "var(--series-bench)"} strokeWidth={2} />
          </>
        )}
      </svg>
      <span className="num text-dense text-foreground">
        {format(d)}
        <span className="ms-1 text-caption text-muted-foreground">[{format(low)}, {format(high)}]</span>
      </span>
    </div>
  );
}

/** Axis caption under a column of ForestRows. */
export function ForestScale({ span = 1.6, left, right }: { span?: number; left?: string; right?: string }) {
  return (
    <div className="flex w-[200px] justify-between text-caption text-muted-foreground" aria-hidden>
      <span>{left ?? bi(`calmer ${num(-span, 1)}`, `أهدأ ${num(-span, 1)}`)}</span>
      <span>0</span>
      <span>{right ?? bi(`more volatile +${num(span, 1)}`, `أكثر تذبذبًا ${num(span, 1, true)}`)}</span>
    </div>
  );
}

/** Horizontal magnitude bar with its value beside it (HTML, so it reads without hover). */
export function MeterBar({ value, max, label, className }: { value: number; max: number; label: string; className?: string }) {
  return (
    <div className={cn("flex items-center gap-2", className)} title={label}>
      <div className="h-2 flex-1 rounded-full bg-surface-2">
        <div className="h-2 rounded-full bg-[var(--series-news)]" style={{ width: `${max ? Math.max(2, (value / max) * 100) : 0}%` }} />
      </div>
      <span className="num w-10 text-end text-dense text-foreground">{value}</span>
    </div>
  );
}

export const STATUS_LABEL: Record<string, string> = byLocale<Record<string, string>>({
  proposed: "Proposed", announced: "Announced", approved: "Approved", completed: "Completed",
  cancelled: "Cancelled", rejected: "Rejected", unclear: "Unclear",
}, () => ({ proposed: "مقترح", announced: "معلن", approved: "معتمد", completed: "مكتمل", cancelled: "ملغى", rejected: "مرفوض", unclear: "غير واضح" }));
export const HORIZON_LABEL: Record<string, string> = byLocale<Record<string, string>>(
  { short: "Short term", medium: "Medium term", long: "Long term", unclear: "Horizon unclear" },
  () => ({ short: "قصير المدى", medium: "متوسط المدى", long: "طويل المدى", unclear: "المدى غير واضح" }),
);
/** Event type names from the API (src/egx_mi/nlp/events/llm_schema.py EVENT_LABELS), in the app language. */
const EVENT_TYPE_AR: Record<string, string> = {
  Earnings: "النتائج المالية", "Capital increase": "زيادة رأس المال", "Capital decrease": "تخفيض رأس المال", Dividends: "توزيعات الأرباح",
  Acquisition: "استحواذ", "Sale of stake": "بيع حصة", Financing: "تمويل", Project: "مشروع", "Board decision": "قرار مجلس الإدارة",
  "Regulatory approval": "موافقة تنظيمية", "Financial analysis": "تحليل مالي", "Stock exchange decision": "قرار البورصة", Other: "أخرى",
  "All other types": "كل الأنواع الأخرى", "Any risk signal": "أي إشارة خطر",
};
export const eventType = (label: string) => bi(label, EVENT_TYPE_AR[label] ?? label);
