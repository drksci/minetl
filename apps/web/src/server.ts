// The Worker's entry. The landing page and the index pages are static assets and never reach this file (docs/SPEC-APP.md
// section 3a). Site pages are rendered here at request time from static data shards (D87, src/site/): a GET or HEAD for
// `/<base>-<description>-<id>` is answered by the site handler (200, 301 to the canonical description, or 404); every
// other request goes to the app. No site id is bundled into the Worker: the shard is read through the ASSETS binding.
import handler, { createServerEntry } from '@tanstack/react-start/server-entry'
import { env } from 'cloudflare:workers'
import summary from '../public/dossier-ama-assets/data/pages/summary.json'
import { handleSite } from './site/handler'

const SITE = { base: summary.base, assets: `${summary.base}-assets`, host: summary.host }

export default createServerEntry({
  async fetch(request, opts) {
    return (await handleSite(request, env.ASSETS, SITE)) ?? handler.fetch(request, opts)
  },
})
