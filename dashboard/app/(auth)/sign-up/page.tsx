import type { Metadata } from "next";
import { Suspense } from "react";
import { getTranslations } from "next-intl/server";
import { SignUpForm } from "@/components/auth/forms";
import { googleConfigured } from "@/lib/auth/server";
import { redirectIfSignedIn } from "@/lib/auth/session";

export async function generateMetadata(): Promise<Metadata> {
  return { title: (await getTranslations("meta"))("signUp") };
}

/**
 * The form is static, so it is part of the page shell and never streamed. Only the session check streams:
 * it sends a signed-in user to Overview, or says when sign-in cannot work because the database is down.
 */
export default function Page() {
  return (
    <>
      <Suspense fallback={null}>
        <SessionGate />
      </Suspense>
      <SignUpForm googleEnabled={googleConfigured} />
    </>
  );
}

async function SessionGate() {
  const down = await redirectIfSignedIn();
  if (!down) return null;
  const t = await getTranslations("auth");
  return (
    <p role="alert" id="auth-down" className="mb-6 rounded-lg border border-[#A86A12]/60 bg-[#A86A12]/15 px-3.5 py-3 text-[13.5px] leading-5 text-[#F4D9A8]">
      {t("down")}
    </p>
  );
}
