import type { NextConfig } from "next";

const isDev = process.env.NODE_ENV === "development";

// Production is a static export that FastAPI serves from the same origin.
// In development, /api is proxied to a backend on port 8080. Compression is off
// there because it would hold back the price stream.
const config: NextConfig = isDev
  ? {
      compress: false,
      rewrites: async () => [
        { source: "/api/:path*", destination: "http://127.0.0.1:8080/api/:path*" },
      ],
    }
  : { output: "export" };

export default config;
