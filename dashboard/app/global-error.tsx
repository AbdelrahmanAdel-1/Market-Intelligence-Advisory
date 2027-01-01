"use client";

/**
 * Last-resort boundary for errors in the root layout. It renders its own document without
 * the global stylesheet, so it carries minimal inline styles in the dark brand palette.
 */
export default function GlobalError({ retry }: { error: unknown; retry: () => void }) {
  // The root layout (and with it the language provider) failed, so the language comes straight from its cookie.
  const ar = typeof document !== "undefined" && /(?:^|;\s*)locale=ar(?:;|$)/.test(document.cookie);
  const t = (en: string, arText: string) => (ar ? arText : en);
  return (
    <html lang={ar ? "ar" : "en"} dir={ar ? "rtl" : "ltr"}>
      <body style={{ margin: 0, minHeight: "100dvh", display: "grid", placeItems: "center", background: "#0e0e14", color: "#e6e6ee", fontFamily: "system-ui, sans-serif" }}>
        <title>{t("Something went wrong · Market Intelligence & Advisory", "حدث خطأ · Market Intelligence & Advisory")}</title>
        <main style={{ maxWidth: 420, padding: 24, textAlign: "center" }}>
          <h1 style={{ fontSize: 22, margin: "0 0 8px", color: "#ffffff" }}>{t("Something went wrong", "حدث خطأ")}</h1>
          <p style={{ margin: "0 0 20px", color: "#9a9ab0", lineHeight: 1.5 }}>{t("The app couldn’t start this page. Try again, or reload in a moment.", "تعذّر على التطبيق فتح هذه الصفحة. حاول مرة أخرى، أو أعد التحميل بعد قليل.")}</p>
          <button
            type="button"
            onClick={() => retry()}
            style={{ background: "#4652e0", color: "#ffffff", border: 0, borderRadius: 8, padding: "8px 14px", fontSize: 14, fontWeight: 600, cursor: "pointer" }}
          >
            {t("Try again", "حاول مرة أخرى")}
          </button>
        </main>
      </body>
    </html>
  );
}
