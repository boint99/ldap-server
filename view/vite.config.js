import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      "/api": {
        target: "http://127.0.0.1:5000",
        changeOrigin: true,
      },
      // Swagger UI (chỉ dùng khi dev) — FastAPI phục vụ /docs, /redoc, /openapi.json
      "/docs": { target: "http://127.0.0.1:5000", changeOrigin: true },
      "/redoc": { target: "http://127.0.0.1:5000", changeOrigin: true },
      "/openapi.json": { target: "http://127.0.0.1:5000", changeOrigin: true },
    },
  },
  build: {
    outDir: "dist",
  },
  test: {
    environment: "jsdom",
    globals: true,
    include: ["src/**/*.test.{js,jsx}"],
  },
});
