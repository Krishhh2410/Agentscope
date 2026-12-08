import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
// /v1 calls go to the FastAPI server running in Docker
export default defineConfig({ plugins: [react()], server: { port: 5173, proxy: { "/v1": "http://localhost:8000" } } });
