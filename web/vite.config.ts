import react from '@vitejs/plugin-react';
import { defineConfig } from 'vite';

// Dev server: http://localhost:5173 with the API proxied to `python -m vericlaim serve` on :8000.
// Build: web/dist, served by FastAPI at / (python -m vericlaim serve).
export default defineConfig({
  plugins: [react()],
  server: {
    host: '127.0.0.1',
    port: 5173,
    proxy: { '/api': 'http://127.0.0.1:8000' },
  },
  build: {
    outDir: 'dist',
    emptyOutDir: true,
    chunkSizeWarningLimit: 3000,
    sourcemap: false,
  },
  css: { preprocessorOptions: { scss: { quietDeps: true, silenceDeprecations: ['mixed-decls', 'import', 'global-builtin'] } } },
});
