import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  output: "standalone",
  experimental: { middlewareClientMaxBodySize: "32mb" },
  async rewrites() {
    return [
      {
        source: "/portal-api/:path*",
        destination:
          (process.env.BACKEND_URL || "http://127.0.0.1:8000") +
          "/portal-api/:path*",
      },
    ];
  },
  async headers() {
    return [
      {
        source: "/portal-api/:path*",
        headers: [{ key: "Cache-Control", value: "private, no-store" }],
      },
    ];
  },
};
export default nextConfig;
