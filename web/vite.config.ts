/// <reference types="vitest/config" />
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";
import { VitePWA } from "vite-plugin-pwa";

// The PWA is served under /app/ by FastAPI (same site as the API, so the refresh cookie works).
// In dev, Vite serves it and forwards API paths to uvicorn on port 8001.
const API = "http://localhost:8001";
const apiPaths = ["/auth", "/admin", "/sessions", "/students", "/parents", "/invites", "/reports"];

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
        navigateFallbackDenylist: [/^\/(auth|admin|sessions|students|parents|invites|reports)\//],
        runtimeCaching: [],
      },
    }),
  ],
  server: {
    port: 5173,
    proxy: Object.fromEntries(apiPaths.map((p) => [p, { target: API, changeOrigin: false }])),
  },
  test: {
    environment: "jsdom",
    setupFiles: ["src/test-setup.ts"],
  },
});
