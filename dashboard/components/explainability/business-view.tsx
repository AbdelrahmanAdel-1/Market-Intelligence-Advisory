import { ArrowDown, Banknote, CalendarRange, CircleCheck, CircleDot, CircleX, Clock, Target } from "lucide-react";
import { Panel } from "@/components/data/panel";
import { DayScore } from "@/components/models/day-score";
import { RiskLightTag } from "@/components/risk-ranking/risk-light";
import type { RiskDay, RiskExplanation, RiskLight, RiskScorecard } from "@/lib/data";
import { int, pct } from "@/lib/format";
import { fmtMetric, METRICS, metricUnit, type MetricId } from "@/lib/metrics";
import { UNSEEN_NOTE } from "@/lib/models";
import { cn } from "@/lib/utils";

/** The example position the money figures are worked out on. */
export const POSITION_EGP = 100_000;
const HORIZON = 20;
const money = (share: number) => `EGP ${int(share * POSITION_EGP)}`;

const USE: Record<RiskLight, string> = {
  red: "Desks typically watch names like this more closely: smaller position sizes, wider stop distances, more frequent review.",
  yellow: "A middle-of-the-pack name: usual position sizes and review routine.",
  green: "Among the calmest names that day. Calm is not safe: it can still fall, only usually by less.",
};

type DayRow = RiskDay["rows"][number];

/** One company in money terms: what a typical day and the next 20 sessions could mean, then what happened. */
export function BusinessView({ ticker, rank, total, light, row, provenance }: {
  ticker: string; rank: number; total: number; light: RiskLight; row: DayRow | undefined; provenance?: React.ComponentProps<typeof Panel>["provenance"];
}) {
  const daily = row?.dailyMove20 ?? null;
  const range = daily == null ? null : daily * Math.sqrt(HORIZON);
  const known = row?.actualRank != null;
  const off = known ? Math.abs(row!.actualRank! - rank) : null;
  const call = off == null ? null : off <= 2 ? "right" : off <= 4 ? "close" : "off";
  const CallIcon = call === "right" ? CircleCheck : call === "close" ? CircleDot : CircleX;

  return (
    <Panel
      id="business"
      className="col-span-12 scroll-mt-20"
      title={`${ticker} in business terms`}
      description={`What the ranking means for a position of EGP ${int(POSITION_EGP)} in ${ticker}, and what really happened next.`}
      provenance={provenance}
      footnote={`Worked out on an example position of EGP ${int(POSITION_EGP)}. Typical daily move: the standard deviation of daily price changes over the last 20 sessions. Likely range: the same scaled to ${HORIZON} sessions (√${HORIZON}); about two times in three the price ends inside it. Largest fall: the biggest drop from a peak within the ${HORIZON} sessions. This is not investment advice.`}
    >
      <div className="mb-4 flex flex-wrap items-center gap-x-3 gap-y-2">
        <RiskLightTag light={light} />
        <p className="text-dense text-text-2">Ranked <span className="font-semibold text-foreground">{rank} of {total}</span> for expected price swings. {USE[light]}</p>
      </div>
      <dl className="grid gap-3 main-sm:grid-cols-2 main-xl:grid-cols-4">
        <Fact icon={Banknote} label="Typical daily move" value={daily == null ? "—" : `±${pct(daily)}`}
          sub={daily == null ? "No recent prices" : <>about <span className="num font-medium text-foreground">{money(daily)}</span> up or down on a normal day</>} />
        <Fact icon={CalendarRange} label={`Likely range, next ${HORIZON} sessions`} value={range == null ? "—" : `±${pct(range)}`}
          sub={range == null ? "No recent prices" : <>about <span className="num font-medium text-foreground">{money(range)}</span> either way, two times in three</>} />
        <Fact icon={Target} label="Actual rank, 20 sessions later" value={known ? `${row!.actualRank} of ${total}` : "Not known yet"}
          sub={known ? (
            <span className="inline-flex items-center gap-1.5">
              <CallIcon className={cn("size-3.5", call === "off" ? "text-[var(--div-neg)]" : "text-muted-foreground")} aria-hidden />
              {call === "right" ? `The call was right: ${off === 0 ? "exact rank" : `${off} place${off === 1 ? "" : "s"} away`}` : call === "close" ? `The call was close: ${off} places away` : `The call was off by ${off} places`}
            </span>
          ) : <span className="inline-flex items-center gap-1.5"><Clock className="size-3.5" aria-hidden />Known {HORIZON} sessions after this day</span>} />
        <Fact icon={ArrowDown} label="Largest fall that followed" value={row?.largestFall == null ? "—" : pct(-row.largestFall)}
          sub={row?.largestFall == null ? `Known ${HORIZON} sessions after this day` : <>at worst <span className="num font-medium text-foreground">{money(row.largestFall)}</span> below its peak</>} />
      </dl>
    </Panel>
  );
}

function Fact({ icon: Icon, label, value, sub }: { icon: typeof Banknote; label: string; value: string; sub: React.ReactNode }) {
  return (
    <div className="rounded-md border border-border p-4">
      <dt className="flex items-center gap-1.5 text-caption text-muted-foreground"><Icon className="size-3.5" aria-hidden />{label}</dt>
      <dd className="num mt-1 text-[22px] font-semibold text-foreground">{value}</dd>
      <dd className="mt-0.5 text-caption text-muted-foreground">{sub}</dd>
    </div>
  );
}

/**
 * How right the whole day's ranking was, on the chosen metric, and the plainest check of all:
 * the companies flagged most volatile beside those that really moved most.
 */
export function RankingCheck({ ex, rows, scorecard, metric, modelLabel, provenance }: {
  ex: RiskExplanation; rows: DayRow[]; scorecard: RiskScorecard | null; metric: MetricId; modelLabel: string;
  provenance?: React.ComponentProps<typeof Panel>["provenance"];
}) {
  const m = METRICS[metric];
  const k = metric === "hits_5" || metric === "ndcg_5" ? 5 : 3;
  const actual = new Map(rows.map((r) => [r.ticker, r.actualRank]));
  const modelRank = new Map(ex.companies.map((c) => [c.ticker, c.rank]));
  const known = rows.length > 0 && rows.every((r) => r.actualRank != null);
  const flagged = ex.companies.slice().sort((a, b) => a.rank - b.rank).slice(0, k);
  const really = rows.filter((r) => r.actualRank != null && r.actualRank <= k).sort((a, b) => a.actualRank! - b.actualRank!);
  const hits = flagged.filter((c) => (actual.get(c.ticker) ?? 99) <= k).length;
  const periods = scorecard?.periods ?? [];

  return (
    <Panel
      id="check"
      className="col-span-12 scroll-mt-20"
      title="How right was this ranking?"
      description={`The ${modelLabel.toLowerCase()}'s ranking of this day against what really happened over the next ${HORIZON} sessions, measured by ${m.name.toLowerCase()} (${m.label}).`}
      provenance={provenance}
    >
      <div className="grid gap-4">
        <DayScore scorecard={scorecard} date={ex.date} metric={metric} />
        {known && (
          <div className="grid gap-3 main-md:grid-cols-2">
            <TopList title={`Flagged most volatile (top ${k})`} note={`${hits} of ${k} really were among the ${k} most volatile`}
              items={flagged.map((c) => ({ ticker: c.ticker, rank: c.rank, hit: (actual.get(c.ticker) ?? 99) <= k, detail: `actual rank ${actual.get(c.ticker)}` }))} />
            <TopList title={`Really moved most (top ${k})`} note="Known 20 sessions later; the model never saw it"
              items={really.map((r) => ({ ticker: r.ticker, rank: r.actualRank!, hit: (modelRank.get(r.ticker) ?? 99) <= k, detail: `model ranked it ${modelRank.get(r.ticker) ?? "—"}` }))} />
          </div>
        )}
        {periods.length > 0 && (
          <dl className="grid gap-2 main-sm:grid-cols-2">
            {periods.map((p) => (
              <div key={p.key} className="rounded-md bg-surface-2 px-3 py-2">
                <dt className="text-caption text-muted-foreground">{p.key === "final_test" ? "Unseen test" : "Development"}: average over {p.dates} days</dt>
                <dd className="mt-0.5 text-dense">
                  <span className="num font-semibold text-foreground">{fmtMetric(metric, p.scores[metric])}{metricUnit(metric)}</span>
                  <span className="text-muted-foreground"> · random {fmtMetric(metric, p.random[metric])}{metricUnit(metric)}</span>
                </dd>
              </div>
            ))}
          </dl>
        )}
        {periods.some((p) => p.key === "final_test") && <p className="text-caption text-muted-foreground">{UNSEEN_NOTE}</p>}
      </div>
    </Panel>
  );
}

function TopList({ title, note, items }: { title: string; note: string; items: { ticker: string; rank: number; hit: boolean; detail: string }[] }) {
  return (
    <div className="rounded-md border border-border p-4">
      <h3 className="text-dense font-semibold text-foreground">{title}</h3>
      <p className="text-caption text-muted-foreground">{note}</p>
      <ol className="mt-2 grid gap-1">
        {items.map((it) => (
          <li key={it.ticker} className="flex items-center gap-2 text-dense">
            <span className="num w-5 text-right text-muted-foreground">{it.rank}</span>
            {it.hit ? <CircleCheck className="size-4 text-[var(--div-pos)]" aria-label="in both lists" /> : <CircleX className="size-4 text-[var(--div-neg)]" aria-label="not in both lists" />}
            <span className="font-semibold text-foreground">{it.ticker}</span>
            <span className="text-caption text-muted-foreground">{it.detail}</span>
          </li>
        ))}
      </ol>
    </div>
  );
}
