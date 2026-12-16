// docs/SPEC-APP.md section 4. The order of the plugins matters: Cloudflare, then Start, then React.
import { defineConfig } from 'vite'
import { tanstackStart } from '@tanstack/react-start/plugin/vite'
import { cloudflare } from '@cloudflare/vite-plugin'
import viteReact from '@vitejs/plugin-react'

export default defineConfig({
  build: {
    // D69: every built file under one reserved segment, content-hashed (served immutable by _headers)
    assetsDir: 'dossier-ama-assets/_app',
  },
  plugins: [
    cloudflare({ viteEnvironment: { name: 'ssr' } }),
    tanstackStart({
      server: { entry: 'server.ts' },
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
      // the landing page and the explorer's shell (the explorer itself starts in the browser)
      pages: [{ path: '/dossier-ama' }, { path: '/dossier-ama-explore' }],
    }),
    viteReact(),
  ],
})
