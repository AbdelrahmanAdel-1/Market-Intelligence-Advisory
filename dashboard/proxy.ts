import { getSessionCookie } from "better-auth/cookies";
import { NextResponse, type NextRequest } from "next/server";

/**
 * First, fast gate: no session cookie → sign-in. After signing in, everyone starts on Overview.
 * This only sees that a cookie exists. The real check is on the server (lib/auth/session.ts) in the
 * dashboard layout, so an expired or forged cookie never shows a page.
 */
const PUBLIC = ["/sign-in", "/sign-up"];

export function proxy(request: NextRequest) {
  if (PUBLIC.includes(request.nextUrl.pathname) || getSessionCookie(request)) return NextResponse.next();
  return NextResponse.redirect(new URL("/sign-in", request.url));
}

export const config = {
  // Pages only: not the auth API, Next.js assets, or files with an extension (icons, images).
  matcher: ["/((?!api/|_next/|.*\\..*).*)"],
};
