import type { NextConfig } from "next";

const config: NextConfig = {
  output: "export", // plain files, no server
  trailingSlash: true, // so /leaderboard/ works on any static host
  devIndicators: false,
};

export default config;
