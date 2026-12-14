import type { AppMeta } from "@/lib/data/schemas";
import { hrefWith, type ResearchContext } from "@/lib/context";
import { SegmentedLinks as Segmented } from "@/components/data/segmented-links";

type Params = Record<string, string | string[] | undefined>;

const PERIOD_SHORT: Record<string, string> = { fold1: "Fold 1", fold2: "Fold 2", fold3: "Fold 3", fold4: "Fold 4", test: "All test", train: "Training" };

export function ComparisonSelectors({ meta, ctx, params }: { meta: Pick<AppMeta, "periods" | "kOptions" | "models">; ctx: ResearchContext; params: Params }) {
  const to = (key: string) => (id: string) => hrefWith("/model-comparison", params, { [key]: id });
  const order = ["fold1", "fold2", "fold3", "fold4", "test", "train"];
  const periods = [...meta.periods].sort((a, b) => order.indexOf(a.id) - order.indexOf(b.id)).map((p) => ({ id: p.id, label: PERIOD_SHORT[p.id] ?? p.label }));
  return (
    <div className="flex flex-col gap-4">
      <Segmented label="Evaluation period" options={periods} current={ctx.period} href={to("period")} />
      <Segmented label="Portfolio size (top-K)" options={meta.kOptions.map((k) => ({ id: String(k), label: String(k) }))} current={String(ctx.k)} href={to("k")} />
      <Segmented label="Ranking model" options={meta.models} current={ctx.model} href={to("model")} />
      <p className="text-caption text-muted-foreground">Both models see the same universe and rebalance dates. Only the news features differ.</p>
    </div>
  );
}
