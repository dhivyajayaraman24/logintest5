import react from '@vitejs/plugin-react';
import { defineConfig } from 'vite';
import proxyRoutes from './viteProxy.config.cjs';

export default defineConfig({
  plugins: [react()],
  server: {
    proxy: proxyRoutes,
  },
  preview: {
    proxy: proxyRoutes,
  },
});
