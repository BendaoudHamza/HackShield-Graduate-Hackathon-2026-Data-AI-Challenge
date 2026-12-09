import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  experimental: {
    serverActions: {
      // The intake portal forwards up to 32 MiB of attachments (the backend's request
      // limit). The default 1 MB would reject ordinary photos and recordings.
      bodySizeLimit: "33mb",
    },
  },
};

export default nextConfig;
