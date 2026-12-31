import { defineConfig } from 'vitest/config'
import { loadEnv } from 'vite'
import react from '@vitejs/plugin-react'

function localApiProxy(mode: string) {
  const { ORAF_DEV_API_ORIGIN } = loadEnv(mode, '.', 'ORAF_DEV_API_ORIGIN')
  const target = ORAF_DEV_API_ORIGIN ?? 'http://127.0.0.1:8000'
  return { '/api/': target, '/health/': target }
}

export default defineConfig(({ mode }) => ({
  plugins: [react()],
  server: { proxy: localApiProxy(mode) },
  test: {
    environment: 'jsdom',
    css: true,
    setupFiles: ['./src/test/setup.ts'],
    clearMocks: true,
  },
  build: {
    rolldownOptions: {
      output: {
        codeSplitting: {
          minSize: 12000,
          maxSize: 440000,
          groups: [
            { name: 'charts', test: /node_modules\/(recharts|victory-vendor|d3-[^/]+)\// },
            { name: 'react-vendor', test: /node_modules\/(react|react-dom|react-router|scheduler)\// },
            { name: 'icons', test: /node_modules\/lucide-react\// },
          ],
        },
      },
    },
  },
}))
