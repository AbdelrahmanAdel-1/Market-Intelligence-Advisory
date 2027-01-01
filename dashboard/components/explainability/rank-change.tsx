import { ArrowDown, ArrowRight, ArrowUp, Equal, MoveHorizontal } from "lucide-react";
import { DatePicker } from "@/components/context/date-picker";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { RiskUnavailable } from "@/components/risk-ranking/unavailable";
import { getRankChange } from "@/lib/data";
import type { ExplainedModel, RankChange as Change } from "@/lib/data";
import { DASH, date as fmtDate, int, num, pct } from "@/lib/format";
import { MODELS } from "@/lib/models";
import { cn } from "@/lib/utils";

const RAISES = "var(--div-neg)";
const LOWERS = "var(--div-pos)";
/** Score units ×100, as everywhere on this page. */
const pts = (v: number) => num(v * 100, 1, true);
const places = (n: number) => `${n} place${Math.abs(n) === 1 ? "" : "s"}`;

type Part = Change["parts"][number];
type Row = { key: string; label: string; note: string; value: number; tag: "price" | "news" | "refit" };

const plain = (unit: string, v: number | null) => {
  if (v == null) return DASH;
  if (unit === "egp") return v >= 1e6 ? `EGP ${num(v / 1e6, 1)}m` : `EGP ${num(v / 1e3, 0)}k`;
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
          <h2 id="change-title" className="text-title-lg font-semibold text-foreground">Why did the rank change?</h2>
          <p className="mt-1 text-dense text-text-2">
            {ticker} under {m.name}, on two prediction days. The score is exact arithmetic, so the parts below add up to the change.
          </p>
        </div>
        {fromDates.length > 0 && from && (
          <div className="grid gap-1">
            <span className="text-caption text-muted-foreground">Compare with{defaultFrom ? " (5 prediction days earlier)" : ""}</span>
            <DatePicker path="/explainability" query={query} dates={fromDates} current={from} label="Compare with" param="from" hash="#change" />
          </div>
        )}
      </div>
      {fromMoved && from && (
        <p role="status" className="mt-3 flex items-start gap-2 rounded-md border border-border bg-surface-2 px-3 py-2 text-dense text-text-2">
          <MoveHorizontal className="mt-0.5 size-4 shrink-0 text-accent-ink" aria-hidden />
          <span>
            Model {m.letter} has no earlier prediction on {fmtDate(fromMoved)}, so the nearest earlier prediction day, <span className="font-semibold text-foreground">{fmtDate(from)}</span>, is used.
          </span>
        </p>
      )}
      <div className="mt-5">{body}</div>
    </section>
  );

  if (!from) {
    return shell(
      <p className="text-body text-text-2">
        {fmtDate(to)} is the first prediction day of model {m.letter}, so there is no earlier day to compare with. Choose a later prediction date above.
      </p>,
    );
  }
  const result = await getRankChange(model, ticker, from, to);
  if (!result.ok) return shell(<RiskUnavailable problem={result.problem} />);
  const c = result.data;
  const label = new Map(groups.map((g) => [g.id, g.label]));

  // Waterfall rows: changed inputs per factor (price first, then news), then the refit parts.
  const order = [...new Set(c.parts.map((p) => p.group))].sort((a, b) => Number(isNews(c, a)) - Number(isNews(c, b)));
  const rows: Row[] = order.map((g) => {
    const ps = c.parts.filter((p) => p.group === g);
    const kind = ps[0]?.kind ?? "price";
    return { key: g, label: label.get(g) ?? g, note: kind === "news" ? "News input changed" : "Price input changed", value: ps.reduce((s, p) => s + p.inputPart, 0), tag: kind };
  });
  if (c.refitted) {
    rows.push({ key: "weights", label: "New weights", note: "Model refitted", value: c.weightTotal, tag: "refit" });
    rows.push({ key: "intercept", label: "New intercept", note: "Model refitted", value: c.interceptPart, tag: "refit" });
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
          <h3 className="text-body font-semibold text-foreground">In plain words</h3>
          <ul className="mt-2 grid gap-1.5 text-dense text-text-2">
            {c.summary.map((s) => (
              <li key={s} className="flex gap-2"><span aria-hidden className="mt-2 size-1 shrink-0 rounded-full bg-muted-foreground" />{s}</li>
            ))}
          </ul>
          <p className="mt-2 text-caption text-muted-foreground">Written by fixed rules from the numbers on this page, not by an AI model.</p>
        </div>
      </div>

      <details className="group min-w-0 rounded-md border border-border">
        <summary className="cursor-pointer list-none px-4 py-3 text-body font-medium text-foreground marker:hidden focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring">
          <span className="inline-flex items-center gap-2"><ArrowRight className="size-4 transition-transform group-open:rotate-90 motion-reduce:transition-none" aria-hidden />Every input, exactly</span>
        </summary>
        <PartsTable c={c} label={label} />
      </details>
    </div>,
  );
}

const isNews = (c: Change, group: string) => c.parts.some((p) => p.group === group && p.kind === "news");

function RankStory({ c, moved }: { c: Change; moved: number }) {
  const Icon = moved > 0 ? ArrowUp : moved < 0 ? ArrowDown : Equal;
  const word = moved === 0 ? "Same place" : `${moved > 0 ? "Up" : "Down"} ${places(Math.abs(moved))}`;
  return (
    <div className="flex flex-col justify-between gap-4 rounded-md bg-surface-2 p-4">
      <div>
        <p className="text-caption text-muted-foreground">Place among {c.companies} companies (1 = largest expected moves)</p>
        <div className="mt-2 flex items-center gap-3">
          <Place n={c.before.rank} day={c.before.date} />
          <ArrowRight className="size-5 shrink-0 text-muted-foreground" aria-hidden />
          <Place n={c.after.rank} day={c.after.date} />
        </div>
        <p className="mt-3 inline-flex items-center gap-1.5 text-body font-semibold text-foreground">
          <Icon className="size-4" aria-hidden />{word}
        </p>
      </div>
      <dl className="grid grid-cols-2 gap-3 border-t border-border pt-3 text-dense">
        <div>
          <dt className="text-caption text-muted-foreground">Score change</dt>
          <dd className="num font-semibold text-foreground">{pts(c.scoreChange)} points</dd>
        </div>
        <div>
          <dt className="text-caption text-muted-foreground">Model refitted?</dt>
          <dd className="text-foreground">
            {c.refitted ? (
              <Tooltip>
                <TooltipTrigger className="cursor-help underline decoration-dotted underline-offset-4">Yes</TooltipTrigger>
                <TooltipContent>
                  Trained on data up to {fmtDate(c.before.trainedThrough)} ({c.before.trainDays} days), then up to {fmtDate(c.after.trainedThrough)} ({c.after.trainDays} days). The walk-forward refits the model as new outcomes become known.
                </TooltipContent>
              </Tooltip>
            ) : "No, same fit"}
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
        <span aria-hidden className="absolute inset-y-0 w-0.5 rounded-full bg-foreground" style={{ left: x(v) }} />
      </span>
      <span className="num text-right text-dense font-semibold text-foreground">{num(v * 100, 1)}</span>
    </li>
  );
  return (
    <div>
      <h3 className="text-body font-semibold text-foreground">What raised and lowered the score</h3>
      <p className="mt-0.5 text-caption text-muted-foreground">Points; each bar starts where the previous one ended.</p>
      <ul className="mt-3 grid gap-2" aria-label="Score change, part by part">
        {total("Score before", c.before.score, c.before.date)}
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
                <span aria-hidden className="absolute inset-y-0 left-0 right-0 border-y border-dashed border-border" />
                <span
                  aria-hidden
                  className={cn("absolute inset-y-[3px] min-w-[2px] rounded-[3px]", s.tag === "refit" && "bg-[repeating-linear-gradient(135deg,transparent_0_3px,rgb(255_255_255/0.35)_3px_5px)]")}
                  style={{ left: x(left), width: `${(width / span) * 100}%`, backgroundColor: up ? RAISES : LOWERS }}
                />
              </span>
              <span className="num inline-flex items-center justify-end gap-1 text-right text-dense text-foreground">
                {Math.abs(s.value) >= 0.0005 && (up ? <ArrowUp className="size-3.5" aria-label="raised" /> : <ArrowDown className="size-3.5" aria-label="lowered" />)}
                {pts(s.value)}
              </span>
            </li>
          );
        })}
        {total("Score after", c.after.score, c.after.date)}
      </ul>
      <p className="mt-3 flex flex-wrap gap-x-4 gap-y-1 text-caption text-muted-foreground">
        <span className="inline-flex items-center gap-1.5"><span aria-hidden className="size-2.5 rounded-sm" style={{ background: RAISES }} />Raised the score</span>
        <span className="inline-flex items-center gap-1.5"><span aria-hidden className="size-2.5 rounded-sm" style={{ background: LOWERS }} />Lowered the score</span>
        {c.refitted && <span className="inline-flex items-center gap-1.5"><span aria-hidden className="size-2.5 rounded-sm bg-[repeating-linear-gradient(135deg,var(--muted-foreground)_0_2px,transparent_2px_4px)]" />Striped: from the refit</span>}
      </p>
    </div>
  );
}

function RankSplit({ c }: { c: Change }) {
  const { rank } = c;
  const lead =
    rank.mainly === "others"
      ? "The rank moved mainly because other companies' scores changed."
      : rank.mainly === "own"
        ? "The rank moved mainly because of its own score."
        : rank.mainly === "both"
          ? "Its own score and the other companies' scores moved the rank by about the same amount."
          : "The rank did not move.";
  const step = (title: string, n: number, note: string) => (
    <li className="grid grid-cols-[2.25rem_1fr] items-baseline gap-2">
      <span className="num text-lead font-semibold text-foreground">{n}</span>
      <span className="text-dense text-text-2"><span className="font-medium text-foreground">{title}</span> {note}</span>
    </li>
  );
  const signed = (n: number) => (n === 0 ? "no change" : `${n > 0 ? "up" : "down"} ${places(Math.abs(n))}`);
  return (
    <div>
      <h3 className="text-body font-semibold text-foreground">Its own score, or the others?</h3>
      <p className="mt-0.5 text-dense text-text-2">{lead}</p>
      <ol className="mt-3 grid gap-2 border-l-2 border-border pl-3">
        {step(`Place on ${fmtDate(c.before.date)}`, rank.before, "")}
        {step("With its new score against the others' earlier scores", rank.counterfactual, `(its own score: ${signed(rank.own)})`)}
        {step(`Place on ${fmtDate(c.after.date)}`, rank.after, `(the others' changes: ${signed(rank.others)})`)}
      </ol>
    </div>
  );
}

function PartsTable({ c, label }: { c: Change; label: Map<string, string> }) {
  const th = "px-3 py-2 text-left text-caption font-medium whitespace-nowrap text-muted-foreground";
  const td = "px-3 py-2 num text-right whitespace-nowrap";
  const d1 = fmtDate(c.before.date);
  const d2 = fmtDate(c.after.date);
  const sum = c.inputTotal + c.weightTotal + c.interceptPart;
  const value = (p: Part, side: "From" | "To") => {
    const v = side === "From" ? p.valueFrom : p.valueTo;
    const place = side === "From" ? p.placeFrom : p.placeTo;
    return v == null ? DASH : `${plain(p.unit, v)}${place ? ` (${place} of ${c.companies})` : ""}`;
  };
  return (
    <div className="border-t border-border">
      <div className="overflow-x-auto" tabIndex={0} role="region" aria-label="Every input and weight on both days">
        <table className="w-full min-w-[1080px] border-collapse text-dense">
          <caption className="sr-only">{`Every input of ${c.ticker} on ${d1} and ${d2}, the model weights and each part of the score change`}</caption>
          <thead className="border-b border-border">
            <tr>
              <th scope="col" className={th}>Measure</th>
              <th scope="col" className={th}>Factor</th>
              <th scope="col" className={`${th} text-right`}>Value {d1}</th>
              <th scope="col" className={`${th} text-right`}>Value {d2}</th>
              <th scope="col" className={`${th} text-right`}>Model input {d1} → {d2}</th>
              <th scope="col" className={`${th} text-right`}>Weight {d1} → {d2}</th>
              <th scope="col" className={`${th} text-right`}>From the input</th>
              <th scope="col" className={`${th} text-right`}>From the weight</th>
              <th scope="col" className={`${th} text-right`}>Total</th>
            </tr>
          </thead>
          <tbody>
            {c.parts.map((p) => (
              <tr key={p.feature} className="border-b border-border last:border-0">
                <th scope="row" className="min-w-[11rem] px-3 py-2 text-left font-medium text-foreground">{p.label}</th>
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
              <th scope="row" colSpan={6} className="px-3 py-2 text-left font-medium text-foreground">Inputs and weights</th>
              <td className={td}>{pts(c.inputTotal)}</td>
              <td className={td}>{pts(c.weightTotal)}</td>
              <td className={cn(td, "font-semibold")}>{pts(c.inputTotal + c.weightTotal)}</td>
            </tr>
            <tr>
              <th scope="row" colSpan={8} className="px-3 py-2 text-left font-medium text-foreground">Intercept {num(c.before.intercept * 100, 2)} → {num(c.after.intercept * 100, 2)}</th>
              <td className={cn(td, "font-semibold")}>{pts(c.interceptPart)}</td>
            </tr>
            <tr>
              <th scope="row" colSpan={8} className="px-3 py-2 text-left font-semibold text-foreground">Score change ({num(c.before.score * 100, 2)} → {num(c.after.score * 100, 2)})</th>
              <td className={cn(td, "font-semibold text-foreground")}>{pts(c.scoreChange)}</td>
            </tr>
          </tfoot>
        </table>
      </div>
      <p className="px-4 py-3 text-caption text-muted-foreground">
        Points: the score ×100; weights are also shown ×100. Model input: a price measure enters as the company&rsquo;s place among the {c.companies} that day (−0.5 lowest to +0.5 highest); a news measure is scaled by its spread in the training data and capped at ±3. From the input = earlier weight × change in input; from the weight = change in weight × later input. The parts sum to {pts(sum)} points against a score change of {pts(c.scoreChange)} (difference {c.residual === 0 ? "0" : c.residual.toExponential(1)}, rounding only).
      </p>
    </div>
  );
}
