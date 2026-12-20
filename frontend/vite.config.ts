import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  server: {
    host: "localhost",
    port: 5173,
    strictPort: true,
  },
  build: {
    rollupOptions: {
      output: {
        // Keep React/router/query in core vendor; let dynamic import() of LandingPage
        // keep Three.js / R3F / GSAP strictly out of index.html modulepreload.
        manualChunks(id) {
          if (id.includes("node_modules/recharts")) {
            return "charts";
          }
          if (
            id.includes("node_modules/react/") ||
            id.includes("node_modules/react-dom/") ||
            id.includes("node_modules/react-router") ||
            id.includes("node_modules/@tanstack/")
          ) {
            return "vendor-core";
          }
          return undefined;
        },
      },
    },
  },
});