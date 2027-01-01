import type { NextConfig } from "next";
import createNextIntlPlugin from "next-intl/plugin";

const withNextIntl = createNextIntlPlugin("./i18n/request.ts");

// Files ending in .dev.tsx are pages only in development (the Dalil mascot preview); the production build has no such route.
const isDev = process.env.NODE_ENV === "development";

const nextConfig: NextConfig = {
  pageExtensions: isDev ? ["dev.tsx", "tsx", "ts", "jsx", "js"] : ["tsx", "ts", "jsx", "js"],
  // No cacheComponents: every page is rendered per request, so <html lang dir> and all text follow the
  // language cookie on the first paint (no flash of the wrong language). No page uses "use cache".
  // 90 for the sign-in background, so its dark gradients stay smooth; 75 is the default elsewhere.
  images: { qualities: [75, 90] },
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
};

export default withNextIntl(nextConfig);
