// Where the page data comes from: the current Hugging Face manifest, else the last one cached, else the bundled preview.
import { parseCard, type Card } from './card'
import { fetchCardJson, fetchManifestJson, fetchSha, HfNotFound, type Fetch } from './hf'
import { cardPath } from './ids'
import { parseManifest, SNAPSHOT, type Manifest } from './manifest'
import type { Store } from './store'

export const SHA_TTL_MS = 5 * 60 * 1000
const SHA_KEY = 'sha'
const SHA_KEEP_S = 7 * 86400
const MANIFEST_KEEP_S = 30 * 86400

export interface Deps {
  store: Store
  fetch: Fetch
  now: () => number
  /** Run work after the response (ctx.waitUntil). */
  defer: (p: Promise<unknown>) => void
}

/** The cached answer to "what is the dataset's current sha?". */
interface ShaEntry {
  sha: string | null          // null: the repo does not exist (preview mode)
  attemptedAt: number         // last time we asked Hugging Face
  succeededAt: number | null  // last time it answered
  failingSince: number | null // first failed attempt of the current outage
}

export interface Loaded {
  manifest: Manifest
  origin: 'hf' | 'preview'
  sha: string | null
  /** Set while Hugging Face has been failing: ISO time of the first failure. The page shows a banner. */
  staleSince: string | null
  /** A problem worth showing next to the preview note (an invalid manifest). */
  notice: string | null
}

async function readSha(store: Store): Promise<ShaEntry | null> {
  const raw = await store.get(SHA_KEY)
  return raw ? (JSON.parse(raw) as ShaEntry) : null
}

/** Ask Hugging Face for the current sha and record the outcome. Never throws; used by requests and by the webhook. */
export async function refreshSha(deps: Deps): Promise<ShaEntry> {
  const prev = await readSha(deps.store)
  const now = deps.now()
  let next: ShaEntry
  try {
    next = { sha: await fetchSha(deps.fetch), attemptedAt: now, succeededAt: now, failingSince: null }
  } catch (e) {
    next = e instanceof HfNotFound
      ? { sha: null, attemptedAt: now, succeededAt: now, failingSince: null }
      : { sha: prev?.sha ?? null, attemptedAt: now, succeededAt: prev?.succeededAt ?? null, failingSince: prev?.failingSince ?? now }
  }
  await deps.store.put(SHA_KEY, JSON.stringify(next), SHA_KEEP_S)
  return next
}

async function manifestAt(deps: Deps, sha: string): Promise<Manifest | null> {
  const key = `manifest/${sha}`
  const cached = await deps.store.get(key)
  if (cached) return parseManifest(JSON.parse(cached))
  try {
    const manifest = parseManifest(await fetchManifestJson(deps.fetch, sha))
    await deps.store.put(key, JSON.stringify(manifest), MANIFEST_KEEP_S)
    return manifest
  } catch (e) {
    if (e instanceof HfNotFound) return null
    throw e
  }
}

const iso = (ms: number) => new Date(ms).toISOString()

export async function load(deps: Deps): Promise<Loaded> {
  let entry = await readSha(deps.store)
  if (!entry) entry = await refreshSha(deps)
  else if (deps.now() - entry.attemptedAt > SHA_TTL_MS) deps.defer(refreshSha(deps)) // stale-while-revalidate
  const staleSince = entry.failingSince === null ? null : iso(entry.failingSince)
  const preview = (notice: string | null): Loaded => ({ manifest: SNAPSHOT, origin: 'preview', sha: null, staleSince, notice })
  if (entry.sha === null) return preview(null)
  try {
    const manifest = await manifestAt(deps, entry.sha)
    return manifest ? { manifest, origin: 'hf', sha: entry.sha, staleSince, notice: null } : preview(null)
  } catch (e) {
    // Manifest unreachable or invalid at this sha: say so, and show preview data rather than nothing.
    return { ...preview(`The published manifest could not be used (${e instanceof Error ? e.message : 'unknown error'}).`), staleSince: staleSince ?? iso(deps.now()) }
  }
}

/** The card for a URN at the loaded commit, cached by sha like the manifest. Null when there is none, or no commit (preview), or it is unusable. */
export async function loadCard(deps: Deps, loaded: Loaded, urn: string): Promise<Card | null> {
  if (loaded.origin !== 'hf' || loaded.sha === null) return null
  const key = `card/${loaded.sha}/${urn}`
  try {
    const cached = await deps.store.get(key)
    if (cached) return cached === 'null' ? null : (JSON.parse(cached) as Card)
    const json = await fetchCardJson(deps.fetch, loaded.sha, cardPath(urn))
    const card = json === null ? null : parseCard(json, urn)
    await deps.store.put(key, JSON.stringify(card), MANIFEST_KEEP_S)
    return card
  } catch {
    return null // a missing or broken card never breaks the page; it just has no card section
  }
}
