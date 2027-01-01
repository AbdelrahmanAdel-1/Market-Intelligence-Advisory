import Link from "next/link";
import { bi } from "@/lib/bi";
import { CircleCheck, FlaskConical, Hourglass, LineChart, MessageSquareText, Sparkles, Zap } from "lucide-react";
import { INPUT_LABEL, MODELS, STATUS_LABEL, type ModelInput, type ModelKey, type ModelStatus } from "@/lib/models";
import { DEFAULT_METRIC, fmtMetric, METRICS, metricUnit, type MetricId } from "@/lib/metrics";
import { cn } from "@/lib/utils";
import { ModelLetter } from "@/components/context/model-tag";

const INPUT_ICON: Record<ModelInput, typeof LineChart> = { prices: LineChart, tone: MessageSquareText, events: Zap };

/** A model's mark: its letter in its colour, the same everywhere in the app (always next to its label). */
export function ModelIcon({ model, className }: { model: ModelKey; className?: string }) {
  return <ModelLetter model={model} className={className} />;
}

export function StatusBadge({ status, className }: { status: ModelStatus; className?: string }) {
  const Icon = status === "live" ? CircleCheck : status === "tested" ? FlaskConical : Hourglass;
  return (
    <span className={cn("inline-flex items-center gap-1 rounded-sm border px-1.5 py-0.5 text-[11px] font-medium whitespace-nowrap",
      status === "waiting" ? "border-dashed border-border-strong text-muted-foreground" : "border-border text-foreground", className)}>
      <Icon className={cn("size-3", status === "live" && "text-[var(--div-pos)]")} aria-hidden />
      {STATUS_LABEL[status]}
    </span>
  );
}

export function InputChips({ inputs }: { inputs: ModelInput[] }) {
  return (
    <span className="flex flex-wrap gap-1.5" aria-label={bi(`Learns from: ${inputs.map((i) => INPUT_LABEL[i]).join(", ")}`, `يتعلّم من: ${inputs.map((i) => INPUT_LABEL[i]).join("، ")}`)}>
      {inputs.map((i) => {
        const Icon = INPUT_ICON[i];
        return (
          <span key={i} className="inline-flex items-center gap-1 rounded-full bg-surface-2 px-2 py-0.5 text-[12px] text-text-2">
            <Icon className="size-3" aria-hidden />
            {INPUT_LABEL[i]}
          </span>
        );
      })}
    </span>
  );
}

/** One model in the line-up: what it learns from, its status, and its unseen-test score on the chosen metric. */
export function ModelCard({ model, score, metric = DEFAULT_METRIC, best = false, href }: { model: ModelKey; score: number | null; metric?: MetricId; best?: boolean; href?: string }) {
  const m = MODELS[model];
  const body = (
    <div className={cn("flex h-full flex-col gap-3 rounded-lg border p-4 transition-colors",
      m.status === "waiting" ? "border-dashed border-border-strong bg-transparent" : "border-border bg-surface-1",
      best && "border-[var(--series-news)] ring-1 ring-[var(--series-news)]",
      href && "hover:border-border-strong")}>
      <div className="flex items-start justify-between gap-2">
        <span className={cn("grid size-8 place-items-center rounded-md", m.status === "waiting" ? "bg-surface-2 text-muted-foreground" : "bg-[var(--series-news)]/15 text-foreground")}>
          <ModelIcon model={model} />
        </span>
        <StatusBadge status={m.status} />
      </div>
      <div>
        <h3 className="text-dense font-semibold text-foreground">{m.label}</h3>
        <p className="mt-0.5 text-caption text-muted-foreground">{m.hint}</p>
      </div>
      <InputChips inputs={m.inputs} />
      <div className="mt-auto border-t border-border pt-3">
        <span className="block text-caption text-muted-foreground">{bi(`${METRICS[metric].name} on unseen days`, `${METRICS[metric].name} في أيام الاختبار النهائي`)}</span>
        {score == null ? (
          <span className="text-dense text-muted-foreground">{m.status === "waiting" ? bi("After its training experiment", "بعد تجربة تدريبه") : "—"}</span>
        ) : (
          <span className="flex items-baseline gap-2">
            <span className="num text-[22px] font-semibold text-foreground">{fmtMetric(metric, score)}<span className="text-caption font-normal text-muted-foreground">{metricUnit(metric)}</span></span>
            {best && <span className="inline-flex items-center gap-1 text-[12px] font-medium text-foreground"><Sparkles className="size-3.5" aria-hidden />{bi("Best so far", "الأفضل حتى الآن")}</span>}
          </span>
        )}
      </div>
    </div>
  );
  return href ? <Link href={href} className="block h-full rounded-lg focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--series-news)]">{body}</Link> : body;
}
