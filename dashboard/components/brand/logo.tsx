import Image from "next/image";
import { cn } from "@/lib/utils";

/** Product mark: rising bars with an upward arrow, in the brand blues and violet. */
export function LogoMark({ className, title }: { className?: string; title?: string }) {
  return (
    <Image
      src="/brand/mia-logo.png"
      alt={title ?? ""}
      aria-hidden={title ? undefined : true}
      width={28}
      height={28}
      priority
      className={cn("size-7 shrink-0 object-contain", className)}
    />
  );
}

export function Wordmark({ collapsed = false, className }: { collapsed?: boolean; className?: string }) {
  return (
    // The logo is never mirrored: mark, then the Latin wordmark, in both languages.
    <span dir="ltr" className={cn("flex w-fit items-center gap-2.5 text-foreground", className)}>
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
