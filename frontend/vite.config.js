import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    // dev: talk to FastAPI. preview.py sets JHW_API=http://127.0.0.1:8000 (Node 17+ may resolve
    // "localhost" to ::1 while uvicorn listens on 127.0.0.1 only).
    proxy: { "/api": process.env.JHW_API || "http://localhost:8000" }
  }
});
