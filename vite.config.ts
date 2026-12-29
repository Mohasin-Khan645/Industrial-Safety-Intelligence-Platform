import { defineConfig } from 'vitest/config'
import react from '@vitejs/plugin-react'

export default defineConfig({
  plugins: [react()],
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
})
