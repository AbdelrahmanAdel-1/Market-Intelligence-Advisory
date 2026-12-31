import type { Metadata } from "next";
import { Suspense } from "react";
import { SignUpForm } from "@/components/auth/forms";
import { oauthError } from "@/lib/auth/oauth-errors";
import { googleConfigured } from "@/lib/auth/server";
import { redirectIfSignedIn } from "@/lib/auth/session";

export const metadata: Metadata = { title: "Create your account" };

type SearchParams = Record<string, string | string[] | undefined>;

export default function Page({ searchParams }: { searchParams: Promise<SearchParams> }) {
  return (
    <Suspense fallback={<div className="h-[480px]" aria-hidden />}>
      <Form searchParams={searchParams} />
    </Suspense>
  );
}

async function Form({ searchParams }: { searchParams: Promise<SearchParams> }) {
  const params = await searchParams;
  const down = await redirectIfSignedIn();
  return <SignUpForm googleEnabled={googleConfigured} initialError={down ?? oauthError(params.error)} />;
}
