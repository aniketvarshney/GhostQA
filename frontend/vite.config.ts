import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import tailwind from '@tailwindcss/vite'

const target = process.env.GHOSTQA_API_TARGET || 'http://127.0.0.1:8000'
const proxy = Object.fromEntries(['/api', '/health', '/docs', '/openapi.json'].map(path => [path, target]))

export default defineConfig({
  plugins: [react(), tailwind()],
  server: { proxy },
  preview: { proxy },
  build: {
    rollupOptions: {
      output: { manualChunks: { charts: ['recharts'] } },
    },
  },
})
