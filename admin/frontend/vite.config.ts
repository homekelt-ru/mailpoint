import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

// Панель MailPoint раздаётся как SPA подпутём /admin/.
export default defineConfig({
  base: '/admin/',
  plugins: [react()],
  build: {
    outDir: 'dist',
    sourcemap: false,
    chunkSizeWarningLimit: 900,
  },
  server: {
    port: 5173,
    strictPort: false,
    // SPA-фолбэк для /admin/* обеспечивается appType: 'spa' (по умолчанию).
    appType: 'spa',
    proxy: {
      // API бэкенда во время разработки.
      '/admin/api': {
        target: 'http://localhost:8000',
        changeOrigin: true,
      },
    },
  },
  preview: {
    port: 4173,
  },
});
