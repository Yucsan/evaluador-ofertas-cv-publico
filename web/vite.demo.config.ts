import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// Demo pública (GitHub Pages): rutas relativas, para servirla desde cualquier carpeta.
export default defineConfig({
  root: "demo",
  base: "./",
  publicDir: "publico",
  plugins: [react()],
  server: { host: "127.0.0.1", port: 5174 },
  preview: { host: "127.0.0.1", port: 4174 },
  build: { outDir: "../dist-demo", emptyOutDir: true },
});
