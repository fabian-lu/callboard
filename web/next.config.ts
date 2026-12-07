import type { NextConfig } from "next";

// The browser talks to one origin; /api, /cal and /calendar.ics are forwarded to the FastAPI service.
// /api/copilotkit is a Next route itself; the API rewrites are fallbacks so it wins.
const API_URL = process.env.API_URL || "http://127.0.0.1:8100";

const nextConfig: NextConfig = {
  output: "standalone",
  devIndicators: false, // no Next.js badge in the corner during development
  experimental: {
    proxyClientMaxBodySize: "40mb",
    proxyTimeout: 60_000,
  },
  turbopack: {
    rules: {
      "*.css": { loaders: ["@tailwindcss/turbopack"], as: "*.css" },
    },
  },
  async rewrites() {
    return {
      beforeFiles: [],
      afterFiles: [],
      // fallback runs after Next's own dynamic routes, so /api/copilotkit/* stays with Next
      fallback: [
        { source: "/api/:path*", destination: `${API_URL}/api/:path*` },
        { source: "/cal/:path*", destination: `${API_URL}/cal/:path*` },
        { source: "/calendar.ics", destination: `${API_URL}/calendar.ics` },
      ],
    };
  },
};

export default nextConfig;
