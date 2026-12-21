// The page index on the server: slug -> thing (src/data/pages.json, written at build by scripts/postprocess.ts).
import pagesJson from '@/data/pages.json'
import { BASE, IdError, makeUrn, parseUrn, type PageRef } from './ids'

export const PAGES = pagesJson as Record<string, PageRef>
const SLUG_OF_URN = new Map(Object.entries(PAGES).map(([slug, ref]) => [ref.urn, slug]))

/** The page a URN resolves to, or null when no page shows it. A term lands on its vocabulary's page, at the term. */
export function resolveUrn(raw: string): string | null {
  try {
    const ref = parseUrn(decodeURIComponent(raw))
    if (ref.kind === 'term') {
      const [vocabulary, ...code] = ref.path.split('/')
      const slug = SLUG_OF_URN.get(makeUrn({ kind: 'vocabulary', path: vocabulary ?? '' }))
      return slug ? `${BASE}/${slug}#${code.join('/')}` : null
    }
    const slug = SLUG_OF_URN.get(makeUrn({ kind: ref.kind, path: ref.path }))
    return slug ? `${BASE}/${slug}` : null
  } catch (e) {
    if (e instanceof IdError || e instanceof URIError) return null
    throw e
  }
}
