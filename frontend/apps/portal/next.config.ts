import type { NextConfig } from "next";

// Public portal: calls only the public API (INV-3, ADR 0003).
// The standalone output (used by the image, DEPLOYMENT.md §4) needs symlinks, which Windows
// refuses without developer mode: it is only enabled on Linux (CI and Docker builds).
const config: NextConfig = {
  ...(process.platform === "win32" ? {} : { output: "standalone" as const }),
  poweredByHeader: false,
  reactStrictMode: true,
  transpilePackages: ["@kimoko/api-public", "@kimoko/i18n", "@kimoko/ui"],
};

export default config;
