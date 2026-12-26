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

/** Pages that need a user: send everyone else to sign-in (afterwards they start on Overview). */
export async function requireUser() {
  const session = await getSession();
  if (!session) redirect("/sign-in");
  return session.user;
}

/** Sign-in and sign-up: a signed-in user goes to Overview instead. */
export async function redirectIfSignedIn() {
  if (await getSession()) redirect("/");
}
