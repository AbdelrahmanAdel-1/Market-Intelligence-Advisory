"use client";

import { useTranslations } from "next-intl";
import { NAME_MAX, PASSWORD_MAX, PASSWORD_MIN, TEXT_MAX } from "./rules";

/**
 * The shared rules (lib/auth/rules.ts) and oauthError() give English messages, because the auth server uses them too.
 * The forms show them through this map, so each one has a stable translation key in messages/*.json.
 */
const KEYS: Record<string, [string, Record<string, number>?]> = {
  "Enter your email address.": ["err.emailRequired"],
  "Enter a valid email address, such as you@example.com.": ["err.invalidEmail"],
  [`Use at least ${PASSWORD_MIN} characters.`]: ["err.passwordMin", { n: PASSWORD_MIN }],
  [`Use at most ${PASSWORD_MAX} characters.`]: ["err.textMax", { n: PASSWORD_MAX }],
  [`Use at most ${NAME_MAX} characters.`]: ["err.textMax", { n: NAME_MAX }],
  [`Use at most ${TEXT_MAX} characters.`]: ["err.textMax", { n: TEXT_MAX }],
  "Enter your full name.": ["err.nameRequired"],
  "Enter your password.": ["err.passwordRequired"],
  "Confirm your password.": ["err.confirmRequired"],
  "The passwords don't match.": ["err.mismatch"],
  "Google sign-in was cancelled. You can try again, or use your email and password.": ["err.googleCancelled"],
  "This email already has an account with a password. Sign in with your password instead.": ["err.googleLinked"],
  "Google sign-in isn't set up on this server yet. Use your email and password for now.": ["err.googleNotSetUp"],
  "Google sign-in didn't finish. Please try again.": ["err.googleUnfinished"],
};

/** Translate a known auth message; anything else (a server's own text) is shown as it came. */
export function useAuthMessage() {
  const t = useTranslations("auth");
  return (message: string | undefined) => {
    if (!message) return message ?? "";
    const hit = KEYS[message];
    return hit ? t(hit[0], hit[1]) : message;
  };
}

/** Translate every value of a field-errors object. */
export function useFieldErrors() {
  const tr = useAuthMessage();
  return <K extends string>(errors: Partial<Record<K, string>>) =>
    Object.fromEntries(Object.entries(errors).map(([k, v]) => [k, tr(v as string)])) as Partial<Record<K, string>>;
}
