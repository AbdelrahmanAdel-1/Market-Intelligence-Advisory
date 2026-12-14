import type { Metadata } from "next";
import { Suspense } from "react";
import { Wordmark } from "@/components/brand/logo";
import { Footer } from "@/components/shell/footer";
import { SignInForm } from "./sign-in-form";

export const metadata: Metadata = { title: "Sign in" };

export default function SignInPage() {
  return (
    <div className="flex min-h-dvh flex-col bg-background">
      <main id="main" className="flex flex-1 items-center justify-center px-4 py-12">
        <div className="brand-glow relative isolate w-full max-w-[400px]">
          <div className="rounded-2xl border border-border bg-surface-1 p-8 shadow-[var(--shadow-pop)]">
            <Wordmark />
            <h1 className="mt-8 text-page font-semibold tracking-[-0.015em] text-foreground">Sign in</h1>
            <p className="mt-1 mb-6 text-body text-muted-foreground">Does Arabic financial news improve EGX stock selection? Sign in to see the evidence.</p>
            <Suspense fallback={<div className="h-[244px]" aria-hidden />}>
              <SignInForm />
            </Suspense>
            <p className="mt-6 text-caption text-muted-foreground">This is a demo. Any email and password work, and nothing is stored beyond a session cookie.</p>
          </div>
        </div>
      </main>
      <Footer />
    </div>
  );
}
