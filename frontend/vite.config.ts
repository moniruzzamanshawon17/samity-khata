import { defineConfig, loadEnv } from "vite";
import react from "@vitejs/plugin-react";
import { VitePWA } from "vite-plugin-pwa";

// The backend has no CORS headers by default, so in development the browser talks to
// Vite only and Vite forwards /api/* to FastAPI (same origin, no CORS needed).
export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, ".", "");
  const target = env.VITE_API_PROXY_TARGET || "http://localhost:8002";
  return {
    plugins: [
      react(),
      // Installable app for collectors: works on the home screen, and the app
      // shell loads without a network (collections are queued in IndexedDB).
      VitePWA({
        registerType: "autoUpdate",
        includeAssets: ["favicon.ico", "favicon-32.png", "app-icon-192.png"],
        manifest: {
          name: "Samity Khata · সমিতি খাতা",
          short_name: "Samity Khata",
          description: "Ledger, loans and bylaws for savings samitis",
          lang: "bn",
          start_url: "/",
          display: "standalone",
          background_color: "#f4f7f5",
          theme_color: "#0E5A46",
          icons: [
            { src: "/app-icon-192.png", sizes: "192x192", type: "image/png" },
            { src: "/app-icon-512.png", sizes: "512x512", type: "image/png" },
            { src: "/app-icon-512.png", sizes: "512x512", type: "image/png", purpose: "maskable" },
          ],
        },
        workbox: {
          globPatterns: ["**/*.{js,css,html,svg,png,ico,woff2}"],
          navigateFallback: "/index.html",
          // Never cache API answers: money and balances must always be live.
          navigateFallbackDenylist: [/^\/api\//],
          runtimeCaching: [{ urlPattern: /\/api\//, handler: "NetworkOnly" }],
        },
      }),
    ],
    server: {
      port: 5173,
      proxy: { "/api": { target, changeOrigin: true } },
    },
    preview: {
      port: 4173,
      proxy: { "/api": { target, changeOrigin: true } },
    },
  };
});
