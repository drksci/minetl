// What the pages show of the live edition: read through the data service (src/data) at the registry's current
// pointer, so a new edition, source, table or enrichment appears without a deploy. Every list here is generated from
// the published files: the status manifest names the sources and datasets, the edition card names every table.
// When nothing is published (or the Hub cannot be reached and nothing is cached) the pages fall back to the
// catalogue bundled at build, and say so.
import type { DataDeps } from '@/data/deps'
import { readJson } from '@/data/files'
import { NotFound } from '@/data/hub'
import { pointer } from '@/data/pointer'
import { parseCard, type Card } from './card'
import { cardPath, IdError, parseUrn, slug } from './ids'
import { parseManifest, SNAPSHOT, type Manifest } from './manifest'

/** The dataset whose pointer the pages follow. */
export const PAGES_DATASET = 'registry'
export const MANIFEST_PATH = 'manifest/status.json'

export interface EditionTable { urn: string; dataset: string; title: string; rows: number | null; columns: number | null }

export interface Live {
  origin: 'hf' | 'preview'
  edition: string | null
  sha: string | null
  manifest: Manifest
  /** The edition card: what this edition holds. */
  contents: { edition: string; data_version: string | null; built_at: string | null; tables: EditionTable[] } | null
  /** Set while the Hub has been failing: ISO time of the first failure. The page shows a banner. */
  staleSince: string | null
  notice: string | null
}

let failingSince: number | null = null

async function cardAt(deps: DataDeps, sha: string, urn: string): Promise<Card | null> {
  const ds = deps.datasets.get(PAGES_DATASET)
  if (!ds) return null
  try {
    return parseCard(await readJson(deps, ds, sha, cardPath(urn)), urn)
  } catch (e) {
    if (e instanceof NotFound) return null
    throw e
  }
}

export async function loadLive(deps: DataDeps): Promise<Live> {
  const preview = (notice: string | null, stale: boolean): Live => {
    if (stale) failingSince ??= deps.now()
    return { origin: 'preview', edition: null, sha: null, manifest: SNAPSHOT, contents: null, staleSince: stale && failingSince ? new Date(failingSince).toISOString() : null, notice }
  }
  try {
    const ptr = await pointer(deps, PAGES_DATASET)
    if (!ptr) { failingSince = null; return preview(null, false) }
    const ds = deps.datasets.get(PAGES_DATASET)!
    const manifest = parseManifest(await readJson(deps, ds, ptr.sha, MANIFEST_PATH))
    const card = await cardAt(deps, ptr.sha, `urn:minetl:edition:${ptr.edition}`)
    failingSince = null
    return {
      origin: 'hf', edition: ptr.edition, sha: ptr.sha, manifest, staleSince: null, notice: null,
      contents: card && {
        edition: ptr.edition, data_version: card.data_version, built_at: card.built_at,
        tables: card.tables.map((t) => ({ urn: t.urn, dataset: tableDataset(t.urn), title: tableTitle(t.urn), rows: t.rows, columns: t.columns })),
      },
    }
  } catch (e) {
    return preview(`The published edition could not be read (${e instanceof Error ? e.message : 'unknown error'}).`, true)
  }
}

const tablePath = (urn: string) => { try { return parseUrn(urn).path } catch { return urn } }
const tableDataset = (urn: string) => tablePath(urn).split('/')[0] ?? ''
const tableTitle = (urn: string) => tablePath(urn)

/** Every URN the live edition publishes a card for, by page slug: the edition, its datasets, sources and tables. */
export function liveUrns(live: Live): Map<string, string> {
  const urns = [
    ...(live.edition ? [`urn:minetl:edition:${live.edition}`] : []),
    ...live.manifest.datasets.map((d) => d.urn),
    ...live.manifest.sources.map((s) => s.urn),
    ...(live.contents?.tables.map((t) => t.urn) ?? []),
  ]
  const out = new Map<string, string>()
  for (const u of urns) {
    try {
      const s = slug(u)
      if (s && !out.has(s)) out.set(s, u)
    } catch (e) {
      if (!(e instanceof IdError)) throw e
    }
  }
  return out
}

/** The card of a URN at the live edition; null when there is none, nothing is published, or it is unusable. */
export async function loadCard(deps: DataDeps, live: Live, urn: string): Promise<Card | null> {
  if (live.origin !== 'hf' || !live.sha) return null
  try {
    return await cardAt(deps, live.sha, urn)
  } catch {
    return null
  }
}
