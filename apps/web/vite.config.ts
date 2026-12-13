// docs/SPEC-APP.md section 4. The order of the plugins matters: Cloudflare, then Start, then React.
import { existsSync, readFileSync } from 'node:fs'
import { defineConfig } from 'vite'
import { tanstackStart } from '@tanstack/react-start/plugin/vite'
import { cloudflare } from '@cloudflare/vite-plugin'
import viteReact from '@vitejs/plugin-react'

// The first pages of the index hierarchy are prerendered (docs/SPEC-APP.md section 3a): their slugs are
// written by `python -m ama.pages`. Later pages and every site are rendered by the Worker on request.
const slugsFile = new URL('./public/dossier-ama-assets/data/pages/slugs.json', import.meta.url)
const firstPages: string[] = existsSync(slugsFile) ? JSON.parse(readFileSync(slugsFile, 'utf8')).static : []

export default defineConfig({
  build: {
    // D69: every built file under one reserved segment, content-hashed (served immutable by _headers)
    assetsDir: 'dossier-ama-assets/_app',
  },
  plugins: [
    cloudflare({ viteEnvironment: { name: 'ssr' } }),
    tanstackStart({
      prerender: {
        enabled: true,
        // D69: /dossier-ama -> dossier-ama.html, never /dossier-ama/index.html
        autoSubfolderIndex: false,
        autoStaticPathsDiscovery: false,
        crawlLinks: false,
        failOnError: true,
        // the Worker only ever receives /dossier-ama* (production routes); / belongs to drksci.com
        filter: ({ path }) => path.startsWith('/dossier-ama'),
      },
      pages: [{ path: '/dossier-ama' }, ...firstPages.map((s) => ({ path: `/dossier-ama-${s}` }))],
    }),
    viteReact(),
  ],
})
