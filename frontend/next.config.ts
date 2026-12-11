import type { NextConfig } from "next";

// All API calls go through the same origin (/api/v1/...) and are proxied to the
// FastAPI backend. No CORS, and the backend URL never reaches the browser.
const API_URL = process.env.VERICLAIM_API_URL ?? "http://127.0.0.1:8000";

const nextConfig: NextConfig = {
  reactCompiler: true,
  // keep the dev badge away from the sidebar footer (AXA credit)
  devIndicators: { position: "bottom-right" },
  // dev server only: also serve dev resources (chunks, HMR) to http://127.0.0.1:3001,
  // not just localhost; no effect on `next build` / `next start`
  allowedDevOrigins: ["127.0.0.1"],
  turbopack: {
    rules: {
      "*.css": { loaders: ["@tailwindcss/turbopack"], as: "*.css" },
    },
  },
  async rewrites() {
    // "fallback": tried only after every route of the app, dynamic ones included.
    // The review routes are served by app/api/v1/reviews/[...path]/route.ts, which
    // adds the review token on the server; everything else is proxied as is.
    return { beforeFiles: [], afterFiles: [], fallback: [{ source: "/api/v1/:path*", destination: `${API_URL}/api/v1/:path*` }] };
  },
  async headers() {
    return [
      {
        source: "/:path*",
        headers: [
          { key: "X-Content-Type-Options", value: "nosniff" },
          { key: "Referrer-Policy", value: "same-origin" },
          { key: "X-Frame-Options", value: "DENY" },
        ],
      },
    ];
  },
};

export default nextConfig;
