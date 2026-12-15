import type { Metadata } from "next";
import { Suspense } from "react";
import Link from "next/link";
import { PageHeader } from "@/components/data/page-header";
import { Panel } from "@/components/data/panel";
import { ILLUSTRATIVE } from "@/components/data/provenance";
import { SegmentedLinks } from "@/components/data/segmented-links";
import { PanelSkeleton } from "@/components/data/states";
import { RankingsGrid } from "@/components/rankings/rankings-grid";
import { hrefWith, resolveContext } from "@/lib/context";
import { getMeta, getRankings } from "@/lib/data";
import { date } from "@/lib/format";

export const metadata: Metadata = { title: "Rankings" };

type SearchParams = Record<string, string | string[] | undefined>;

export default function RankingsPage({ searchParams }: { searchParams: Promise<SearchParams> }) {
  return (
    <>
      <PageHeader
        title="Rankings"
        description={
          <>
            The full point-in-time universe at a rebalance, ranked with and without news. See who moved and who made the portfolio. Real walk-forward
            results for the 15 PoC companies are on{" "}
            <Link href="/ranking-results" className="text-link underline underline-offset-2 hover:text-foreground">
              Ranking results
            </Link>
            .
          </>
        }
        provenance={ILLUSTRATIVE}
      />
      <Suspense fallback={<PanelSkeleton height={520} />}>
        <Rankings searchParams={searchParams} />
      </Suspense>
    </>
  );
}

async function Rankings({ searchParams }: { searchParams: Promise<SearchParams> }) {
  const params = await searchParams;
  const { data: meta } = await getMeta();
  const ctx = resolveContext(params, meta);
  const { data: snap, provenance } = await getRankings(ctx.asOf, ctx.model, ctx.k);
  const modelLabel = meta.models.find((m) => m.id === ctx.model)?.label ?? ctx.model;
  const split = meta.rebalances.find((r) => r.date === snap.asOf);

  return (
    <Panel
      id="rankings"
      title={`Rebalance of ${date(snap.asOf)}`}
      description={
        split?.split === "test"
          ? `Out-of-sample, fold ${split.fold}. Membership is the EGX100 as of this date (no look-ahead).`
          : "Training rebalance (in-sample). Membership is the EGX100 as of this date (no look-ahead)."
      }
      provenance={provenance}
      actions={
        <SegmentedLinks
          label="Portfolio size"
          hideLabel
          options={meta.kOptions.map((k) => ({ id: String(k), label: `Top ${k}` }))}
          current={String(ctx.k)}
          href={(id) => hrefWith("/rankings", params, { k: id })}
        />
      }
    >
      <RankingsGrid rows={snap.rows} asOf={snap.asOf} model={ctx.model} modelLabel={modelLabel} k={ctx.k} rebalances={meta.rebalances} />
    </Panel>
  );
}
