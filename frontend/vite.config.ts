/// <reference types="vitest/config" />
/// <reference types="node" />
import { fileURLToPath } from 'node:url';
import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
import tailwindcss from '@tailwindcss/vite';

// /contracts лежит в корне репозитория рядом с /frontend (паспорт, раздел 5) и остаётся источником истины:
// схемы, реестры и примеры читаются оттуда, а не копируются во фронтенд.
const contracts = fileURLToPath(new URL('../contracts', import.meta.url));

export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: { alias: { '@contracts': contracts } },
  server: { port: 5173, fs: { allow: ['.', contracts] } },
  test: {
    environment: 'jsdom',
    setupFiles: ['./src/test/setup.ts'],
    css: false,
    // Больше двух параллельных jsdom-воркеров на машине автора падают при старте (exit 134).
    maxWorkers: 2,
    testTimeout: 20000,
  },
});
