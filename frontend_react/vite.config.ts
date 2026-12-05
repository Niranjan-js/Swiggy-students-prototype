import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  build: {
    outDir: "dist",
    assetsDir: "chunks",
    emptyOutDir: true,
  },
  server: {
    port: 5173,
    proxy: {
      "/auth": "http://127.0.0.1:8000",
      "/users": "http://127.0.0.1:8000",
      "/nutrition": "http://127.0.0.1:8000",
      "/circles": "http://127.0.0.1:8000",
      "/group-orders": "http://127.0.0.1:8000",
      "/events": "http://127.0.0.1:8000",
      "/forecast": "http://127.0.0.1:8000",
      "/rewards": "http://127.0.0.1:8000",
      "/swiggy": "http://127.0.0.1:8000",
      "/ai": "http://127.0.0.1:8000",
      "/ml": "http://127.0.0.1:8000",
      "/demo": "http://127.0.0.1:8000",
      "/health": "http://127.0.0.1:8000",
      "/ws": {
        target: "ws://127.0.0.1:8000",
        ws: true,
      },
    },
  },
});
