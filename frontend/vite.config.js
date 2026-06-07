import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'
import { resolve, dirname } from 'path'
import { fileURLToPath } from 'url'

const __dirname = dirname(fileURLToPath(import.meta.url))

export default defineConfig({
  plugins: [vue()],
  resolve: {
    alias: {
      '@': resolve(__dirname, 'src')
    }
  },
  server: {
    host: '127.0.0.1',
    port: 5173,
    // 静态资源仍建议走代理；API 默认已由 src/api/index.js 直连 Flask（见 VITE_API_BASE）
    proxy: {
      '/api': {
        target: process.env.VITE_FLASK_ORIGIN || 'http://127.0.0.1:5000',
        changeOrigin: true
      },
      '/static': {
        target: process.env.VITE_FLASK_ORIGIN || 'http://127.0.0.1:5000',
        changeOrigin: true
      },
      '/proxy': {
        target: process.env.VITE_FLASK_ORIGIN || 'http://127.0.0.1:5000',
        changeOrigin: true
      }
    }
  },
  build: {
    outDir: resolve(__dirname, '../backend/web/static/dist'),
    emptyOutDir: true
  }
})
