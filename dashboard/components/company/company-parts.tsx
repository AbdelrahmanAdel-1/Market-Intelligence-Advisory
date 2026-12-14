import { ExternalLink } from "lucide-react";
import { Delta } from "@/components/data/delta";
import { RouteChip } from "@/components/data/route-chip";
import type { ArticleWithNlp, CompanyTimeseries, EventType, MatchCode } from "@/lib/data/schemas";
import { DASH, monthShort, num, session } from "@/lib/format";
import { EVENT_LABEL, SOURCE_LABEL } from "@/lib/labels";
import { cn } from "@/lib/utils";

type Ev = CompanyTimeseries["events"][number];

const HORIZON_DAYS = { short: 5, medium: 20, long: 60 } as const;
const DIR = {
  positive: { glyph: "▲", color: "var(--pos)", label: "positive" },
  negative: { glyph: "▼", color: "var(--neg)", label: "negative" },
  mixed: { glyph: "◆", color: "var(--muted-foreground)", label: "mixed" },
  unclear: { glyph: "◆", color: "var(--subtle)", label: "unclear" },
} as const;

/**
 * Event timeline: one lane per event type, a glyph per event (▲ positive, ▼ negative, ◆ mixed or
 * unclear) and a tail whose length is the expected horizon. Native SVG <title> gives hover detail;
 * every event is also in the table view.
 */
export function EventTimeline({ events, from, to }: { events: Ev[]; from: string; to: string }) {
  const types = (Object.keys(EVENT_LABEL) as EventType[]).filter((t) => events.some((e) => e.type === t));
  if (!types.length) return <p className="text-dense text-muted-foreground">No PASS events before this date.</p>;
  const W = 1000;
  const LANE = 26;
  const LEFT = 110;
  const H = types.length * LANE + 24;
  const t0 = Date.parse(from);
  const t1 = Date.parse(to);
  const x = (d: string) => LEFT + ((Date.parse(d) - t0) / (t1 - t0 || 1)) * (W - LEFT - 8);
  const dayPx = (W - LEFT - 8) / ((t1 - t0) / 86_400_000 || 1);
  const months: string[] = [];
  for (let d = new Date(from.slice(0, 7) + "-01T00:00:00Z"); d.getTime() <= t1; d.setUTCMonth(d.getUTCMonth() + 1)) {
    // Skip labels too close to the right edge (they would be clipped).
    if (d.getTime() >= t0 && d.getTime() <= t1 - 45 * 86_400_000 && d.getUTCMonth() % 6 === 0) months.push(d.toISOString().slice(0, 10));
  }
  return (
    <div className="relative overflow-x-auto" tabIndex={0} role="region" aria-label="Event timeline, scrollable">
    <svg viewBox={`0 0 ${W} ${H}`} className="block h-auto w-full min-w-[860px]" role="img" aria-label={`${events.length} PASS events by type. Use the table view for the list.`}>
      {types.map((type, i) => (
        <g key={type}>
          <line x1={LEFT} x2={W - 8} y1={i * LANE + LANE / 2} y2={i * LANE + LANE / 2} stroke="var(--grid)" />
          <text x={0} y={i * LANE + LANE / 2} dy="0.35em" fontSize={12} fill="var(--text-2)">
            {EVENT_LABEL[type]}
          </text>
        </g>
      ))}
      {months.map((m) => (
        <text key={m} x={x(m)} y={H - 4} fontSize={11} fill="var(--axis)" textAnchor="middle">
          {monthShort(m)}
        </text>
      ))}
      {events.map((e, i) => {
        const lane = types.indexOf(e.type);
        const cy = lane * LANE + LANE / 2;
        const cx = x(e.date);
        const d = DIR[e.direction];
        return (
          <g key={`${e.articleId}-${i}`}>
            <title>{`${session(e.date)}: ${EVENT_LABEL[e.type]}, ${d.label}, ${e.horizon} horizon`}</title>
            <line x1={cx} x2={cx + HORIZON_DAYS[e.horizon] * 1.4 * dayPx} y1={cy} y2={cy} stroke={d.color} strokeOpacity={0.45} strokeWidth={2} strokeLinecap="round" />
            <text x={cx} y={cy} dy="0.35em" textAnchor="middle" fontSize={11} fill={d.color}>
              {d.glyph}
            </text>
          </g>
        );
      })}
    </svg>
    </div>
  );
}

const MATCH: Record<MatchCode, { label: string; verified: boolean }> = {
  verified: { label: "Verified tag", verified: true },
  title: { label: "Title match", verified: true },
  title_review: { label: "Title match, review", verified: false },
  body_review: { label: "Body mention, review", verified: false },
  alias: { label: "Alias, unverified", verified: false },
};

export function MatchChip({ match }: { match: MatchCode }) {
  const m = MATCH[match];
  return (
    <span
      title={m.verified ? "Company link from the source's own tag or the title" : "Company link not verified; treat with care"}
      className={cn("inline-flex h-5 items-center rounded-sm border px-1.5 text-[11px] whitespace-nowrap", m.verified ? "border-border text-muted-foreground" : "border-dashed border-border-strong text-subtle")}
    >
      {m.label}
    </span>
  );
}

/** The company's articles: real titles, dates and links; route and sentiment are illustrative. */
export function CompanyArticles({ ticker, items }: { ticker: string; items: ArticleWithNlp[] }) {
  if (!items.length) return <p className="text-dense text-muted-foreground">No articles about {ticker} before this date.</p>;
  return (
    <div className="relative overflow-x-auto">
      <table className="w-full min-w-[820px] text-dense">
        <caption className="sr-only">Articles about {ticker}, newest first</caption>
        <thead>
          <tr className="border-b border-border text-left text-[12px] text-muted-foreground">
            <th scope="col" className="py-2 pr-3 font-medium">Session affected</th>
            <th scope="col" className="py-2 pr-3 font-medium">Source</th>
            <th scope="col" className="py-2 pr-3 text-right font-medium">Title</th>
            <th scope="col" className="py-2 pr-3 font-medium">Company link</th>
            <th scope="col" className="py-2 pr-3 font-medium">Route</th>
            <th scope="col" className="py-2 text-right font-medium">Sentiment</th>
          </tr>
        </thead>
        <tbody>
          {items.map((a) => {
            const link = a.companies.find((c) => c.ticker === ticker);
            const rec = a.nlp.find((n) => n.ticker === ticker);
            return (
              <tr key={a.id} className="border-b border-border/60 align-middle last:border-0">
                <td className="num py-2 pr-3 whitespace-nowrap text-muted-foreground">{session(a.sessionDate)}</td>
                <td className="py-2 pr-3 whitespace-nowrap text-muted-foreground">{SOURCE_LABEL[a.source]}</td>
                <td className="py-2 pr-3">
                  <a href={a.url} target="_blank" rel="noopener noreferrer" dir="rtl" lang="ar" className="ar ms-auto block max-w-[380px] truncate text-right text-text-2 hover:text-link hover:underline" title={a.title}>
                    {a.title}
                    <ExternalLink className="ms-1 inline size-3 text-subtle" aria-label="(opens source in a new tab)" />
                  </a>
                </td>
                <td className="py-2 pr-3">{link ? <MatchChip match={link.match} /> : DASH}</td>
                <td className="py-2 pr-3">{rec ? <RouteChip route={rec.route} /> : DASH}</td>
                <td className="py-2 text-right">
                  {rec && rec.route === "PASS" ? (
                    <Delta value={rec.score} format={(v) => num(v, 2, true)} showIcon={false} label="Sentiment score" />
                  ) : (
                    <span className="text-subtle" title="Not PASS: excluded from features" aria-label="Excluded">
                      {DASH}
                    </span>
                  )}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

/** Snapshot list item. */
export function Stat({ label, children, hint }: { label: string; children: React.ReactNode; hint?: string }) {
  return (
    <div className="flex items-baseline justify-between gap-3 border-b border-border/60 py-2 last:border-0">
      <dt className="text-dense text-muted-foreground" title={hint}>
        {label}
      </dt>
      <dd className="num text-right text-dense font-medium text-foreground">{children}</dd>
    </div>
  );
}

