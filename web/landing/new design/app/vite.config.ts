import path from "path"
import react from "@vitejs/plugin-react"
import { defineConfig } from "vite"

// https://vite.dev/config/
export default defineConfig({
  base: '/',
  plugins: [react()],
  server: {
    port: 3000,
    proxy: {
      // "Try the AI" demo — same-origin /demo in dev, forwarded to the API.
      "/demo": {
        target: "http://localhost:8000",
        changeOrigin: true,
      },
      // Tenant-portal API — same-origin in dev when VITE_API_URL is unset.
      "/businesses": {
        target: "http://localhost:8000",
        changeOrigin: true,
      },
      "/customer": {
        target: "http://localhost:8000",
        changeOrigin: true,
      },
      "/communications": {
        target: "http://localhost:8000",
        changeOrigin: true,
      },
      "/public": {
        target: "http://localhost:8000",
        changeOrigin: true,
      },
      "/analytics": {
        target: "http://localhost:8000",
        changeOrigin: true,
      },
      // Password reset (portal-branded page) + tenant settings reads.
      "/auth": {
        target: "http://localhost:8000",
        changeOrigin: true,
        bypass(req) {
          if (req.method === "GET" && req.url?.startsWith("/auth/magic")) return req.url
        },
      },
      // /subscribe page — plans catalog, checkout creation, subscription read.
      "/billing": {
        target: "http://localhost:8000",
        changeOrigin: true,
      },
      "/tenants": {
        target: "http://localhost:8000",
        changeOrigin: true,
      },
    },
  },
  resolve: {
    alias: {
      "@": path.resolve(__dirname, "./src"),
    },
    dedupe: ["react", "react-dom"],
  },
  // react-router's prebundled chunk inlines its own React copy (duplicate-
  // dispatcher crash at runtime); serve its raw ESM build instead.
  optimizeDeps: {
    exclude: ["react-router"],
    include: ["cookie", "set-cookie-parser"],
  },
});
