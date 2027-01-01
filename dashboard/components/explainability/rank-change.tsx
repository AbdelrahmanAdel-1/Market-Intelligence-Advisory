import { ArrowDown, ArrowRight, ArrowUp, Equal, MoveHorizontal } from "lucide-react";
import { DatePicker } from "@/components/context/date-picker";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { RiskUnavailable } from "@/components/risk-ranking/unavailable";
import { getRankChange } from "@/lib/data";
import type { ExplainedModel, RankChange as Change } from "@/lib/data";
import { DASH, date as fmtDate, int, num, pct } from "@/lib/format";
import { MODELS } from "@/lib/models";
import { bi } from "@/lib/bi";
import { currentLocale } from "@/lib/locale";
import { rankSummary } from "@/lib/rank-summary";
import { FEATURE_AR, GROUP_AR, tradingDays } from "@/i18n/data-ar";
import { cn } from "@/lib/utils";

const RAISES = "var(--div-neg)";
const LOWERS = "var(--div-pos)";
/** Score units ×100, as everywhere on this page. */
const pts = (v: number) => num(v * 100, 1, true);
const places = (n: number) =>
  bi(`${n} place${Math.abs(n) === 1 ? "" : "s"}`, n === 1 ? "مركزًا واحدًا" : n === 2 ? "مركزين" : n >= 3 && n <= 10 ? `${n} مراكز` : `${n} مركزًا`);
const partLabel = (p: Part) => bi(p.label, FEATURE_AR[p.feature] ?? p.label);

type Part = Change["parts"][number];
type Row = { key: string; label: string; note: string; value: number; tag: "price" | "news" | "refit" };

const plain = (unit: string, v: number | null) => {
  if (v == null) return DASH;
  if (unit === "egp") return v >= 1e6 ? bi(`EGP ${num(v / 1e6, 1)}m`, `${num(v / 1e6, 1)} مليون جنيه`) : bi(`EGP ${num(v / 1e3, 0)}k`, `${num(v / 1e3, 0)} ألف جنيه`);
  if (unit === "count") return int(v);
  if (unit === "num") return num(v, 2, true);
  return pct(v);
};

/**
 * "Why did the rank change?": one company on two prediction days, for any of the four models. Ridge is linear,
 * so the score change splits exactly into changed inputs, changed weights and a changed intercept (the last two
 * only when the model was refitted between the days). The rank also depends on the other companies, so that part
 * is shown separately. Every number comes from /v1/models/{model}/change.
 */
export async function RankChange({ model, ticker, to, from, fromDates, fromMoved, defaultFrom, query, groups }: {
  model: ExplainedModel;
  ticker: string;
  to: string;
  from: string | null;
  /** Valid "compare with" days: this model's prediction days before `to`. */
  fromDates: string[];
  fromMoved: string | null;
  defaultFrom: boolean;
  /** Current URL query without `from`, for the "compare with" picker. */
  query: string;
  groups: { id: string; label: string }[];
}) {
  const m = MODELS[model];
  const shell = (body: React.ReactNode) => (
    <section id="change" aria-labelledby="change-title" className="col-span-12 min-w-0 scroll-mt-20 rounded-lg border border-border bg-surface-1 p-4 main-sm:p-5 main-md:p-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div className="max-w-[60ch]">
          <h2 id="change-title" className="text-title-lg font-semibold text-foreground">{bi("Why did the rank change?", "لماذا تغيّر المركز؟")}</h2>
          <p className="mt-1 text-dense text-text-2">
            {bi(
              `${ticker} under ${m.name}, on two prediction days. The score is exact arithmetic, so the parts below add up to the change.`,
              `${ticker} في النموذج ${m.letter}، في يومي توقع. الدرجة حساب دقيق، لذا تجمع الأجزاء أدناه التغيّر كله.`,
            )}
          </p>
        </div>
        {fromDates.length > 0 && from && (
          <div className="grid gap-1">
            <span className="text-caption text-muted-foreground">{bi("Compare with", "قارن مع")}{defaultFrom ? bi(" (5 prediction days earlier)", " (قبل 5 أيام توقع)") : ""}</span>
            <DatePicker path="/explainability" query={query} dates={fromDates} current={from} label={bi("Compare with", "قارن مع")} param="from" hash="#change" />
          </div>
        )}
      </div>
      {fromMoved && from && (
        <p role="status" className="mt-3 flex items-start gap-2 rounded-md border border-border bg-surface-2 px-3 py-2 text-dense text-text-2">
          <MoveHorizontal className="mt-0.5 size-4 shrink-0 text-accent-ink" aria-hidden />
          <span>
            {bi(`Model ${m.letter} has no earlier prediction on ${fmtDate(fromMoved)}, so the nearest earlier prediction day, `, `لا يوجد توقع سابق للنموذج ${m.letter} يوم ${fmtDate(fromMoved)}، لذا يُستخدم أقرب يوم توقع سابق، `)}<span className="font-semibold text-foreground">{fmtDate(from)}</span>{bi(", is used.", ".")}
          </span>
        </p>
      )}
      <div className="mt-5">{body}</div>
    </section>
  );

  if (!from) {
    return shell(
      <p className="text-body text-text-2">
        {bi(
          `${fmtDate(to)} is the first prediction day of model ${m.letter}, so there is no earlier day to compare with. Choose a later prediction date above.`,
          `يوم ${fmtDate(to)} هو أول يوم توقع للنموذج ${m.letter}، لذا لا يوجد يوم سابق للمقارنة. اختر تاريخ توقع لاحقًا في الأعلى.`,
        )}
      </p>,
    );
  }
  const result = await getRankChange(model, ticker, from, to);
  if (!result.ok) return shell(<RiskUnavailable problem={result.problem} />);
  const c = result.data;
  const label = new Map(groups.map((g) => [g.id, bi(g.label, GROUP_AR[g.id] ?? g.label)]));
  const summary = currentLocale() === "ar" ? rankSummary(c, m.letter, "ar") : c.summary;

  // Waterfall rows: changed inputs per factor (price first, then news), then the refit parts.
  const order = [...new Set(c.parts.map((p) => p.group))].sort((a, b) => Number(isNews(c, a)) - Number(isNews(c, b)));
  const rows: Row[] = order.map((g) => {
    const ps = c.parts.filter((p) => p.group === g);
    const kind = ps[0]?.kind ?? "price";
    return { key: g, label: label.get(g) ?? g, note: kind === "news" ? bi("News input changed", "تغيّر مُدخل الأخبار") : bi("Price input changed", "تغيّر مُدخل السعر"), value: ps.reduce((s, p) => s + p.inputPart, 0), tag: kind };
  });
  if (c.refitted) {
    rows.push({ key: "weights", label: bi("New weights", "أوزان جديدة"), note: bi("Model refitted", "أُعيد تدريب النموذج"), value: c.weightTotal, tag: "refit" });
    rows.push({ key: "intercept", label: bi("New intercept", "ثابت جديد"), note: bi("Model refitted", "أُعيد تدريب النموذج"), value: c.interceptPart, tag: "refit" });
  }
  const moved = c.rank.before - c.rank.after;

  return shell(
    <div className="grid min-w-0 gap-6">
      <div className="grid min-w-0 gap-5 main-lg:grid-cols-[minmax(0,5fr)_minmax(0,7fr)] main-lg:items-start">
        <RankStory c={c} moved={moved} />
        <Waterfall c={c} rows={rows} />
      </div>

      <div className="grid min-w-0 gap-5 main-lg:grid-cols-2">
        <RankSplit c={c} />
        <div>
          <h3 className="text-body font-semibold text-foreground">{bi("In plain words", "بكلمات بسيطة")}</h3>
          <ul className="mt-2 grid gap-1.5 text-dense text-text-2">
            {summary.map((s) => (
              <li key={s} className="flex gap-2"><span aria-hidden className="mt-2 size-1 shrink-0 rounded-full bg-muted-foreground" />{s}</li>
            ))}
          </ul>
          <p className="mt-2 text-caption text-muted-foreground">{bi("Written by fixed rules from the numbers on this page, not by an AI model.", "مكتوبة بقواعد ثابتة من أرقام هذه الصفحة، لا بنموذج ذكاء اصطناعي.")}</p>
        </div>
      </div>

      <details className="group min-w-0 rounded-md border border-border">
        <summary className="cursor-pointer list-none px-4 py-3 text-body font-medium text-foreground marker:hidden focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring">
          <span className="inline-flex items-center gap-2"><ArrowRight className="size-4 transition-transform group-open:rotate-90 motion-reduce:transition-none rtl:-scale-x-100 rtl:group-open:-rotate-90" aria-hidden />{bi("Every input, exactly", "كل المدخلات بدقة")}</span>
        </summary>
        <PartsTable c={c} label={label} />
      </details>
    </div>,
  );
}

const isNews = (c: Change, group: string) => c.parts.some((p) => p.group === group && p.kind === "news");

function RankStory({ c, moved }: { c: Change; moved: number }) {
  const Icon = moved > 0 ? ArrowUp : moved < 0 ? ArrowDown : Equal;
  const word = moved === 0 ? bi("Same place", "المركز نفسه") : `${moved > 0 ? bi("Up", "صعود") : bi("Down", "هبوط")} ${places(Math.abs(moved))}`;
  return (
    <div className="flex flex-col justify-between gap-4 rounded-md bg-surface-2 p-4">
      <div>
        <p className="text-caption text-muted-foreground">{bi(`Place among ${c.companies} companies (1 = largest expected moves)`, `المركز بين ${c.companies} شركة (1 = أكبر تحركات متوقعة)`)}</p>
        <div className="mt-2 flex items-center gap-3">
          <Place n={c.before.rank} day={c.before.date} />
          <ArrowRight className="size-5 shrink-0 text-muted-foreground rtl:-scale-x-100" aria-hidden />
          <Place n={c.after.rank} day={c.after.date} />
        </div>
        <p className="mt-3 inline-flex items-center gap-1.5 text-body font-semibold text-foreground">
          <Icon className="size-4" aria-hidden />{word}
        </p>
      </div>
      <dl className="grid grid-cols-2 gap-3 border-t border-border pt-3 text-dense">
        <div>
          <dt className="text-caption text-muted-foreground">{bi("Score change", "تغيّر الدرجة")}</dt>
          <dd className="num font-semibold text-foreground">{pts(c.scoreChange)} {bi("points", "نقطة")}</dd>
        </div>
        <div>
          <dt className="text-caption text-muted-foreground">{bi("Model refitted?", "هل أُعيد التدريب؟")}</dt>
          <dd className="text-foreground">
            {c.refitted ? (
              <Tooltip>
                <TooltipTrigger className="cursor-help underline decoration-dotted underline-offset-4">{bi("Yes", "نعم")}</TooltipTrigger>
                <TooltipContent>
                  {bi(
                    `Trained on data up to ${fmtDate(c.before.trainedThrough)} (${c.before.trainDays} days), then up to ${fmtDate(c.after.trainedThrough)} (${c.after.trainDays} days). The walk-forward refits the model as new outcomes become known.`,
                    `دُرّب على بيانات حتى ${fmtDate(c.before.trainedThrough)} (${tradingDays(c.before.trainDays)})، ثم حتى ${fmtDate(c.after.trainedThrough)} (${tradingDays(c.after.trainDays)}). يعيد الاختبار المتدرّج عبر الزمن تدريب النموذج كلما عُرفت نتائج جديدة.`,
                  )}
                </TooltipContent>
              </Tooltip>
            ) : bi("No, same fit", "لا، التدريب نفسه")}
          </dd>
        </div>
      </dl>
    </div>
  );
}

function Place({ n, day }: { n: number; day: string }) {
  return (
    <div>
      <p className="num text-verdict font-semibold text-foreground">{n}</p>
      <p className="mt-1 text-caption text-muted-foreground">{fmtDate(day)}</p>
    </div>
  );
}

/** Horizontal waterfall: from the earlier score, each part moves the running total, ending at the later score. */
function Waterfall({ c, rows }: { c: Change; rows: Row[] }) {
  const steps = rows.reduce<(Row & { start: number; end: number })[]>((acc, r) => {
    const start = acc.length ? acc[acc.length - 1].end : c.before.score;
    return [...acc, { ...r, start, end: start + r.value }];
  }, []);
  const all = [c.before.score, c.after.score, ...steps.flatMap((s) => [s.start, s.end])];
  const lo = Math.min(...all);
  const hi = Math.max(...all);
  const span = hi - lo || 1;
  const x = (v: number) => `${((v - lo) / span) * 100}%`;
  const line = "grid grid-cols-[minmax(0,11rem)_minmax(60px,1fr)_4.5rem] items-center gap-3";
  const total = (label: string, v: number, day: string) => (
    <li className={line}>
      <span className="text-dense font-semibold text-foreground">{label}<span className="block text-caption font-normal text-muted-foreground">{fmtDate(day)}</span></span>
      <span className="relative h-5">
        <span aria-hidden className="absolute inset-y-0 w-0.5 rounded-full bg-foreground" style={{ insetInlineStart: x(v) }} />
      </span>
      <span className="num text-end text-dense font-semibold text-foreground">{num(v * 100, 1)}</span>
    </li>
  );
  return (
    <div>
      <h3 className="text-body font-semibold text-foreground">{bi("What raised and lowered the score", "ما الذي رفع الدرجة وما الذي خفضها")}</h3>
      <p className="mt-0.5 text-caption text-muted-foreground">{bi("Points; each bar starts where the previous one ended.", "بالنقاط؛ يبدأ كل شريط حيث انتهى الشريط السابق.")}</p>
      <ul className="mt-3 grid gap-2" aria-label={bi("Score change, part by part", "تغيّر الدرجة جزءًا جزءًا")}>
        {total(bi("Score before", "الدرجة قبل"), c.before.score, c.before.date)}
        {steps.map((s) => {
          const up = s.value >= 0;
          const left = Math.min(s.start, s.end);
          const width = Math.abs(s.end - s.start);
          return (
            <li key={s.key} className={line}>
              <span className="min-w-0 text-dense text-foreground">
                <span className="block">{s.label}</span>
                <span className="block text-caption text-muted-foreground">{s.note}</span>
              </span>
              <span className="relative h-5">
                <span aria-hidden className="absolute inset-y-0 inset-x-0 border-y border-dashed border-border" />
                <span
                  aria-hidden
                  className={cn("absolute inset-y-[3px] min-w-[2px] rounded-[3px]", s.tag === "refit" && "bg-[repeating-linear-gradient(135deg,transparent_0_3px,rgb(255_255_255/0.35)_3px_5px)]")}
                  style={{ insetInlineStart: x(left), width: `${(width / span) * 100}%`, backgroundColor: up ? RAISES : LOWERS }}
                />
              </span>
              <span className="num inline-flex items-center justify-end gap-1 text-end text-dense text-foreground">
                {Math.abs(s.value) >= 0.0005 && (up ? <ArrowUp className="size-3.5" aria-label={bi("raised", "رفعت")} /> : <ArrowDown className="size-3.5" aria-label={bi("lowered", "خفضت")} />)}
                {pts(s.value)}
              </span>
            </li>
          );
        })}
        {total(bi("Score after", "الدرجة بعد"), c.after.score, c.after.date)}
      </ul>
      <p className="mt-3 flex flex-wrap gap-x-4 gap-y-1 text-caption text-muted-foreground">
        <span className="inline-flex items-center gap-1.5"><span aria-hidden className="size-2.5 rounded-sm" style={{ background: RAISES }} />{bi("Raised the score", "رفع الدرجة")}</span>
        <span className="inline-flex items-center gap-1.5"><span aria-hidden className="size-2.5 rounded-sm" style={{ background: LOWERS }} />{bi("Lowered the score", "خفض الدرجة")}</span>
        {c.refitted && <span className="inline-flex items-center gap-1.5"><span aria-hidden className="size-2.5 rounded-sm bg-[repeating-linear-gradient(135deg,var(--muted-foreground)_0_2px,transparent_2px_4px)]" />{bi("Striped: from the refit", "المخطّط: من إعادة التدريب")}</span>}
      </p>
    </div>
  );
}

function RankSplit({ c }: { c: Change }) {
  const { rank } = c;
  const lead =
    rank.mainly === "others"
      ? bi("The rank moved mainly because other companies' scores changed.", "تحرّك المركز أساسًا لأن درجات الشركات الأخرى تغيّرت.")
      : rank.mainly === "own"
        ? bi("The rank moved mainly because of its own score.", "تحرّك المركز أساسًا بسبب درجتها هي.")
        : rank.mainly === "both"
          ? bi("Its own score and the other companies' scores moved the rank by about the same amount.", "حرّكت درجتها ودرجات الشركات الأخرى المركز بقدر متقارب.")
          : bi("The rank did not move.", "لم يتحرك المركز.");
  const step = (title: string, n: number, note: string) => (
    <li className="grid grid-cols-[2.25rem_1fr] items-baseline gap-2">
      <span className="num text-lead font-semibold text-foreground">{n}</span>
      <span className="text-dense text-text-2"><span className="font-medium text-foreground">{title}</span> {note}</span>
    </li>
  );
  const signed = (n: number) => (n === 0 ? bi("no change", "بلا تغيير") : `${n > 0 ? bi("up", "صعود") : bi("down", "هبوط")} ${places(Math.abs(n))}`);
  return (
    <div>
      <h3 className="text-body font-semibold text-foreground">{bi("Its own score, or the others?", "درجتها هي، أم درجات الآخرين؟")}</h3>
      <p className="mt-0.5 text-dense text-text-2">{lead}</p>
      <ol className="mt-3 grid gap-2 border-s-2 border-border ps-3">
        {step(bi(`Place on ${fmtDate(c.before.date)}`, `المركز يوم ${fmtDate(c.before.date)}`), rank.before, "")}
        {step(bi("With its new score against the others' earlier scores", "بدرجتها الجديدة مقابل درجات الآخرين السابقة"), rank.counterfactual, bi(`(its own score: ${signed(rank.own)})`, `(درجتها هي: ${signed(rank.own)})`))}
        {step(bi(`Place on ${fmtDate(c.after.date)}`, `المركز يوم ${fmtDate(c.after.date)}`), rank.after, bi(`(the others' changes: ${signed(rank.others)})`, `(تغيّرات الآخرين: ${signed(rank.others)})`))}
      </ol>
    </div>
  );
}

function PartsTable({ c, label }: { c: Change; label: Map<string, string> }) {
  const th = "px-3 py-2 text-start text-caption font-medium whitespace-nowrap text-muted-foreground";
  const td = "px-3 py-2 num text-end whitespace-nowrap";
  const d1 = fmtDate(c.before.date);
  const d2 = fmtDate(c.after.date);
  const sum = c.inputTotal + c.weightTotal + c.interceptPart;
  const residual = c.residual === 0 ? "0" : c.residual.toExponential(1);
  const value = (p: Part, side: "From" | "To") => {
    const v = side === "From" ? p.valueFrom : p.valueTo;
    const place = side === "From" ? p.placeFrom : p.placeTo;
    return v == null ? DASH : `${plain(p.unit, v)}${place ? bi(` (${place} of ${c.companies})`, ` (${place} من ${c.companies})`) : ""}`;
  };
  return (
    <div className="border-t border-border">
      <div className="overflow-x-auto" tabIndex={0} role="region" aria-label={bi("Every input and weight on both days", "كل المدخلات والأوزان في اليومين")}>
        <table className="w-full min-w-[1080px] border-collapse text-dense">
          <caption className="sr-only">{bi(`Every input of ${c.ticker} on ${d1} and ${d2}, the model weights and each part of the score change`, `كل مدخلات ${c.ticker} يومي ${d1} و${d2}، وأوزان النموذج وكل جزء من تغيّر الدرجة`)}</caption>
          <thead className="border-b border-border">
            <tr>
              <th scope="col" className={th}>{bi("Measure", "المقياس")}</th>
              <th scope="col" className={th}>{bi("Factor", "العامل")}</th>
              <th scope="col" className={`${th} text-end`}>{bi("Value", "القيمة")} {d1}</th>
              <th scope="col" className={`${th} text-end`}>{bi("Value", "القيمة")} {d2}</th>
              <th scope="col" className={`${th} text-end`}>{bi("Model input", "مُدخل النموذج")} {d1} → {d2}</th>
              <th scope="col" className={`${th} text-end`}>{bi("Weight", "الوزن")} {d1} → {d2}</th>
              <th scope="col" className={`${th} text-end`}>{bi("From the input", "من المُدخل")}</th>
              <th scope="col" className={`${th} text-end`}>{bi("From the weight", "من الوزن")}</th>
              <th scope="col" className={`${th} text-end`}>{bi("Total", "المجموع")}</th>
            </tr>
          </thead>
          <tbody>
            {c.parts.map((p) => (
              <tr key={p.feature} className="border-b border-border last:border-0">
                <th scope="row" className="min-w-[11rem] px-3 py-2 text-start font-medium text-foreground">{partLabel(p)}</th>
                <td className="px-3 py-2 whitespace-nowrap text-text-2">{label.get(p.group) ?? p.group}</td>
                <td className={td}>{value(p, "From")}</td>
                <td className={td}>{value(p, "To")}</td>
                <td className={td}>{num(p.inputFrom, 3)} → {num(p.inputTo, 3)}</td>
                <td className={td}>{num(p.weightFrom * 100, 2)} → {num(p.weightTo * 100, 2)}</td>
                <td className={td}>{pts(p.inputPart)}</td>
                <td className={td}>{pts(p.weightPart)}</td>
                <td className={cn(td, "font-semibold text-foreground")}>{pts(p.total)}</td>
              </tr>
            ))}
          </tbody>
          <tfoot className="border-t border-border-strong">
            <tr>
              <th scope="row" colSpan={6} className="px-3 py-2 text-start font-medium text-foreground">{bi("Inputs and weights", "المدخلات والأوزان")}</th>
              <td className={td}>{pts(c.inputTotal)}</td>
              <td className={td}>{pts(c.weightTotal)}</td>
              <td className={cn(td, "font-semibold")}>{pts(c.inputTotal + c.weightTotal)}</td>
            </tr>
            <tr>
              <th scope="row" colSpan={8} className="px-3 py-2 text-start font-medium text-foreground">{bi("Intercept", "الثابت")} {num(c.before.intercept * 100, 2)} → {num(c.after.intercept * 100, 2)}</th>
              <td className={cn(td, "font-semibold")}>{pts(c.interceptPart)}</td>
            </tr>
            <tr>
              <th scope="row" colSpan={8} className="px-3 py-2 text-start font-semibold text-foreground">{bi("Score change", "تغيّر الدرجة")} ({num(c.before.score * 100, 2)} → {num(c.after.score * 100, 2)})</th>
              <td className={cn(td, "font-semibold text-foreground")}>{pts(c.scoreChange)}</td>
            </tr>
          </tfoot>
        </table>
      </div>
      <p className="px-4 py-3 text-caption text-muted-foreground">
        {bi(
          `Points: the score ×100; weights are also shown ×100. Model input: a price measure enters as the company’s place among the ${c.companies} that day (−0.5 lowest to +0.5 highest); a news measure is scaled by its spread in the training data and capped at ±3. From the input = earlier weight × change in input; from the weight = change in weight × later input. The parts sum to ${pts(sum)} points against a score change of ${pts(c.scoreChange)} (difference ${residual}, rounding only).`,
          `النقاط: الدرجة ×100؛ والأوزان معروضة أيضًا ×100. مُدخل النموذج: يدخل مقياس السعر بمركز الشركة بين الشركات الـ${c.companies} ذلك اليوم (−0.5 للأدنى إلى +0.5 للأعلى)؛ ويُقاس مقياس الأخبار بانتشاره في بيانات التدريب ويُحدّ عند ±3. من المُدخل = الوزن السابق × تغيّر المُدخل؛ من الوزن = تغيّر الوزن × المُدخل اللاحق. مجموع الأجزاء ${pts(sum)} نقطة مقابل تغيّر في الدرجة قدره ${pts(c.scoreChange)} (الفرق ${residual}، من التقريب فقط).`,
        )}
      </p>
    </div>
  );
}
