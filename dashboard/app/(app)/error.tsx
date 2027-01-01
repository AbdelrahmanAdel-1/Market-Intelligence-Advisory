"use client";

import { useEffect } from "react";
import Link from "next/link";
import { RotateCcw } from "lucide-react";
import { ErrorState } from "@/components/data/states";
import { Button } from "@/components/ui/button";
import { bi } from "@/lib/bi";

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
      <ErrorState title={bi("This view couldn’t load its data", "تعذّر على هذه الصفحة تحميل بياناتها")}>
        {bi("Nothing was changed. The data source may be unavailable; check that the data service is running and reachable.", "لم يتغير شيء. قد يكون مصدر البيانات غير متاح؛ تأكد من أن خدمة البيانات تعمل ويمكن الوصول إليها.")}
        {digest && <span className="num mt-1 block text-caption">{bi("Reference: ", "المرجع: ")}{digest}</span>}
      </ErrorState>
      <div className="flex flex-wrap gap-2">
        <Button onClick={() => retry()}>
          <RotateCcw className="size-4" aria-hidden /> {bi("Try again", "حاول مرة أخرى")}
        </Button>
        <Button variant="outline" asChild>
          <Link href="/">{bi("Go to Overview", "الذهاب إلى نظرة عامة")}</Link>
        </Button>
      </div>
    </div>
  );
}
