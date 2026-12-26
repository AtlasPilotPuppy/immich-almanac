import type { NextConfig } from "next";

// Plain files, served by `almanac serve`. No server of its own, so nothing here can hold a key or a photo.
const nextConfig: NextConfig = {
  output: "export",
  images: { unoptimized: true },
  // For `npm run dev`: the data comes from a page started with `almanac serve`.
  turbopack: { rules: { "*.css": { loaders: ["@tailwindcss/turbopack"], as: "*.css" } } },
};

export default nextConfig;
