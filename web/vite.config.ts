import react from '@vitejs/plugin-react';
import { defineConfig, type Plugin } from 'vite';
import brand from '../vericlaim/brand.json';

// The app name comes from vericlaim/brand.json (one place for Python and the web app).
const APP_NAME: string = brand.app_name;

function appName(): Plugin {
  return { name: 'app-name', transformIndexHtml: (html) => html.replaceAll('%APP_NAME%', APP_NAME) };
}

// Dev server: http://localhost:5173 with the API proxied to `python -m vericlaim serve` on :8000.
// Build: web/dist, served by FastAPI at / (python -m vericlaim serve).
export default defineConfig({
  plugins: [react(), appName()],
  server: {
    host: '127.0.0.1',
    port: 5173,
    proxy: { '/api': 'http://127.0.0.1:8000' },
    fs: { allow: ['..'] }, // web/src/brand.ts imports ../vericlaim/brand.json
  },
  build: {
    outDir: 'dist',
    emptyOutDir: true,
    chunkSizeWarningLimit: 3000,
    sourcemap: false,
  },
  css: { preprocessorOptions: { scss: { quietDeps: true, silenceDeprecations: ['mixed-decls', 'import', 'global-builtin'] } } },
});
