import { networkInterfaces } from "node:os";
import type { NextConfig } from "next";

// Where the Python backend (FastAPI) runs. The browser never calls it directly: it calls
// /api/* on this same site and Next.js forwards the request. One origin means no CORS
// problems, whether the page is opened as localhost, 127.0.0.1 or the machine's network IP.
// Trailing slashes are dropped: "https://x.onrender.com/" would otherwise become "//api/...", a 404.
const BACKEND_URL = (process.env.BACKEND_URL ?? "http://127.0.0.1:8000").trim().replace(/\/+$/, "");

// The dev server only accepts its own hostnames by default; also allow 127.0.0.1 and this
// machine's LAN addresses (the "Network:" URL Next prints at start-up).
const lanAddresses = Object.values(networkInterfaces())
  .flat()
  .filter((a) => a && a.family === "IPv4" && !a.internal)
  .map((a) => a!.address);

const nextConfig: NextConfig = {
  devIndicators: false,   // no floating "N" badge over the sidebar
  allowedDevOrigins: ["127.0.0.1", "localhost", ...lanAddresses],
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${BACKEND_URL}/api/:path*` }];
  },
};

export default nextConfig;
