import type { NextConfig } from "next";

// Files ending in .dev.tsx are pages only in development (the Dalil mascot preview); the production build has no such route.
const isDev = process.env.NODE_ENV === "development";

const nextConfig: NextConfig = {
  pageExtensions: isDev ? ["dev.tsx", "tsx", "ts", "jsx", "js"] : ["tsx", "ts", "jsx", "js"],
  cacheComponents: true,
  partialPrefetching: true,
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

export default nextConfig;
