import { readFileSync } from 'node:fs'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

const { version } = JSON.parse(readFileSync(new URL('./package.json', import.meta.url), 'utf-8')) as { version: string }

// Tauri 가 띄우는 고정 포트(1420). 브라우저 개발 모드에서는 /api 를 파이썬 사이드카(8818)로 넘긴다.
export default defineConfig({
  plugins: [react()],
  define: { __APP_VERSION__: JSON.stringify(version) },
  clearScreen: false,
  server: {
    port: Number(process.env.EDGE_VITE_PORT || 1420),
    strictPort: true,
    proxy: {
      '/api': { target: `http://127.0.0.1:${process.env.EDGE_STUDIO_API_PORT || 8818}`, changeOrigin: true },
    },
  },
  envPrefix: ['VITE_', 'TAURI_'],
  build: {
    target: 'es2022',
    sourcemap: false,
  },
})
