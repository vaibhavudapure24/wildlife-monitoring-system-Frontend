import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
import path from 'path';

export default defineConfig({
  plugins: [react()],
  resolve: {
    alias: {
      '@': path.resolve(__dirname, './src'),
      '@gcs': path.resolve(__dirname, './src/gcs'),
    },
  },
  server: {
    port: 5173,
    host: '0.0.0.0',
  },
});
