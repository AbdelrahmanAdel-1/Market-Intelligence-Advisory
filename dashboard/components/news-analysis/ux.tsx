import Link from "next/link";
import { ChevronDown, Info } from "lucide-react";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { cn } from "@/lib/utils";
import { bi } from "@/lib/bi";
import { byLocale } from "@/lib/by-locale";

const PHASES = () => [
  { href: "/news-analysis", step: "1", title: bi("What the news says", "ماذا تقول الأخبار"), question: bi("What did the AI find in the news?", "ماذا وجد الذكاء الاصطناعي في الأخبار؟") },
  { href: "/news-analysis/market", step: "2", title: bi("How the market reacts", "كيف يتفاعل السوق"), question: bi("Does it relate to price behaviour?", "هل ترتبط بحركة الأسعار؟") },
  { href: "/news-analysis/value", step: "3", title: bi("Value beyond prices", "قيمة تتجاوز الأسعار"), question: bi("Does it add anything the price model misses?", "هل تضيف شيئًا يفوت نموذج السعر؟") },
];

/** The three research phases as tabs; each tab says which question it answers. */
export function PhaseTabs({ active }: { active: 1 | 2 | 3 }) {
  return (
    <nav aria-label={bi("Research phases", "مراحل البحث")} className="mb-6 grid gap-2 main-sm:grid-cols-3">
      {PHASES().map((p, i) => {
        const current = i + 1 === active;
        return (
          <Link
            key={p.href}
            href={p.href}
            aria-current={current ? "page" : undefined}
            className={cn(
              "flex items-start gap-3 rounded-lg border px-3.5 py-3 transition-colors",
              current ? "border-[var(--series-news)] bg-surface-2" : "border-border hover:border-border-strong hover:bg-surface-2/60",
            )}
          >
            <span className={cn("num grid size-6 shrink-0 place-items-center rounded-full text-[12px] font-semibold", current ? "bg-[var(--series-news)] text-white" : "bg-surface-3 text-muted-foreground")}>
              {p.step}
            </span>
            <span className="min-w-0">
              <span className="block text-dense font-semibold text-foreground">{p.title}</span>
              <span className="block text-caption text-muted-foreground">{p.question}</span>
            </span>
          </Link>
        );
      })}
    </nav>
  );
}

/** "What we found": the answer in plain words, before any chart. */
export function Findings({ children }: { children: React.ReactNode }) {
  return (
    <section aria-label={bi("What we found", "ما وجدناه")} className="grid gap-3">
      <h2 className="text-[15px] leading-6 font-semibold text-foreground">{bi("What we found", "ما وجدناه")}</h2>
      <div className="grid gap-3 main-md:grid-cols-3">{children}</div>
    </section>
  );
}

export function Finding({ tone = "neutral", title, children }: { tone?: "neutral" | "signal" | "caution"; title: string; children: React.ReactNode }) {
  return (
    <div
      className={cn(
        "rounded-lg border p-4",
        tone === "signal" && "border-[var(--series-news)]/50 bg-surface-2",
        tone === "caution" && "border-dashed border-warn/60",
        tone === "neutral" && "border-border bg-surface-1",
      )}
    >
      <h3 className="text-dense font-semibold text-foreground">{title}</h3>
      <p className="mt-1.5 text-dense text-muted-foreground">{children}</p>
    </div>
  );
}

export const GLOSSARY = byLocale(
  {
    ndcg: "NDCG@3 scores how well the top 3 of a ranking matches what really happened: 1.00 is perfect, and a random order scores about 0.35.",
    interval: "95% interval: the range the true value plausibly lies in. If it does not cross 0, the effect is unlikely to be chance alone.",
    residual: "The model's error for one company and day: its predicted rank minus the actual rank. Above 0 means the company turned out more volatile than the model said.",
    abnormal: "Compared with the company's own recent normal and with the other companies that day, so a market-wide move does not count.",
    correlation: "Correlation from −1 to +1: how much two things rise and fall together, here within each company over time. Not proof that one causes the other.",
    sameRank: "News and no-news days are compared only where the model gave the same predicted rank, so the comparison is fair.",
  },
  () => ({
    ndcg: "دقة ترتيب أول 3 (NDCG@3) تقيس مدى تطابق أول 3 في الترتيب مع ما حدث فعلًا: 1.00 مثالي، والترتيب العشوائي يسجّل نحو 0.35.",
    interval: "النطاق المرجّح (95%): المدى الذي تقع فيه القيمة الحقيقية على الأرجح. إن لم يتجاوز 0، فمن غير المرجّح أن يكون الأثر صدفة وحدها.",
    residual: "خطأ النموذج لشركة واحدة في يوم واحد: المركز المتوقع ناقص المركز الفعلي. فوق 0 يعني أن الشركة كانت أكثر تذبذبًا مما قال النموذج.",
    abnormal: "مقارنةً بالوضع المعتاد الأخير للشركة نفسها وبالشركات الأخرى في اليوم نفسه، حتى لا تُحسب حركة السوق كله.",
    correlation: "الارتباط من −1 إلى +1: مدى ارتفاع شيئين وانخفاضهما معًا، هنا داخل كل شركة عبر الزمن. ليس دليلًا على أن أحدهما يسبّب الآخر.",
    sameRank: "تُقارن أيام الأخبار بأيام بلا أخبار فقط حيث أعطى النموذج المركز المتوقع نفسه، لتكون المقارنة عادلة.",
  }),
);

/** A term with its plain-language definition on hover or keyboard focus. */
export function Term({ children, define }: { children: React.ReactNode; define: string }) {
  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <span tabIndex={0} className="inline-flex cursor-help items-center gap-0.5 underline decoration-dotted decoration-border-strong underline-offset-4">
          {children}
          <Info className="size-3 text-muted-foreground" aria-hidden />
        </span>
      </TooltipTrigger>
      <TooltipContent className="max-w-xs text-[12px] leading-relaxed">{define}</TooltipContent>
    </Tooltip>
  );
}

/**
 * Rows × columns of counts, shaded in one hue (darker = more). Every cell shows its number, so
 * the shading only helps scanning and nothing depends on colour alone.
 */
export function HeatTable({ caption, columns, rows, columnLabel, rowLabel }: {
  caption: string;
  columns: string[];
  rows: { label: React.ReactNode; key: string; values: number[] }[];
  columnLabel: (c: string) => string;
  rowLabel: string;
}) {
  const max = Math.max(1, ...rows.flatMap((r) => r.values));
  return (
    <div className="overflow-x-auto" tabIndex={0} role="region" aria-label={caption}>
      <table className="w-full border-separate border-spacing-0.5 text-[12px]">
        <caption className="sr-only">{caption}</caption>
        <thead>
          <tr className="text-muted-foreground">
            <th scope="col" className="sticky start-0 bg-surface-1 px-2 py-1 text-start font-medium">{rowLabel}</th>
            {columns.map((c) => <th key={c} scope="col" className="px-1 py-1 text-center font-medium whitespace-nowrap">{columnLabel(c)}</th>)}
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.key}>
              <th scope="row" className="sticky start-0 bg-surface-1 px-2 py-1 text-start font-medium whitespace-nowrap text-foreground">{r.label}</th>
              {r.values.map((v, i) => (
                <td key={i} className="p-0">
                  <div
                    // Fill capped at 66 % so the normal text colour keeps at least 4.5:1 in both themes (WCAG AA; computed).
                    className={cn("num min-w-8 rounded-[3px] px-1 py-1.5 text-center", v ? "text-foreground" : "text-subtle")}
                    style={{ background: v ? `color-mix(in oklab, var(--series-news) ${Math.round(12 + (v / max) * 54)}%, transparent)` : "transparent" }}
                    title={`${typeof r.label === "string" ? r.label : r.key}, ${columnLabel(columns[i])}: ${v}`}
                  >
                    {v || "·"}
                  </div>
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** The answer in two or three short lines, before any chart. Lighter than a row of cards. */
export function InShort({ items, note }: { items: React.ReactNode[]; note?: React.ReactNode }) {
  return (
    <section aria-label={bi("In short", "باختصار")} className="rounded-lg border border-border bg-surface-1 px-4 py-3.5">
      <h2 className="text-[15px] leading-6 font-semibold text-foreground">{bi("In short", "باختصار")}</h2>
      <ul className="mt-2 grid gap-1.5">
        {items.map((item, i) => (
          <li key={i} className="flex gap-2.5 text-dense text-foreground">
            <span aria-hidden className="mt-2 size-1.5 shrink-0 rounded-full bg-[var(--series-news)]" />
            <span>{item}</span>
          </li>
        ))}
      </ul>
      {note && <p className="mt-2.5 text-caption text-muted-foreground">{note}</p>}
    </section>
  );
}

/** Folded content: the first part stays visible, the rest opens on demand (no client code). */
export function More({ label, children, className }: { label: string; children: React.ReactNode; className?: string }) {
  return (
    <details className={cn("group", className)}>
      <summary className="inline-flex cursor-pointer list-none items-center gap-1.5 rounded-md border border-border px-3 py-1.5 text-dense font-medium text-foreground transition-colors hover:border-border-strong [&::-webkit-details-marker]:hidden">
        <ChevronDown className="size-4 transition-transform group-open:rotate-180" aria-hidden />
        <span className="group-open:hidden">{label}</span>
        <span className="hidden group-open:inline">{bi("Show less", "اعرض أقل")}</span>
      </summary>
      <div className="mt-4">{children}</div>
    </details>
  );
}
