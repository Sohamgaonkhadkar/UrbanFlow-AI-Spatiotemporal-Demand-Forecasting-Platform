import path from "path";
import { fileURLToPath } from "url";
import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";
import { viteSingleFile } from "vite-plugin-singlefile";

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);

// https://vite.dev/config/
export default defineConfig({
  define: { __MODERN_EXPERIMENT__: process.env.VERCEL_ENV === "preview" || (!process.env.VERCEL_ENV && process.env.URBANFLOW_MODERN_EXPERIMENT === "1") },
  server: { proxy: { "/api": { target: process.env.URBANFLOW_DEV_API_TARGET || "http://127.0.0.1:8000", changeOrigin: true, rewrite: p => p.replace(/^\/api/, "") } } },
  plugins: [react(), tailwindcss(), viteSingleFile()],
  resolve: {
    alias: {
      "@": path.resolve(__dirname, "src"),
    },
  },
});
