import type { NextConfig } from "next";

// Read at build time: rewrites are compiled into the build output.
const apiOrigin = process.env.API_ORIGIN ?? "http://127.0.0.1:8200";

const config: NextConfig = {
  // The browser only ever talks to this origin, so no CORS or cross-site cookies.
  async rewrites() {
    return [
      { source: "/healthz", destination: `${apiOrigin}/healthz` },
      { source: "/readyz", destination: `${apiOrigin}/readyz` },
      { source: "/api/:path*", destination: `${apiOrigin}/api/:path*` },
    ];
  },
};

export default config;
