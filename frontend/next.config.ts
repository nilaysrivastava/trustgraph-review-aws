import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  // Every page is static and talks to the API from the browser. Security headers are set by the host: infra/template.yaml, WebApp.
  output: "export",
  reactStrictMode: true,
  allowedDevOrigins: ["127.0.0.1"],
};

export default nextConfig;
