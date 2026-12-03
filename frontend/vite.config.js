import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// The app is served under /lotwise/. In development, API calls go to the Flask backend on port 5050.
export default defineConfig({
  base: "/lotwise/",
  plugins: [react()],
  server: { port: 5173, proxy: { "/lotwise/api": "http://localhost:5050" } },
});
