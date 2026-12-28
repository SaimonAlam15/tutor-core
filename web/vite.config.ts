/// <reference types="vitest/config" />
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";
import { VitePWA } from "vite-plugin-pwa";
import { API_PATHS } from "./src/apiPaths";

// The PWA is served under /app/ by FastAPI (same site as the API, so the refresh cookie works).
// In dev, Vite serves it and forwards API paths to uvicorn on port 8001 (in Docker, API_URL).
declare const process: { env: Record<string, string | undefined> }; // no Node types in this project
const API = process.env.API_URL ?? "http://localhost:8001";

export default defineConfig({
  base: "/app/",
  plugins: [
    react(),
    VitePWA({
      registerType: "autoUpdate",
      manifest: {
        name: "Tutor",
        short_name: "Tutor",
        start_url: "/app/",
        scope: "/app/",
        display: "standalone",
        background_color: "#ffffff",
        theme_color: "#1f4e79",
        icons: [{ src: "icon.svg", sizes: "any", type: "image/svg+xml", purpose: "any" }],
      },
      workbox: {
        // never cache API responses: flags and sessions are sensitive and must be fresh
        navigateFallback: "/app/index.html",
        navigateFallbackDenylist: API_PATHS.map((p) => new RegExp(`^${p}/`)),
        runtimeCaching: [],
      },
    }),
  ],
  server: {
    port: 5173,
    proxy: Object.fromEntries(API_PATHS.map((p) => [p, { target: API, changeOrigin: false }])),
  },
  test: {
    environment: "jsdom",
    setupFiles: ["src/test-setup.ts"],
  },
});
