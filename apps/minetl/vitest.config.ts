import { fileURLToPath, URL } from 'node:url'
import { defineConfig } from 'vitest/config'
import viteReact from '@vitejs/plugin-react'

// Fast tier only: plain functions and server-rendered React, no Workers runtime.
export default defineConfig({
  plugins: [viteReact()],
  resolve: { alias: { '@': fileURLToPath(new URL('./src', import.meta.url)) } },
  define: { __BUILD_COMMIT__: JSON.stringify('test') },
  test: { include: ['test/**/*.test.{ts,tsx}'], environment: 'node' },
})
