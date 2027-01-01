/**
 * Dalil: browser → this route (checks the session) → FastAPI /v1/assistant/ask with a server-only secret.
 *
 * The browser never sees the secret or the API. The user is sent as an opaque key (an HMAC of the user id),
 * never an email or a name. Anything unexpected becomes the fixed "unavailable" message.
 * With "stream": true the API answers in NDJSON (a line per real step, then the result); it is passed through.
 */
import { createHmac } from "node:crypto";
import { headers } from "next/headers";
import { NextResponse, type NextRequest } from "next/server";
import { auth } from "@/lib/auth/server";

const BASE = process.env.API_BASE_URL ?? "http://localhost:8000";
const MAX_BODY = 16_000;
const TIMEOUT_MS = 70_000;
const ARABIC = /[\u0600-\u06FF]/;

const UNAVAILABLE = {
  en: "Dalil is unavailable right now. The rest of the dashboard still works.",
  ar: "دليل غير متاح حاليًا، وباقي لوحة المعلومات يعمل بشكل طبيعي.",
} as const;

function unavailable(lang: "en" | "ar", status = 503) {
  return NextResponse.json(
    { answer: { status: "unavailable", language: lang, intent: "none", text: UNAVAILABLE[lang], understood: [], points: [], table: null, stories: [], notes: [], sources: [], buttons: [], mascot: "error" }, query: null },
    { status, headers: { "cache-control": "no-store" } },
  );
}

export async function POST(request: NextRequest) {
  // Same-site only: the page itself calls this route.
  const origin = request.headers.get("origin");
  if (origin && origin !== request.nextUrl.origin) return NextResponse.json({ detail: "Forbidden." }, { status: 403 });

  let session;
  try {
    session = await auth.api.getSession({ headers: await headers() });
  } catch {
    return unavailable("en");
  }
  if (!session) return NextResponse.json({ detail: "Sign in to use Dalil." }, { status: 401 });

  const raw = await request.text();
  if (raw.length > MAX_BODY) return NextResponse.json({ detail: "Too large." }, { status: 413 });
  let body: { question?: unknown; action?: unknown; context?: unknown; previous?: unknown; conversation?: unknown; stream?: unknown };
  try {
    body = JSON.parse(raw);
  } catch {
    return NextResponse.json({ detail: "Invalid request." }, { status: 400 });
  }
  const question = typeof body.question === "string" ? body.question : undefined;
  const actionLang = typeof body.action === "object" && body.action && (body.action as { language?: unknown }).language === "ar";
  const lang = (question ? ARABIC.test(question) : actionLang) ? "ar" : "en";

  const secret = process.env.DALIL_API_SECRET;
  if (!secret || secret.length < 32) return unavailable(lang);
  const user = createHmac("sha256", secret).update(session.user.id).digest("base64url").slice(0, 32);

  let res: Response;
  try {
    res = await fetch(new URL("/v1/assistant/ask", BASE), {
      method: "POST",
      headers: { "content-type": "application/json", accept: "application/json, application/x-ndjson", "x-dalil-secret": secret },
      body: JSON.stringify({
        user,
        question,
        action: typeof body.action === "object" ? body.action : undefined,
        context: typeof body.context === "object" ? body.context : undefined,
        previous: typeof body.previous === "object" ? body.previous : undefined,
        // The last fixed reply's id and the unclear streak only (the API validates both). Never a name.
        conversation: typeof body.conversation === "object" ? body.conversation : undefined,
        stream: body.stream === true,
      }),
      cache: "no-store",
      // Stops when the user presses Stop (the browser aborts its request) or after the time limit.
      signal: AbortSignal.any([request.signal, AbortSignal.timeout(TIMEOUT_MS)]),
    });
  } catch {
    return unavailable(lang);
  }
  if (res.status === 200 && res.body && (res.headers.get("content-type") ?? "").includes("ndjson")) {
    return new Response(res.body, {
      status: 200,
      headers: { "content-type": "application/x-ndjson; charset=utf-8", "cache-control": "no-store, no-transform", "x-accel-buffering": "no" },
    });
  }
  if (res.status === 200 || res.status === 400 || res.status === 429) {
    try {
      return NextResponse.json(await res.json(), { status: res.status, headers: { "cache-control": "no-store" } });
    } catch {
      return unavailable(lang);
    }
  }
  if (res.status === 422) return NextResponse.json({ detail: "Invalid request." }, { status: 400 });
  return unavailable(lang);
}
