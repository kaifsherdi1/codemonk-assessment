import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    port: 5173,
    // Every /api call goes to the FastAPI backend, so no backend URL is hard-coded in the app.
    proxy: { '/api': { target: 'http://localhost:8000', changeOrigin: true } },
  },
})
