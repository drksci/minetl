// Helpers for the explorer route (src/routes/dossier-ama-explore.tsx), kept apart so they can be tested
// without the router.

/** data/pages/explorer.json, written by `ama.pages` (src/ama/pages.py, explorer_shell) from site/index.html. */
export type ExplorerShell = {
  v: number
  title: string
  description: string
  body: Record<string, string>
  elements: { tag: string; attrs: Record<string, string>; html: string }[]
}

// HTML attribute names that React spells differently. Every other attribute in site/index.html's
// top-level elements (id, role, href, aria-*, data-*) is passed as written.
const RENAME: Record<string, string> = { class: 'className', for: 'htmlFor', tabindex: 'tabIndex', autocomplete: 'autoComplete', spellcheck: 'spellCheck' }
// Boolean attributes: present (any value, usually empty) means true.
const BOOLEAN = new Set(['hidden', 'open', 'disabled', 'inert'])

/** Attributes as parsed by `ama.pages` (name to value, "" for a bare attribute) to React props. */
export function attrsToProps(attrs: Record<string, string>): Record<string, string | boolean> {
  const out: Record<string, string | boolean> = {}
  for (const [name, value] of Object.entries(attrs)) {
    if (name === 'style' || name.startsWith('on')) throw new Error(`explorer shell: attribute ${name} is not supported on a top-level element`)
    out[RENAME[name] ?? name] = BOOLEAN.has(name) ? true : value
  }
  return out
}

// The explorer reads its state only from the hash (#/?a1=AU-QLD). A link with a plain query
// (/dossier-ama-explore?a1=AU-QLD: old links, the index pages' "Open in the explorer") has the query
// moved into the hash, once, when the hash names nothing. As an inline script it runs before the
// router reads the address on a full load; the function does the same on a client navigation.
export const QUERY_TO_HASH = `if(location.search&&!location.hash){history.replaceState(null,"",location.pathname+"#/"+location.search)}`

export function moveQueryToHash(loc: Pick<Location, 'search' | 'hash' | 'pathname'> = location, hist: Pick<History, 'replaceState'> = history): void {
  if (loc.search && !loc.hash) hist.replaceState(null, '', loc.pathname + '#/' + loc.search)
}

// The explorer is started once per document. It holds a map, a worker and window listeners that it
// never releases, so leaving its route (back to the landing page) loads the next page in full.
let started = false

/** Start the explorer's module once, after React has hydrated its markup: a module script in <head>,
 * as site/index.html has one (the explorer and its tests find their sibling modules from its src). */
export function startExplorer(module: string, doc: Document = document): void {
  if (started) return
  started = true
  moveQueryToHash()
  const s = doc.createElement('script')
  s.type = 'module'
  s.src = module
  s.onerror = () => console.error(`explorer: could not load ${module}`)
  doc.head.append(s)
}

/** Leaving the explorer's route: load the next page afresh if the explorer ran in this document. */
export function leaveExplorer(): void {
  if (started) window.location.reload()
}

/** Take stylesheets of other routes out of the document. React keeps a stylesheet it has inserted for
 * as long as the document lives, so the landing page's (which styles main, header and the notice too)
 * would stay after a client navigation into the explorer. Leaving the explorer loads the next page
 * in full (leaveExplorer), so nothing taken out here is needed again in this document. */
export function dropStylesheets(hrefs: string[], doc: Document = document): number {
  let n = 0
  for (const l of doc.querySelectorAll<HTMLLinkElement>('link[rel="stylesheet"]')) {
    if (hrefs.includes(l.getAttribute('href') ?? '')) {
      l.remove()
      n++
    }
  }
  return n
}
