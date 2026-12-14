"use server";

import { cookies } from "next/headers";
import { redirect } from "next/navigation";
import { z } from "zod";

/**
 * Mock authentication (design-spec §3.10): any well-formed email and a non-empty password are
 * accepted and a demo session cookie is set. There is no user store and nothing is verified.
 */
const SESSION_COOKIE = "mia_session";
const WEEK = 60 * 60 * 24 * 7;

const Credentials = z.object({
  email: z.email({ error: "Enter an email address, such as analyst@firm.com." }),
  password: z.string().min(1, { error: "Enter a password. Any password works in this demo." }),
});

export interface SignInState {
  errors?: { email?: string; password?: string };
  email?: string;
}

/** Only same-site paths, so `?next=` can't send someone to another origin. */
function safeNext(raw: FormDataEntryValue | null): string {
  const next = typeof raw === "string" ? raw : "";
  return next.startsWith("/") && !next.startsWith("//") && !next.startsWith("/\\") && !next.startsWith("/sign-in") ? next : "/";
}

async function startSession(email: string) {
  (await cookies()).set(SESSION_COOKIE, email, { httpOnly: true, sameSite: "lax", path: "/", maxAge: WEEK, secure: process.env.NODE_ENV === "production" });
}

export async function signIn(_prev: SignInState, form: FormData): Promise<SignInState> {
  const email = String(form.get("email") ?? "").trim();
  const parsed = Credentials.safeParse({ email, password: form.get("password") ?? "" });
  if (!parsed.success) {
    const errors: SignInState["errors"] = {};
    for (const issue of parsed.error.issues) {
      const key = issue.path[0] as "email" | "password";
      errors[key] ??= issue.message;
    }
    return { errors, email };
  }
  await startSession(parsed.data.email);
  redirect(safeNext(form.get("next")));
}

export async function signInWithSso(form: FormData) {
  await startSession("sso@demo.example");
  redirect(safeNext(form.get("next")));
}

export async function signOut() {
  (await cookies()).delete(SESSION_COOKIE);
  redirect("/sign-in");
}
