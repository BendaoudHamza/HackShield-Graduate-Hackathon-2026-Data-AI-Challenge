import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

// The root `.env` is shared with the backend; only `VITE_*` variables reach the browser.
export default defineConfig({
  plugins: [react(), tailwindcss()],
  envDir: "..",
  server: { port: 5173, strictPort: true },
  test: {
    environment: "jsdom",
    globals: true,
    setupFiles: ["./src/test/setup.ts"],
    css: false,
  },
});
