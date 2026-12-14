// Unit tests for the Worker-side code (src/site). Its own config, so the Cloudflare and Start plugins of vite.config.ts
// are not loaded for tests: the site renderer and handler are plain functions over plain objects.
import { defineConfig } from 'vitest/config'

export default defineConfig({
  test: { include: ['test/**/*.test.ts'], environment: 'node' },
})
