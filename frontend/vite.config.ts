import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

export default defineConfig({
  plugins: [react()],
  server: {
    port: 3000,
    proxy: {
      '/audio': 'http://localhost:8000',
      '/transcript': 'http://localhost:8000',
      '/analyze': 'http://localhost:8000',
      '/coach': 'http://localhost:8000',
      '/health': 'http://localhost:8000',
    }
  }
})
