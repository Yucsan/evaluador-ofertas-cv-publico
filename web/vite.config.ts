import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

// En desarrollo, Vite (5173) reenvía /api a FastAPI (solo 127.0.0.1). La web compilada va en dist/.
export default defineConfig({
  plugins: [react()],
  server: { host: "127.0.0.1", port: 5173, proxy: { "/api": "http://127.0.0.1:8000" } },
  test: { environment: "jsdom", globals: false, include: ["src/**/*.test.{ts,tsx}", "demo/**/*.test.ts"] },
});
