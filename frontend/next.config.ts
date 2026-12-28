import type { NextConfig } from "next";
import path from "node:path";

const nextConfig: NextConfig = {
  reactStrictMode: true,
  devIndicators: false,
  outputFileTracingRoot: path.join(__dirname),
  webpack: (config) => {
    // Prevent webpack from walking above frontend/node_modules into host user profile directories
    config.resolve.modules = [path.resolve(__dirname, "node_modules")];
    config.resolveLoader.modules = [path.resolve(__dirname, "node_modules")];
    return config;
  },
};

export default nextConfig;
