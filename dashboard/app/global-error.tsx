"use client";

/**
 * Last-resort boundary for errors in the root layout. It renders its own document without
 * the global stylesheet, so it carries minimal inline styles in the dark brand palette.
 */
export default function GlobalError({ retry }: { error: unknown; retry: () => void }) {
  return (
    <html lang="en">
      <body style={{ margin: 0, minHeight: "100dvh", display: "grid", placeItems: "center", background: "#0e0e14", color: "#e6e6ee", fontFamily: "system-ui, sans-serif" }}>
        <title>Something went wrong · Market Intelligence & Advisory</title>
        <main style={{ maxWidth: 420, padding: 24, textAlign: "center" }}>
          <h1 style={{ fontSize: 22, margin: "0 0 8px", color: "#ffffff" }}>Something went wrong</h1>
          <p style={{ margin: "0 0 20px", color: "#9a9ab0", lineHeight: 1.5 }}>The app couldn’t start this page. Try again, or reload in a moment.</p>
          <button
            type="button"
            onClick={() => retry()}
            style={{ background: "#4652e0", color: "#ffffff", border: 0, borderRadius: 8, padding: "8px 14px", fontSize: 14, fontWeight: 600, cursor: "pointer" }}
          >
            Try again
          </button>
        </main>
      </body>
    </html>
  );
}
