import Link from "next/link";
import { CircleOff, FileCheck2, Info, MinusCircle, NotebookPen, ShieldAlert, ShieldCheck, ShieldX, TriangleAlert, Wrench } from "lucide-react";
import { PolarityTag } from "@/components/news-analysis/parts";
import { FlagChip, type FlagInfo } from "@/components/news/poc-feed";
import type { GuardrailExample, GuardrailHeld, GuardrailResult, Guardrails } from "@/lib/data/schemas";
import { cairoTime, int, month, pct, session } from "@/lib/format";
import { cn } from "@/lib/utils";
import { arN, bi } from "@/lib/bi";
import { byLocale } from "@/lib/by-locale";
import { FINDING_AR, GUARDRAIL_AR } from "@/i18n/data-ar";
import { currentLocale } from "@/lib/locale";
import { plain } from "@/lib/plain";
const isAr = () => currentLocale() === "ar";

const DECISIONS = [
  { key: "PASS", get label() { return bi("Pass", "مقبول"); }, icon: ShieldCheck, cls: "text-pos", get note() { return bi("Approved for use", "معتمد للاستخدام"); } },
  { key: "REVIEW", get label() { return bi("Review", "يحتاج مراجعة"); }, icon: ShieldAlert, cls: "text-warn", get note() { return bi("Held until it is fixed and passes again", "معلَّق حتى يُصحَّح ويجتاز الفحوص مرة أخرى"); } },
  { key: "REJECT", get label() { return bi("Reject", "مرفوض"); }, icon: ShieldX, cls: "text-neg", get note() { return bi("Blocked for good", "ممنوع نهائيًا"); } },
] as const;

/** The three possible outcomes, with how many articles got each; then what Review means and what was approved. */
export function DecisionStrip({
  decisions,
  level2,
  level2Articles,
  reviewGroups,
  total: articles,
}: {
  decisions: Guardrails["decisions"];
  level2: number;
  level2Articles: number | null;
  reviewGroups: Guardrails["reviewGroups"];
  total: number;
}) {
  const total = DECISIONS.reduce((s, d) => s + (decisions[d.key] ?? 0), 0);
  const review = decisions.REVIEW ?? 0;
  return (
    <div className="grid gap-3">
    <div className="grid gap-3 main-sm:grid-cols-2 main-lg:grid-cols-4">
      {DECISIONS.map((d) => (
        <div key={d.key} className="rounded-lg border border-border bg-surface-1 p-4">
          <div className={cn("flex items-center gap-1.5 text-dense font-semibold", d.cls)}>
            <d.icon className="size-4" aria-hidden />
            {d.label}
          </div>
          <div className="num mt-1 text-[28px] leading-9 font-semibold text-foreground">{int(decisions[d.key] ?? 0)}</div>
          <div className="text-caption text-muted-foreground">
            {total ? pct((decisions[d.key] ?? 0) / total, 0) : "—"} · {d.note}
          </div>
        </div>
      ))}
      <div className="rounded-lg border border-border bg-surface-2 p-4">
        <div className="flex items-center gap-1.5 text-dense font-semibold text-foreground">
          <FileCheck2 className="size-4 text-accent-ink" aria-hidden />
          {bi("Approved for the next stage", "معتمد للمرحلة التالية")}
        </div>
        <div className="num mt-1 text-[28px] leading-9 font-semibold text-foreground">{int(level2Articles ?? decisions.PASS ?? 0)}</div>
        <div className="text-caption text-muted-foreground">{bi(`articles · ${int(level2)} approved event-company records`, `مقالة · ${arN(level2, "سجل", "سجلات")} حدث وشركة معتمد`)}</div>
      </div>
    </div>
    {review > 0 && (
      <div className="grid gap-2 rounded-lg border border-border bg-surface-1 p-4 text-dense text-text-2 main-sm:grid-cols-2">
        <p className="flex items-start gap-2">
          <MinusCircle className="mt-0.5 size-4 shrink-0 text-warn" aria-hidden />
          <span>
            <span className="num font-semibold text-foreground">{int(reviewGroups.noEvent)}</span>{bi(` of the ${int(review)} in Review have `, ` من ${int(review)} مقالة للمراجعة `)}<strong className="font-medium text-foreground">{bi("no event, and the run cannot confirm the AI finished them", "بلا حدث، ولا يستطيع التشغيل تأكيد أن الذكاء الاصطناعي أنهاها")}</strong>{bi(". An empty answer may be right or may be a failed run, so they wait for the AI event step to be re-run with its metadata.", ". قد تكون الإجابة الفارغة صحيحة أو نتيجة تشغيل فاشل، لذا تنتظر إعادة تشغيل خطوة الأحداث مع بياناتها الوصفية.")}
          </span>
        </p>
        <p className="flex items-start gap-2">
          <TriangleAlert className="mt-0.5 size-4 shrink-0 text-warn" aria-hidden />
          <span>
            <span className="num font-semibold text-foreground">{int(reviewGroups.problem)}</span>{bi(" have ", " فيها ")}<strong className="font-medium text-foreground">{bi("a problem a check found", "مشكلة وجدها أحد الفحوص")}</strong>{bi(", such as a quote that does not name the company or a label the quote does not support. Each reason is listed below.", "، مثل اقتباس لا يذكر الشركة أو تصنيف لا يدعمه الاقتباس. كل سبب مذكور أدناه.")}
          </span>
        </p>
      </div>
    )}
    <p className="flex items-start gap-2 text-caption text-muted-foreground">
      <Info className="mt-0.5 size-3.5 shrink-0" aria-hidden />
      {bi(
        `The price + news tone model elsewhere in the app was trained before this run, on all ${int(articles)} articles with their news tone. It has not been retrained on the approved set.`,
        `نموذج السعر + نبرة الأخبار في بقية التطبيق تدرّب قبل هذا التشغيل، على كل المقالات (${int(articles)}) بنبرتها. ولم يُعَد تدريبه على المجموعة المعتمدة.`,
      )}
    </p>
    </div>
  );
}

const ROLE: Record<GuardrailResult["role"], { label: string; icon: typeof ShieldX; cls: string }> = {
  blocks: { get label() { return bi("Can hold", "قد يعلّق"); }, icon: ShieldX, cls: "text-text-2" },
  flags: { get label() { return bi("Notes only", "ملاحظات فقط"); }, icon: ShieldAlert, cls: "text-text-2" },
  disabled: { get label() { return bi("Switched off", "مُعطَّل"); }, icon: CircleOff, cls: "text-subtle" },
  logs: { get label() { return bi("Records only", "يسجّل فقط"); }, icon: NotebookPen, cls: "text-text-2" },
};

/** What this run found for one guardrail, in words. */
function Outcome({ g, total }: { g: GuardrailResult; total: number }) {
  const c = g.counts;
  if (g.role === "disabled")
    return (
      <span className="inline-flex items-center gap-1.5 text-dense text-subtle">
        <CircleOff className="size-4" aria-hidden />
        {bi("Not run in this prototype", "لم يُشغَّل في هذا النموذج الأولي")}
      </span>
    );
  return (
    <div className="grid gap-1">
      <span className="inline-flex items-center gap-1.5 text-dense font-medium text-pos">
        <ShieldCheck className="size-4" aria-hidden />
        {bi(`${int(c.passed + c.warning)} passed`, `${int(c.passed + c.warning)} اجتاز`)}
      </span>
      {c.warning > 0 && (
        <span className="inline-flex items-center gap-1.5 text-caption text-warn">
          <ShieldAlert className="size-3.5" aria-hidden />
          {bi(`${int(c.warning)} with a note`, `${int(c.warning)} مع ملاحظة`)}
        </span>
      )}
      {c.failed > 0 && (
        <span className="inline-flex items-center gap-1.5 text-caption text-neg">
          <ShieldX className="size-3.5" aria-hidden />
          {bi(`${int(c.failed)} failed`, `${int(c.failed)} فشل`)}
        </span>
      )}
      {c.notEvaluated > 0 && <span className="text-caption text-muted-foreground">{bi(`${int(c.notEvaluated)} could not be checked`, `${int(c.notEvaluated)} تعذّر فحصه`)}</span>}
      {c.error > 0 && <span className="text-caption text-muted-foreground">{bi(`${int(c.error)} could not run (already held by G1)`, `${int(c.error)} تعذّر تشغيله (معلَّق أصلًا في G1)`)}</span>}
      {c.notApplicable > 0 && c.notApplicable < total && <span className="text-caption text-muted-foreground">{bi(`${int(c.notApplicable)} had no event to check`, `${int(c.notApplicable)} بلا حدث لفحصه`)}</span>}
    </div>
  );
}

/** The eight checks: what each one looks at, whether it can block, and what it found in this run. */
export function GuardrailList({ guardrails, total }: { guardrails: GuardrailResult[]; total: number }) {
  return (
    <div className="relative overflow-x-auto" tabIndex={0} role="region" aria-label={bi("Quality checks G1 to G8, scrollable", "فحوصات الجودة من G1 إلى G8، قابلة للتمرير")}>
      <table className="w-full min-w-[720px] text-dense">
        <caption className="sr-only">{bi("Quality checks G1 to G8 with their result on the articles", "فحوصات الجودة من G1 إلى G8 ونتيجتها على المقالات")}</caption>
        <thead>
          <tr className="border-b border-border text-start text-[12px] text-muted-foreground">
            <th scope="col" className="w-[30%] py-2 pe-4 text-start font-medium">{bi("Check", "الفحص")}</th>
            <th scope="col" className="py-2 pe-4 text-start font-medium">{bi("What it looks at", "ما الذي يفحصه")}</th>
            <th scope="col" className="w-[13%] py-2 pe-4 text-start font-medium">{bi("If it fails", "إذا فشل")}</th>
            <th scope="col" className="w-[19%] py-2 text-start font-medium">{bi("This run", "هذا التشغيل")}</th>
          </tr>
        </thead>
        <tbody>
          {guardrails.map((g) => {
            const role = ROLE[g.role];
            return (
              <tr key={g.id} className="border-b border-border/60 align-top last:border-0">
                <th scope="row" className="py-3 pe-4 text-start font-normal">
                  <span className="num me-2 inline-flex h-6 min-w-8 items-center justify-center rounded-md bg-surface-3 px-1.5 text-[12px] font-semibold text-foreground">{g.id}</span>
                  <span className="font-medium text-foreground">{bi(g.name, GUARDRAIL_AR[g.id]?.name ?? g.name)}</span>
                  <div className="mt-1 text-caption text-subtle">{g.appliesTo === "every" ? bi("Every article", "كل مقال") : g.appliesTo === "events" ? bi("Each news event", "كل حدث إخباري") : "—"}</div>
                </th>
                <td className="py-3 pe-4 text-text-2">
                  {bi(g.checks, GUARDRAIL_AR[g.id]?.checks ?? g.checks)}
                  {g.findings.length > 0 && (
                    <ul className="mt-2 grid gap-1">
                      {g.findings.map((f) => (
                        <li key={f.code} className="text-caption text-muted-foreground">
                          <span className={cn("num font-semibold", f.holds ? "text-neg" : "text-warn")}>{int(f.count)}</span> × <span className="font-medium text-foreground">{bi(f.label, FINDING_AR[f.code]?.label ?? f.label)}</span>
                          {f.holds && <span className="text-neg">{bi(" (held for review)", " (يُعلَّق للمراجعة)")}</span>}: {bi(f.meaning, FINDING_AR[f.code]?.meaning ?? f.meaning)}
                        </li>
                      ))}
                    </ul>
                  )}
                </td>
                <td className={cn("py-3 pe-4", role.cls)}>
                  <span className="inline-flex items-center gap-1.5">
                    <role.icon className="size-3.5" aria-hidden />
                    {role.label}
                  </span>
                </td>
                <td className="py-3">
                  <Outcome g={g} total={total} />
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

/** How sure Laya was: articles per band of its top probability. HTML bars, so the numbers are always visible. */
export function ConfidenceBars({ bins }: { bins: Guardrails["laya"]["confidence"] }) {
  const max = Math.max(1, ...bins.map((b) => b.count));
  const total = bins.reduce((s, b) => s + b.count, 0);
  return (
    <table className="w-full text-dense">
      <caption className="sr-only">{bi("Articles by the tone reading’s top probability", "المقالات حسب الاحتمال الأعلى في قراءة النبرة")}</caption>
      <thead>
        <tr className="text-start text-[12px] text-muted-foreground">
          <th scope="col" className="w-24 pb-2 text-start font-medium">{bi("Top probability", "الاحتمال الأعلى")}</th>
          <th scope="col" className="pb-2 font-medium">
            <span className="sr-only">{bi("Bar", "شريط")}</span>
          </th>
          <th scope="col" className="w-24 pb-2 text-end font-medium">{bi("Articles", "المقالات")}</th>
        </tr>
      </thead>
      <tbody>
        {bins.map((b) => (
          <tr key={b.from}>
            <th scope="row" className="num py-1 pe-3 text-start font-normal text-text-2">
              <span dir="ltr">{pct(b.from, 0)}–{pct(b.to, 0)}</span>
            </th>
            <td className="py-1">
              <div className="h-3 rounded-e-[4px] bg-[var(--series-news)]" style={{ width: `${Math.max(1, (b.count / max) * 100)}%` }} />
            </td>
            <td className="num py-1 text-end text-foreground">
              {int(b.count)} <span className="text-caption text-muted-foreground">{pct(b.count / total, 0)}</span>
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

const TONE_CLS = { positive: "bg-pos", neutral: "bg-[var(--series-bench)]", negative: "bg-neg" } as const;

export function CompanyQuality({ companies }: { companies: Guardrails["companies"] }) {
  return (
    <div className="relative overflow-x-auto" tabIndex={0} role="region" aria-label={bi("Quality-check results by company, scrollable", "نتائج فحص الجودة حسب الشركة، قابلة للتمرير")}>
      <table className="w-full min-w-[640px] text-dense">
        <caption className="sr-only">{bi("Articles, news tone mix and quality-check notes by company", "المقالات ومزيج النبرة وملاحظات فحص الجودة حسب الشركة")}</caption>
        <thead>
          <tr className="border-b border-border text-start text-[12px] text-muted-foreground">
            <th scope="col" className="py-2 pe-3 text-start font-medium">{bi("Company", "الشركة")}</th>
            <th scope="col" className="py-2 pe-3 text-end font-medium">{bi("Articles", "المقالات")}</th>
            <th scope="col" className="py-2 pe-3 text-start font-medium">{bi("Tone: positive · neutral · negative", "النبرة: إيجابي · محايد · سلبي")}</th>
            <th scope="col" className="py-2 pe-3 text-end font-medium">{bi("Passed", "اجتاز")}</th>
            <th scope="col" className="py-2 pe-3 text-end font-medium">{bi("Methods disagree", "الطرق مختلفة")}</th>
            <th scope="col" className="py-2 text-end font-medium">{bi("Timing notes", "ملاحظات التوقيت")}</th>
          </tr>
        </thead>
        <tbody>
          {companies.map((c) => (
            <tr key={c.ticker} className="border-b border-border/60 last:border-0">
              <th scope="row" className="py-2 pe-3 text-start font-normal">
                <Link href={`/news?company=${c.ticker}`} className="num font-semibold text-foreground hover:text-link">
                  {c.ticker}
                </Link>
                {c.nameEn && !(isAr() && c.nameAr) ? (
                  <span className="ms-2 text-caption text-muted-foreground">{c.nameEn}</span>
                ) : c.nameAr ? (
                  <span dir="rtl" lang="ar" className="ar ms-2 text-caption text-muted-foreground">
                    {c.nameAr}
                  </span>
                ) : null}
              </th>
              <td className="num py-2 pe-3 text-end text-foreground">{int(c.articles)}</td>
              <td className="py-2 pe-3">
                <div className="flex items-center gap-2" title={bi(`Positive ${c.positive}, neutral ${c.neutral}, negative ${c.negative}`, `إيجابي ${c.positive}، محايد ${c.neutral}، سلبي ${c.negative}`)}>
                  <div className="flex h-2 w-28 gap-[2px] overflow-hidden rounded-full" aria-hidden>
                    {(["positive", "neutral", "negative"] as const).map((t) => (
                      <span key={t} className={TONE_CLS[t]} style={{ width: `${(c[t] / c.articles) * 100}%` }} />
                    ))}
                  </div>
                  <span className="num text-caption text-muted-foreground" dir="ltr">
                    <span className="text-pos">+{c.positive}</span> · {c.neutral} · <span className="text-neg">−{c.negative}</span>
                  </span>
                </div>
              </td>
              <td className="num py-2 pe-3 text-end text-text-2">{pct(c.pass / c.articles, 0)}</td>
              <td className="num py-2 pe-3 text-end text-text-2">
                {int(c.methodsDisagree)} <span className="text-caption text-muted-foreground">{pct(c.methodsDisagree / c.articles, 0)}</span>
              </td>
              <td className="num py-2 text-end text-text-2">{c.timing ? int(c.timing) : "—"}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function MonthlyQuality({ monthly }: { monthly: Guardrails["monthly"] }) {
  const max = Math.max(1, ...monthly.map((m) => m.articles));
  return (
    <table className="w-full text-dense">
      <caption className="sr-only">{bi("Articles per month, split into Pass and Review", "المقالات في كل شهر، مقسمة إلى مقبول ويحتاج مراجعة")}</caption>
      <thead>
        <tr className="text-start text-[12px] text-muted-foreground">
          <th scope="col" className="w-24 pb-2 text-start font-medium">{bi("Month", "الشهر")}</th>
          <th scope="col" className="pb-2 font-medium">
            <span className="inline-flex items-center gap-3">
              <span className="inline-flex items-center gap-1"><span className="size-2.5 rounded-[2px] bg-pos" aria-hidden />{bi("Pass", "مقبول")}</span>
              <span className="inline-flex items-center gap-1"><span className="size-2.5 rounded-[2px] bg-warn/60" aria-hidden />{bi("Review", "يحتاج مراجعة")}</span>
            </span>
          </th>
          <th scope="col" className="w-16 pb-2 text-end font-medium">{bi("Articles", "المقالات")}</th>
          <th scope="col" className="w-16 pb-2 text-end font-medium">{bi("Pass", "مقبول")}</th>
        </tr>
      </thead>
      <tbody>
        {monthly.map((m) => (
          <tr key={m.month}>
            <th scope="row" className="py-1 pe-3 text-start font-normal text-text-2">{month(`${m.month}-01`)}</th>
            <td className="py-1">
              <div className="flex h-3 gap-[2px]" style={{ width: `${(m.articles / max) * 100}%` }} title={bi(`${m.pass} pass, ${m.review} review`, `${m.pass} مقبول، ${m.review} يحتاج مراجعة`)}>
                {m.pass > 0 && <span className="rounded-s-[4px] bg-pos" style={{ width: `${(m.pass / m.articles) * 100}%` }} />}
                {m.articles - m.pass > 0 && <span className="rounded-e-[4px] bg-warn/60" style={{ width: `${((m.articles - m.pass) / m.articles) * 100}%` }} />}
              </div>
            </td>
            <td className="num py-1 text-end text-foreground">{int(m.articles)}</td>
            <td className="num py-1 text-end text-muted-foreground">{pct(m.pass / m.articles, 0)}</td>
          </tr>
        ))}
      </tbody>
      <tfoot>
        <tr className="border-t border-border text-caption">
          <th scope="row" className="pt-2 text-start font-medium text-text-2">{bi("Total", "المجموع")}</th>
          <td />
          <td className="num pt-2 text-end font-medium text-foreground">{int(monthly.reduce((s, m) => s + m.articles, 0))}</td>
          <td className="num pt-2 text-end text-muted-foreground">{int(monthly.reduce((s, m) => s + m.pass, 0))}</td>
        </tr>
      </tfoot>
    </table>
  );
}

const METHOD_LABEL = byLocale<Record<string, string>>(
  { equal_weighted_mean: "Average of chunks", token_count_weighted_mean: "Weighted by length (used)", majority_vote: "Majority vote" },
  () => ({ equal_weighted_mean: "متوسط الأجزاء", token_count_weighted_mean: "موزون بالطول (المستخدَم)", majority_vote: "تصويت الأغلبية" }),
);

export function ExampleList({ examples, timing, info }: { examples: GuardrailExample[]; timing?: boolean; info?: Record<string, FlagInfo> }) {
  return (
    <ul className="divide-y divide-border/70">
      {examples.map((e) => (
        <li key={`${e.id}-${e.code}`} className="grid gap-1.5 py-3">
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-caption text-muted-foreground">
            <span className="num">{session(e.date)}</span>
            {e.tickers.map((t) => (
              <span key={t} className="num font-semibold text-text-2">
                {t}
              </span>
            ))}
            <span className="ms-auto inline-flex items-center gap-1.5">
              {bi("Tone", "النبرة")} <PolarityTag polarity={e.sentiment} />
            </span>
          </div>
          <a href={e.url} target="_blank" rel="noopener noreferrer" dir="rtl" lang="ar" className="ar text-right text-[15px] leading-7 text-foreground hover:text-link hover:underline">
            {e.title}
          </a>
          {timing ? (
            <div>
              <FlagChip code={e.code} info={info} />
            </div>
          ) : (
            <div className="flex flex-wrap gap-x-4 gap-y-1 text-caption text-muted-foreground">
              {Object.entries(e.methods).map(([m, label]) => (
                <span key={m} className="inline-flex items-center gap-1.5">
                  {METHOD_LABEL[m] ?? m}: <PolarityTag polarity={label} className="text-[11px]" />
                </span>
              ))}
            </div>
          )}
        </li>
      ))}
    </ul>
  );
}

/** Clock time in Cairo, e.g. "13:30", from an ISO timestamp with an offset. */
function cairoClock(iso: string) {
  return cairoTime(iso).split(/, |، /)[1] ?? iso;
}

const GROUP_LABEL = byLocale({ noEvent: "No event, unconfirmed", problem: "Problem found" }, () => ({ noEvent: "لا حدث، غير مؤكَّد", problem: "وُجدت مشكلة" }));
const FIXED_BY_AR: Record<string, string> = {
  "the LLM step (re-run with its generation metadata)": "خطوة الأحداث (تُعاد مع بيانات التوليد)",
  "the LLM extraction step": "خطوة استخراج الأحداث",
  "the news data step": "خطوة بيانات الأخبار",
};
// The data layer rewords the payload into plain English first ("the LLM step" → "the AI event step"), so both forms are keys.
for (const [k, v] of Object.entries(FIXED_BY_AR)) FIXED_BY_AR[plain(k)] = v;

/** Filters for the held list: by group and by reason. Plain links, so the list is filtered and paged on the server. */
export function HeldFilters({
  group,
  reason,
  groups,
  reasons,
  href,
}: {
  group: string;
  reason: string;
  groups: { value: string; label: string; count: number }[];
  reasons: { value: string; label: string; guardrail: string; count: number }[];
  href: (patch: Record<string, string>) => string;
}) {
  const chip = (on: boolean) =>
    cn("inline-flex h-7 items-center justify-center gap-1.5 rounded-md border px-2 text-[12px] transition-colors", on ? "border-primary/60 bg-surface-3 text-foreground" : "border-border text-text-2 hover:border-border-strong");
  return (
    <div className="grid gap-3">
      <nav aria-label={bi("Held articles by group", "المقالات المعلَّقة حسب المجموعة")} className="flex flex-wrap gap-1.5">
        {groups.map((g) => (
          <Link key={g.value || "all"} href={href({ group: g.value, reason: "", page: "" })} scroll={false} aria-current={group === g.value ? "true" : undefined} className={chip(group === g.value)}>
            {g.label} <span className="num text-subtle">{int(g.count)}</span>
          </Link>
        ))}
      </nav>
      <nav aria-label={bi("Held articles by reason", "المقالات المعلَّقة حسب السبب")} className="flex flex-wrap items-center gap-1.5">
        <span className="text-caption text-muted-foreground">{bi("Reason:", "السبب:")}</span>
        <Link href={href({ reason: "", page: "" })} scroll={false} aria-current={!reason ? "true" : undefined} className={chip(!reason)}>
          {bi("Any", "أي سبب")}
        </Link>
        {reasons.map((r) => (
          <Link key={r.value} href={href({ reason: r.value, page: "" })} scroll={false} aria-current={reason === r.value ? "true" : undefined} className={chip(reason === r.value)}>
            <span className="num text-subtle">{r.guardrail}</span>
            {r.label} <span className="num text-subtle">{int(r.count)}</span>
          </Link>
        ))}
      </nav>
    </div>
  );
}

/** The articles the layer held back: why (each reason), and which step fixes them. */
export function HeldList({ held, info }: { held: GuardrailHeld[]; info?: Record<string, FlagInfo> }) {
  if (!held.length) return <p className="py-3 text-dense text-muted-foreground">{bi("No held article matches these filters.", "لا يوجد مقال معلَّق يطابق هذه التصفية.")}</p>;
  return (
    <ul className="divide-y divide-border/70">
      {held.map((h) => (
        <li key={h.id} className="grid gap-1.5 py-3">
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-caption text-muted-foreground">
            {h.reviewGroup && <span className="font-medium text-warn">{GROUP_LABEL[h.reviewGroup]}</span>}
            <span className="num">
              {bi("Published ", "نُشر ")}{cairoTime(h.publishedAt)}
              {h.sessionClose ? <> · {bi("trading closed ", "أُغلق التداول ")}{cairoClock(h.sessionClose)}</> : null}
            </span>
            <span className="num">{bi("Counts for ", "يُحتسب ليوم ")}{session(h.date)}</span>
            {h.tickers.map((t) => (
              <span key={t} className="num font-semibold text-text-2">
                {t}
              </span>
            ))}
            <span className="ms-auto inline-flex items-center gap-1.5">
              {bi("Tone", "النبرة")} <PolarityTag polarity={h.sentiment} />
            </span>
          </div>
          <a href={h.url} target="_blank" rel="noopener noreferrer" dir="rtl" lang="ar" className="ar text-right text-[15px] leading-7 text-foreground hover:text-link hover:underline">
            {h.title}
          </a>
          <div className="flex flex-wrap items-center gap-1.5">
            {h.codes.map((c) => (
              <FlagChip key={c} code={c} info={info} />
            ))}
            {h.fixedBy && (
              <span className="ms-auto inline-flex items-center gap-1 text-caption text-muted-foreground">
                <Wrench className="size-3.5" aria-hidden /> {bi(`Fixed by ${h.fixedBy.replace(/^The /, "the ")}`, `تُصلحه ${FIXED_BY_AR[h.fixedBy] ?? h.fixedBy}`)}
              </span>
            )}
          </div>
          {h.codes.length > 0 && info && (
            <ul className="grid gap-0.5 text-caption text-muted-foreground">
              {h.codes.map((c) => (info[c]?.meaning ? <li key={c}>{info[c].meaning}</li> : null))}
            </ul>
          )}
        </li>
      ))}
    </ul>
  );
}
