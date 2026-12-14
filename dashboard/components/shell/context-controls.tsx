"use client";

import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { Suspense, useTransition } from "react";
import { CalendarClock, SlidersHorizontal } from "lucide-react";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { Select, SelectContent, SelectGroup, SelectItem, SelectLabel, SelectTrigger, SelectValue } from "@/components/ui/select";
import { resolveContext, type ResearchContext } from "@/lib/context";
import type { AppMeta } from "@/lib/data/schemas";
import { date } from "@/lib/format";
import { cn } from "@/lib/utils";

type Meta = Pick<AppMeta, "rebalances" | "defaultAsOf" | "defaultK" | "kOptions" | "models" | "periods">;
type SetFn = (key: string, value: string) => void;

/**
 * Layout (design-spec §2): the as-of date is the most important control, so it stays inline from
 * `md` up. Period / model / K sit inline only when the top bar has room (≥ 1440px); below that they
 * fold into one "Context" popover, so the search field never gets squeezed.
 */
const WIDE = "min-[1440px]:flex";
const NARROW = "min-[1440px]:hidden";

function AsOfSelect({ meta, ctx, set, className, inline }: { meta: Meta; ctx: ResearchContext; set: SetFn; className?: string; inline: boolean }) {
  const train = meta.rebalances.filter((r) => r.split === "train");
  const test = meta.rebalances.filter((r) => r.split === "test");
  return (
    <Select value={ctx.asOf} onValueChange={(v) => set("asof", v)}>
      <SelectTrigger size="sm" className={cn("h-8 gap-2 bg-surface-1", inline ? "min-w-[168px]" : "w-full", className)} aria-label="As-of rebalance date">
        <CalendarClock className="size-4 text-subtle" />
        {inline && <span className="text-muted-foreground">As of</span>}
        <SelectValue />
      </SelectTrigger>
      <SelectContent position="popper" className="max-h-80">
        <SelectGroup>
          <SelectLabel>Out-of-sample test</SelectLabel>
          {[...test].reverse().map((r) => (
            <SelectItem key={r.date} value={r.date}>
              <span className="num">{date(r.date)}</span>
              <span className="ml-2 text-[12px] text-subtle">Fold {r.fold}</span>
            </SelectItem>
          ))}
        </SelectGroup>
        <SelectGroup>
          <SelectLabel>Training</SelectLabel>
          {[...train].reverse().map((r) => (
            <SelectItem key={r.date} value={r.date}>
              <span className="num">{date(r.date)}</span>
            </SelectItem>
          ))}
        </SelectGroup>
      </SelectContent>
    </Select>
  );
}

type SelectProps = { meta: Meta; ctx: ResearchContext; set: SetFn; inline: boolean };
const triggerCls = (inline: boolean) => cn("h-8 bg-surface-1", !inline && "w-full");

function PeriodSelect({ meta, ctx, set, inline }: SelectProps) {
  return (
    <Select value={ctx.period} onValueChange={(v) => set("period", v)}>
      <SelectTrigger size="sm" className={triggerCls(inline)} aria-label="Evaluation period">
        {inline && <span className="text-muted-foreground">Period</span>}
        <SelectValue />
      </SelectTrigger>
      <SelectContent position="popper">
        {meta.periods.map((p) => (
          <SelectItem key={p.id} value={p.id}>
            {p.label}
          </SelectItem>
        ))}
      </SelectContent>
    </Select>
  );
}

function ModelSelect({ meta, ctx, set, inline }: SelectProps) {
  return (
    <Select value={ctx.model} onValueChange={(v) => set("model", v)}>
      <SelectTrigger size="sm" className={triggerCls(inline)} aria-label="Ranking model">
        <SelectValue />
      </SelectTrigger>
      <SelectContent position="popper">
        {meta.models.map((m) => (
          <SelectItem key={m.id} value={m.id}>
            {m.label}
          </SelectItem>
        ))}
      </SelectContent>
    </Select>
  );
}

function KSelect({ meta, ctx, set, inline }: SelectProps) {
  return (
    <Select value={String(ctx.k)} onValueChange={(v) => set("k", v)}>
      <SelectTrigger size="sm" className={triggerCls(inline)} aria-label="Portfolio size (top-K)">
        {inline && <span className="text-muted-foreground">Top</span>}
        <SelectValue />
      </SelectTrigger>
      <SelectContent position="popper">
        {meta.kOptions.map((k) => (
          <SelectItem key={k} value={String(k)}>
            <span className="num">{k}</span>
          </SelectItem>
        ))}
      </SelectContent>
    </Select>
  );
}

function Field({ label, children, className }: { label: string; children: React.ReactNode; className?: string }) {
  return (
    <div className={cn("grid gap-1.5", className)}>
      <span className="text-[12px] font-medium text-muted-foreground">{label}</span>
      {children}
    </div>
  );
}

function Controls({ meta }: { meta: Meta }) {
  const router = useRouter();
  const pathname = usePathname();
  const params = useSearchParams();
  const [pending, startTransition] = useTransition();
  const ctx = resolveContext(params, meta as AppMeta);

  const set: SetFn = (key, value) => {
    const next = new URLSearchParams(params);
    next.set(key, value);
    startTransition(() => router.replace(`${pathname}?${next.toString()}`, { scroll: false }));
  };

  const period = meta.periods.find((p) => p.id === ctx.period)?.label;
  const model = meta.models.find((m) => m.id === ctx.model)?.label;

  return (
    <div className={cn("flex items-center gap-2 transition-opacity", pending && "opacity-70")} aria-busy={pending}>
      <AsOfSelect meta={meta} ctx={ctx} set={set} inline className="hidden md:flex" />
      <div className={cn("hidden items-center gap-2", WIDE)}>
        <PeriodSelect meta={meta} ctx={ctx} set={set} inline />
        <ModelSelect meta={meta} ctx={ctx} set={set} inline />
        <KSelect meta={meta} ctx={ctx} set={set} inline />
      </div>

      <Popover>
        <PopoverTrigger asChild>
          <button
            type="button"
            className={cn(
              "flex h-8 items-center gap-2 rounded-lg border border-border bg-surface-1 px-2.5 text-[13px] text-text-2 hover:border-border-strong",
              NARROW,
            )}
            aria-label={`Research context: ${period}, ${model}, top ${ctx.k}. Change`}
          >
            <SlidersHorizontal className="size-4 text-subtle" aria-hidden />
            <span className="hidden sm:inline">Context</span>
          </button>
        </PopoverTrigger>
        <PopoverContent align="end" className="w-72 p-4">
          <div className="mb-3">
            <div className="text-[13px] font-semibold">Research context</div>
            <p className="text-[12px] leading-4 text-muted-foreground">Kept in the URL, so every page reads the same point in time.</p>
          </div>
          <div className="grid gap-3">
            <Field label="As of rebalance" className="md:hidden">
              <AsOfSelect meta={meta} ctx={ctx} set={set} inline={false} />
            </Field>
            <Field label="Evaluation period">
              <PeriodSelect meta={meta} ctx={ctx} set={set} inline={false} />
            </Field>
            <Field label="Ranking model">
              <ModelSelect meta={meta} ctx={ctx} set={set} inline={false} />
            </Field>
            <Field label="Portfolio size (top-K)">
              <KSelect meta={meta} ctx={ctx} set={set} inline={false} />
            </Field>
          </div>
        </PopoverContent>
      </Popover>
    </div>
  );
}

/** As-of / period / model / K selectors. Reads the URL, so it renders inside Suspense. */
export function ContextControls({ meta }: { meta: Meta }) {
  return (
    <Suspense fallback={<div className="h-8 w-[180px] rounded-lg bg-surface-2" aria-hidden />}>
      <Controls meta={meta} />
    </Suspense>
  );
}
