import { cn } from "@/lib/utils";

/**
 * Product mark: a ranked list of three bars; the top bar is nudged one step right and
 * carries the brand gradient — "the ranking, nudged by news".
 */
export function LogoMark({ className, title }: { className?: string; title?: string }) {
  return (
    <svg viewBox="0 0 24 24" className={cn("size-6 shrink-0", className)} role={title ? "img" : undefined} aria-label={title} aria-hidden={title ? undefined : true}>
      <defs>
        <linearGradient id="mia-grad" x1="0" x2="1" y1="0" y2="0">
          <stop offset="0" stopColor="#B07CFF" />
          <stop offset="1" stopColor="#5E6BFF" />
        </linearGradient>
      </defs>
      <rect x="6" y="4" width="15" height="4" rx="2" fill="url(#mia-grad)" />
      <rect x="3" y="10" width="12" height="4" rx="2" fill="currentColor" opacity="0.55" />
      <rect x="3" y="16" width="8" height="4" rx="2" fill="currentColor" opacity="0.3" />
    </svg>
  );
}

export function Wordmark({ collapsed = false, className }: { collapsed?: boolean; className?: string }) {
  return (
    <span className={cn("flex items-center gap-2.5 text-foreground", className)}>
      <LogoMark />
      {collapsed ? (
        <span className="sr-only">Market Intelligence &amp; Advisory</span>
      ) : (
        <span className="flex flex-col leading-none">
          <span className="text-[15px] font-semibold tracking-[-0.01em]">Market Intelligence</span>
          <span className="mt-0.5 text-[12px] font-normal text-muted-foreground">&amp; Advisory</span>
        </span>
      )}
    </span>
  );
}
