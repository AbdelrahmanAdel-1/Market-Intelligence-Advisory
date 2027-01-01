import { CircleAlert, type LucideIcon } from "lucide-react";
import { cn } from "@/lib/utils";
import { useTranslations } from "next-intl";

/** Empty state: says what is missing and what to do next (with the brand glow). */
export function EmptyState({
  icon: Icon,
  title,
  children,
  action,
  className,
}: {
  icon: LucideIcon;
  title: string;
  children?: React.ReactNode;
  action?: React.ReactNode;
  className?: string;
}) {
  return (
    <div className={cn("brand-glow flex flex-col items-center justify-center gap-3 px-6 py-14 text-center", className)}>
      <span className="grid size-11 place-items-center rounded-lg border border-border bg-surface-2 text-accent-ink">
        <Icon className="size-5" aria-hidden />
      </span>
      <h3 className="text-[15px] font-semibold">{title}</h3>
      {children && <div className="max-w-[52ch] text-body text-muted-foreground">{children}</div>}
      {action}
    </div>
  );
}

export function ErrorState({ title, children, className }: { title: string; children?: React.ReactNode; className?: string }) {
  return (
    <div role="alert" className={cn("flex items-start gap-3 rounded-lg border border-neg/40 bg-neg-bg px-4 py-3 text-body", className)}>
      <CircleAlert className="mt-0.5 size-4 shrink-0 text-neg" aria-hidden />
      <div>
        <div className="font-semibold text-foreground">{title}</div>
        {children && <div className="text-muted-foreground">{children}</div>}
      </div>
    </div>
  );
}

/** Shimmer-free skeleton block (calm, no motion). */
export function SkeletonBlock({ className }: { className?: string }) {
  return <div aria-hidden className={cn("rounded-md bg-surface-2", className)} />;
}

export function PanelSkeleton({ height = 280, className }: { height?: number; className?: string }) {
  const t = useTranslations("states");
  return (
    <div className={cn("rounded-lg border border-border bg-surface-1 p-5", className)} aria-busy="true" aria-label={t("loading")}>
      <SkeletonBlock className="h-4 w-40" />
      <SkeletonBlock className="mt-2 h-3 w-64" />
      <div className="mt-5 rounded-md bg-surface-2" style={{ height }} />
    </div>
  );
}
