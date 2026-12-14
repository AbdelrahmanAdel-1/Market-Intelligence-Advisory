/**
 * End-to-end architecture (overview §02, Figure 1). Two streams, prices and news, meet at one
 * point only: the company × session key. Colour follows the app's signal language (amber =
 * price, indigo = news); a dashed outline means designed but not yet run.
 */

type BoxProps = { x: number; y: number; w: number; h: number; title: string; lines: string[]; status?: string; dashed?: boolean; accent?: string };

function Box({ x, y, w, h, title, lines, status, dashed, accent }: BoxProps) {
  return (
    <g>
      <rect x={x} y={y} width={w} height={h} rx={10} fill="var(--surface-2)" stroke="var(--border-strong)" strokeWidth={1.25} strokeDasharray={dashed ? "5 4" : undefined} />
      {accent && <rect x={x} y={y + 12} width={3} height={h - 24} rx={1.5} fill={accent} />}
      <text x={x + 16} y={y + 26} fontSize={14} fontWeight={600} fill="var(--foreground)">
        {title}
      </text>
      {status && (
        <text x={x + w - 14} y={y + 26} fontSize={11} fontWeight={500} fill="var(--muted-foreground)" textAnchor="end">
          {status}
        </text>
      )}
      {lines.map((l, i) => (
        // SVG collapses whitespace, so a leading-space continuation line is indented by position.
        <text key={l} x={x + 16 + (l.startsWith(" ") ? 13 : 0)} y={y + 48 + i * 19} fontSize={12.5} fill="var(--muted-foreground)">
          {l.trim()}
        </text>
      ))}
    </g>
  );
}

function Arrow({ d, color, id, dashed, width = 2 }: { d: string; color: string; id: string; dashed?: boolean; width?: number }) {
  return <path d={d} fill="none" stroke={color} strokeWidth={width} strokeDasharray={dashed ? "3 4" : undefined} markerEnd={`url(#${id})`} strokeLinejoin="round" />;
}

function Head({ id, color }: { id: string; color: string }) {
  return (
    <marker id={id} viewBox="0 0 10 10" refX={9} refY={5} markerWidth={7} markerHeight={7} orient="auto-start-reverse">
      <path d="M0,0 L10,5 L0,10 z" fill={color} />
    </marker>
  );
}

const PRICE = "var(--series-price)";
const NEWS = "var(--series-news)";
const BOTH = "var(--subtle)";

export function ArchitectureDiagram() {
  return (
    <div className="relative overflow-x-auto" tabIndex={0} role="region" aria-label="Architecture diagram, scrollable">
      <svg viewBox="0 0 1000 500" className="block h-auto w-full min-w-[700px]" role="img" aria-labelledby="arch-title arch-desc">
        <title id="arch-title">System architecture</title>
        <desc id="arch-desc">
          Financial data (point-in-time universe, Security Master, daily prices) and Arabic news are prepared separately. News passes through the NLP layer: target identification, Laya sentiment, Qwen events and guardrails G1 to G8. Only PASS records continue; REVIEW and REJECT never feed features. Offline evaluation sets the NLP rules once. Both streams meet at the company × session key, then flow into Level 2 features, Level 3 learning-to-rank and the backtest against the EGX30 and the quant-only model.
        </desc>
        <defs>
          <Head id="ah-price" color={PRICE} />
          <Head id="ah-news" color={NEWS} />
          <Head id="ah-both" color={BOTH} />
          <Head id="ah-neg" color="var(--neg)" />
        </defs>

        {/* inputs */}
        <Box x={0} y={20} w={250} h={130} title="A · Financial data" status="Built" accent={PRICE} lines={["Point-in-time EGX30 and EGX100", "Security Master, 155 ISINs", "128,097 daily price rows", "No gaps filled"]} />
        <Box x={0} y={235} w={250} h={110} title="Arabic news" status="Real corpus" accent={NEWS} lines={["Al Mal, Amwal Al Ghad", "17,926 unique articles", "Aug 2021 to Jul 2024"]} />

        {/* NLP layer */}
        <Box
          x={300}
          y={200}
          w={260}
          h={180}
          title="B · Arabic NLP layer"
          status="Designed"
          dashed
          accent={NEWS}
          lines={["1  Identify target companies", "2  Laya: sentiment per company", "3  Qwen: event, scope, direction,", "    horizon and evidence", "4  Guardrails G1–G8 route each", "    record PASS, REVIEW or REJECT"]}
        />
        <Box x={300} y={415} w={260} h={75} title="Offline evaluation" status="Once" dashed lines={["500-pair gold sample, LLM jury,", "τ calibration and gate rules"]} />
        <Arrow d="M430,415 L430,384" color={BOTH} id="ah-both" dashed width={1.5} />
        <text x={440} y={404} fontSize={11} fill="var(--muted-foreground)">
          sets the rules
        </text>

        {/* news → NLP */}
        <Arrow d="M250,290 L296,290" color={NEWS} id="ah-news" />

        {/* withheld routes */}
        <rect x={600} y={318} width={140} height={52} rx={8} fill="var(--neg-bg)" stroke="var(--neg)" strokeOpacity={0.4} />
        <text x={614} y={340} fontSize={12.5} fontWeight={600} fill="var(--neg)">
          REVIEW, REJECT
        </text>
        <text x={614} y={358} fontSize={11.5} fill="var(--neg)">
          never feed features
        </text>
        <Arrow d="M560,344 L596,344" color="var(--neg)" id="ah-neg" width={1.5} />

        {/* the one meeting point */}
        <rect x={590} y={150} width={140} height={74} rx={37} fill="var(--surface-3)" stroke="var(--primary)" strokeWidth={1.5} />
        <text x={660} y={182} fontSize={13} fontWeight={600} fill="var(--foreground)" textAnchor="middle">
          Company × session
        </text>
        <text x={660} y={201} fontSize={11.5} fill="var(--muted-foreground)" textAnchor="middle">
          ISIN and EGX session
        </text>
        <Arrow d="M250,85 L660,85 L660,146" color={PRICE} id="ah-price" />
        <text x={270} y={76} fontSize={11.5} fill="var(--muted-foreground)">
          prices and membership
        </text>
        <Arrow d="M560,262 L660,262 L660,228" color={NEWS} id="ah-news" />
        <text x={572} y={254} fontSize={11.5} fontWeight={600} fill={NEWS}>
          PASS only
        </text>

        {/* research chain */}
        <Box x={770} y={20} w={230} h={140} title="Level 2 · Features" status="Proposed" dashed lines={["News: sentiment average,", "trend, shock, event counts", "Price: momentum, volatility,", "liquidity, size, value"]} />
        <Box x={770} y={200} w={230} h={115} title="Level 3 · Rank" status="Proposed" dashed lines={["LambdaMART or ListNet over", "the EGX100 members of each", "rebalance date"]} />
        <Box x={770} y={355} w={230} h={135} title="Backtest" status="Proposed" dashed lines={["Hold the top K until the", "next rebalance; compare with", "the EGX30 and the same model", "without news, with 95% CIs"]} />
        <Arrow d="M730,187 L750,187 L750,90 L766,90" color={BOTH} id="ah-both" />
        <Arrow d="M885,160 L885,196" color={BOTH} id="ah-both" />
        <Arrow d="M885,315 L885,351" color={BOTH} id="ah-both" />
      </svg>
    </div>
  );
}

export function ArchitectureLegend() {
  const item = (color: string, label: string, dash?: string) => (
    <li className="flex items-center gap-1.5">
      <svg width="20" height="8" aria-hidden>
        <line x1="1" y1="4" x2="19" y2="4" stroke={color} strokeWidth="2" strokeDasharray={dash} />
      </svg>
      {label}
    </li>
  );
  return (
    <ul aria-label="Legend" className="flex flex-wrap items-center gap-x-4 gap-y-1 text-[12px] text-muted-foreground">
      {item(PRICE, "Price stream")}
      {item(NEWS, "News stream")}
      {item(BOTH, "Combined")}
      <li className="flex items-center gap-1.5">
        <span aria-hidden className="h-3 w-5 rounded-[3px] border border-dashed border-border-strong" />
        Designed, not yet run
      </li>
    </ul>
  );
}
