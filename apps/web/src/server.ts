// The Worker's entry. The landing page and the index pages are static assets and never reach this file (docs/SPEC-APP.md
// section 3a). Site pages are rendered here at request time from static data shards (D87, src/site/): a GET or HEAD for
// `/<base>-<description>-<id>` is answered by the site handler (200, 301 to the canonical description, or 404), and
// `/<base>-hero/<id>` by the hero picture (edge-cached, off unless SITE_HERO is "mapbox"); every other request goes to the
// app. No site id is bundled into the Worker: the shard is read through the ASSETS binding.
import handler, { createServerEntry } from '@tanstack/react-start/server-entry'
import { env } from 'cloudflare:workers'
import summary from '../public/dossier-ama-assets/data/pages/summary.json'
import { handleSite } from './site/handler'
import { handleHero, heroEnabled, type EdgeCache } from './site/hero'

const SITE = { base: summary.base, assets: `${summary.base}-assets`, host: summary.host, hero: heroEnabled(env) }
const edge = (): EdgeCache | null => (typeof caches !== 'undefined' ? (caches as unknown as { default: EdgeCache }).default : null)

export default createServerEntry({
  async fetch(request, opts) {
    return (await handleHero(request, env.ASSETS, SITE, env, edge())) ?? (await handleSite(request, env.ASSETS, SITE)) ?? handler.fetch(request, opts)
  },
})
