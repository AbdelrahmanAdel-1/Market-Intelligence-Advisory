"use client";

import { useActionState } from "react";
import { useSearchParams } from "next/navigation";
import { KeyRound, Loader2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { signIn, signInWithSso, type SignInState } from "./actions";

export function SignInForm() {
  const next = useSearchParams().get("next") ?? "/";
  const [state, action, pending] = useActionState<SignInState, FormData>(signIn, {});
  const e = state.errors ?? {};

  return (
    <div className="grid gap-4">
      <form action={action} noValidate className="grid gap-4">
        <input type="hidden" name="next" value={next} />
        <div className="grid gap-1.5">
          <label htmlFor="email" className="text-caption font-medium text-text-2">
            Work email
          </label>
          <Input
            id="email"
            name="email"
            type="email"
            autoComplete="email"
            spellCheck={false}
            defaultValue={state.email}
            placeholder="analyst@firm.com"
            aria-invalid={e.email ? true : undefined}
            aria-describedby={e.email ? "email-error" : undefined}
            className="h-10"
            autoFocus
          />
          {e.email && (
            <span id="email-error" className="text-caption text-neg">
              {e.email}
            </span>
          )}
        </div>
        <div className="grid gap-1.5">
          <label htmlFor="password" className="text-caption font-medium text-text-2">
            Password
          </label>
          <Input
            id="password"
            name="password"
            type="password"
            autoComplete="current-password"
            aria-invalid={e.password ? true : undefined}
            aria-describedby={e.password ? "password-error" : undefined}
            className="h-10"
          />
          {e.password && (
            <span id="password-error" className="text-caption text-neg">
              {e.password}
            </span>
          )}
        </div>
        <Button type="submit" size="lg" className="h-10" disabled={pending}>
          {pending && <Loader2 className="size-4 animate-spin" aria-hidden />}
          {pending ? "Signing in…" : "Sign in"}
        </Button>
      </form>

      <div className="flex items-center gap-3 text-caption text-subtle" aria-hidden>
        <span className="h-px flex-1 bg-border" />
        or
        <span className="h-px flex-1 bg-border" />
      </div>

      <form action={signInWithSso}>
        <input type="hidden" name="next" value={next} />
        <Button type="submit" variant="outline" size="lg" className="h-10 w-full">
          <KeyRound className="size-4" aria-hidden /> Continue with SSO
        </Button>
      </form>
    </div>
  );
}
