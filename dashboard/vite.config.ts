import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// `npm run dev` proxies /api to a running `evalkit dashboard` (default port 8765).
// `npm run build` writes into the Python package, so `pip install` users need no Node.
export default defineConfig({
  plugins: [react()],
  build: { outDir: "../evalkit/dashboard/static", emptyOutDir: true },
  server: { proxy: { "/api": "http://127.0.0.1:8765" } },
});
