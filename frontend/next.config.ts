import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  async rewrites() {
    return [
      {
        source: "/api/monitor/:path*",
        destination: `${process.env.MONITOR_API_URL || "http://localhost:8003"}/:path*`,
      },
      {
        source: "/api/scraping/:path*",
        destination: `${process.env.SCRAPING_API_URL || "http://localhost:8001"}/:path*`,
      },
      {
        source: "/api/crawler/:path*",
        destination: `${process.env.CRAWLER_API_URL || "http://localhost:8002"}/:path*`,
      },
    ];
  },
};

export default nextConfig;
