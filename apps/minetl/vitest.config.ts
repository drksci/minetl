import { defineConfig } from 'vitest/config'

// Fast tier only: plain functions over plain objects, no Workers runtime.
export default defineConfig({ test: { include: ['test/**/*.test.ts'], environment: 'node' } })
