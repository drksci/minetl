// TanStack Start on one Cloudflare Worker (the apps/web pattern): Cloudflare, then Start, then React, then Tailwind.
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

// drksci.com sends only drksci.com/dossier/minetl* to this Worker (wrangler.jsonc); any other path is the host
// site's. So everything the browser asks this app for, built files and server functions alike, sits under it.
export const mount = 'dossier/minetl'
export const start = { server: { entry: 'server.ts' }, serverFns: { base: `/${mount}/_serverFn` } }

export default defineConfig({
  resolve: { alias: { '@': fileURLToPath(new URL('./src', import.meta.url)) } },
  define: { __BUILD_COMMIT__: JSON.stringify(commit) },
  build: { assetsDir: `${mount}/_app` },
  plugins: [
    cloudflare({ viteEnvironment: { name: 'ssr' } }),
    tanstackStart(start),
    viteReact(),
    tailwindcss(),
  ],
})
