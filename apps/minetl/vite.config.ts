// TanStack Start on one Cloudflare Worker (the apps/web pattern): Cloudflare, then Start, then React, then Tailwind.
// The production route is drksci.com/dossier/minetl*, so every built file lives under that prefix.
import { execSync } from 'node:child_process'
import { fileURLToPath, URL } from 'node:url'
import { defineConfig } from 'vite'
import { tanstackStart } from '@tanstack/react-start/plugin/vite'
import { cloudflare } from '@cloudflare/vite-plugin'
import viteReact from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'

const commit = (() => {
  try { return execSync('git rev-parse --short=12 HEAD').toString().trim() } catch { return 'dev' }
})()

export default defineConfig({
  resolve: { alias: { '@': fileURLToPath(new URL('./src', import.meta.url)) } },
  define: { __BUILD_COMMIT__: JSON.stringify(commit) },
  build: { assetsDir: 'dossier/minetl/_app' },
  plugins: [
    cloudflare({ viteEnvironment: { name: 'ssr' } }),
    tanstackStart({ server: { entry: 'server.ts' } }),
    viteReact(),
    tailwindcss(),
  ],
})
