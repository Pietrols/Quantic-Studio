import { defineConfig } from "vitest/config";
import react from "@vitejs/plugin-react";
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    strictPort: true,
    proxy: {
      "/api": "http://127.0.0.1:8765",
      "/health": "http://127.0.0.1:8765",
    },
  },
  // The start page is the power workbench. classic.html holds the first workspace with solar PV and PLC, and stays until the audit of
  // WP-3.59 has passed. power.html only leads old bookmarks to the start page.
  build: { rollupOptions: { input: ["index.html", "classic.html", "power.html"] } },
  test: {
    environment: "jsdom",
    include: ["tests/**/*.test.{ts,tsx}"],
    setupFiles: ["tests/setup.ts"],
  },
});
