import "server-only";
import { headers } from "next/headers";
import { connection } from "next/server";
import { redirect } from "next/navigation";
import { cache } from "react";
import { auth } from "./server";

/**
 * The current session, checked against the database once per request. Null when signed out or expired.
 * connection() marks this as request-time work: Better Auth may refresh the session with random ids,
 * which Next refuses to run during prerendering.
 */
export const getSession = cache(async () => {
  await connection();
  return auth.api.getSession({ headers: await headers() });
});

/** The session, or "down" when the session store (our PostgreSQL) cannot be reached. */
async function sessionOrDown() {
  // Outside the try: during prerendering connection() rejects on purpose, and that must reach Next.
  await connection();
  try {
    return await getSession();
  } catch (e) {
    console.error("Session lookup failed; is the database running?", e instanceof Error ? e.message : e);
    return "down" as const;
  }
}

/** Shown on sign-in and sign-up when the session store is down, instead of a broken page. */
export const AUTH_DOWN =
  "Sign-in is unavailable: the database is not reachable. Start the app with scripts\\start_app.ps1 (or the database alone with docker compose up -d db), then reload this page.";

/** Pages that need a user: send everyone else to sign-in (afterwards they start on Overview). */
export async function requireUser() {
  const session = await sessionOrDown();
  if (!session || session === "down") redirect("/sign-in");
  return session.user;
}

/** Sign-in and sign-up: a signed-in user goes to Overview instead. Returns the notice to show when sign-in cannot work. */
export async function redirectIfSignedIn(): Promise<string | undefined> {
  const session = await sessionOrDown();
  if (session === "down") return AUTH_DOWN;
  if (session) redirect("/");
}
