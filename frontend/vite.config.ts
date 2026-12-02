import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'

export default defineConfig({
  plugins: [vue()],
  server: {
    // Editor/tooling temp files inside src make the watcher throw EBUSY and kill dev.
    watch: { ignored: ['**/.*.tmpdir/**', '**/*.tmp'] },
    proxy: {
      '/api': {
        target: 'http://127.0.0.1:8000',
        changeOrigin: true,
      },
    },
  },
})
