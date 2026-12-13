// SPIKE ONLY. See docs/SPEC-APP.md section 9.
import { defineConfig } from 'vite'
import { tanstackStart } from '@tanstack/react-start/plugin/vite'
import { cloudflare } from '@cloudflare/vite-plugin'
import viteReact from '@vitejs/plugin-react'

export default defineConfig({
  build: {
    // D69: every static file under one reserved segment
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
        // the Worker only ever receives /dossier-ama* (production routes); / belongs to drksci.com
        filter: ({ path }) => path.startsWith('/dossier-ama'),
        crawlLinks: false,
        failOnError: true,
      },
      pages: [
        { path: '/dossier-ama', prerender: { enabled: true } },
        // the explorer's shell (its component is client-only, ssr: false)
        { path: '/dossier-ama-explore', prerender: { enabled: true } },
      ],
    }),
    viteReact(),
  ],
})
