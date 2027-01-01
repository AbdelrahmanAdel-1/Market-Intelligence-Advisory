import { ChevronDown } from "lucide-react";
import { cn } from "@/lib/utils";

/**
 * Collapsed "Technical details": the one place (besides the Data page) where the research's real names appear
 * (Laya, JAIS, NDCG@3, Ridge, bootstrap …), so the work stays traceable while the page speaks plainly.
 * `data-technical` marks it for the plain-language test (e2e/plain-language.spec.ts).
 */
export function TechnicalDetails({ children, className, label = "Technical details" }: { children: React.ReactNode; className?: string; label?: string }) {
  return (
    <details data-technical className={cn("group text-caption text-muted-foreground", className)}>
      <summary className="inline-flex min-h-8 cursor-pointer list-none items-center gap-1 rounded-md font-medium text-text-2 hover:text-foreground focus-visible:ring-3 focus-visible:ring-ring/50 focus-visible:outline-none [&::-webkit-details-marker]:hidden">
        <ChevronDown className="size-3.5 transition-transform group-open:rotate-180" aria-hidden />
        {label}
      </summary>
      <div className="mt-1.5 grid gap-1 leading-relaxed">{children}</div>
    </details>
  );
}
