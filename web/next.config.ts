import path from "path";
import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  // Monorepo: trace files from repo root (avoids wrong workspace root when parent dirs have other lockfiles).
  outputFileTracingRoot: path.join(__dirname, ".."),
};

export default nextConfig;
