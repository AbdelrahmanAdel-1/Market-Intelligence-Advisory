"use client";

import { useState } from "react";
import { Loader2 } from "lucide-react";
import { authClient } from "@/lib/auth/client";

/**
 * "Continue with Google", shared by sign-in and sign-up. The OAuth flow runs through our server
 * (/api/auth/sign-in/social → Google → /api/auth/callback/google), then lands on Overview. Errors come back to `errorPath`.
 *
 * The logo is Google's official dark-theme "G" icon from the Sign in with Google asset pack
 * (public/brand/google-g-dark.svg, unchanged). The file is a 40px icon tile with the G in its central
 * 20px; the button shows that centre only, at its native size, on Google's own dark fill (#131314).
 */
export function GoogleButton({ errorPath, enabled, onError }: { errorPath: string; enabled: boolean; onError: (message: string) => void }) {
  const [pending, setPending] = useState(false);

  const start = async () => {
    if (pending) return;
    if (!enabled) {
      onError("Google sign-in isn't set up on this server yet. Use your email and password for now.");
      return;
    }
    setPending(true);
    onError("");
    const { error } = await authClient.signIn.social({ provider: "google", callbackURL: "/", newUserCallbackURL: "/", errorCallbackURL: errorPath });
    // On success the browser is already leaving for Google; only failures to start come back here.
    if (error) {
      setPending(false);
      onError("Couldn't start Google sign-in. Check your connection and try again.");
    }
  };

  return (
    <button
      type="button"
      onClick={start}
      disabled={pending}
      aria-disabled={pending}
      className="inline-flex h-11 w-full items-center justify-center gap-2.5 rounded-lg border border-[#8E918F]/40 bg-[#131314] text-[14px] font-semibold text-[#E3E3E3] transition-colors hover:border-[#8E918F]/70 hover:bg-[#1B1B1D] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#7C86FF] disabled:cursor-wait"
    >
      <span className="relative grid size-5 shrink-0 place-items-center overflow-hidden" aria-hidden>
        {pending ? (
          <Loader2 className="size-4 animate-spin text-[#E3E3E3]" />
        ) : (
          // eslint-disable-next-line @next/next/no-img-element -- a fixed 40px official asset, cropped to its G; nothing to optimise.
          <img src="/brand/google-g-dark.svg" alt="" width={40} height={40} className="absolute top-1/2 left-1/2 size-10 max-w-none -translate-x-1/2 -translate-y-1/2" />
        )}
      </span>
      Continue with Google
    </button>
  );
}
