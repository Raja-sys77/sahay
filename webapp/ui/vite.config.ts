import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// Built files go to webapp/dist, served by webapp/server.py (also on the offline Jetson).
// `npm run dev` proxies API calls to a running server on :8765.
export default defineConfig({
  plugins: [react()],
  base: "/",
  build: { outDir: "../dist", emptyOutDir: true, assetsDir: "assets", sourcemap: false, chunkSizeWarningLimit: 900 },
  server: {
    port: 5173,
    proxy: {
      "/api": { target: "http://127.0.0.1:8765", changeOrigin: false },
      "/video": { target: "http://127.0.0.1:8765", changeOrigin: false },
    },
  },
});
