"use client";

import { useEffect } from "react";
import Link from "next/link";
import { RotateCcw } from "lucide-react";
import { ErrorState } from "@/components/data/states";
import { Button } from "@/components/ui/button";

/**
 * Error boundary for every page inside the shell. The sidebar and top bar stay usable.
 * Typical cause: an unexpected API response (for example a contract mismatch caught by the Zod schemas).
 */
export default function PageError({ error, retry }: { error: unknown; retry: () => void }) {
  const digest = error instanceof Error && "digest" in error ? String((error as Error & { digest?: string }).digest ?? "") : "";

  useEffect(() => {
    console.error(error);
  }, [error]);

  return (
    <div className="mx-auto grid max-w-xl gap-4 py-10">
      <ErrorState title="This view couldn’t load its data">
        Nothing was changed. The data source may be unavailable; if the app is set to the FastAPI adapter, check that the API is running and reachable.
        {digest && <span className="num mt-1 block text-caption">Reference: {digest}</span>}
      </ErrorState>
      <div className="flex flex-wrap gap-2">
        <Button onClick={() => retry()}>
          <RotateCcw className="size-4" aria-hidden /> Try again
        </Button>
        <Button variant="outline" asChild>
          <Link href="/">Go to Overview</Link>
        </Button>
      </div>
    </div>
  );
}
