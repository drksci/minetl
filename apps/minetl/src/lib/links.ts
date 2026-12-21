// Where each kind of thing lives on the site. Permalinks follow docs/minetl/IDENTIFIERS.md (src/lib/ids.ts).
import { BASE, IdError, parseUrn, permalink, sourcePath } from './ids'

export const HF_ORG = 'https://huggingface.co/drksci'
export const GITHUB = 'https://github.com/drksci/minetl'

export const sourceSplat = (machineId: string) => sourcePath(machineId)
export const vocabularyUrnId = (id: string) => id.replaceAll('_', '-')
export const vocabularyMachineId = (urnId: string) => urnId.replaceAll('-', '_')
/** The anchor of an attribute in the ontology reference: `site.depth_m`. */
export const attributeAnchor = (entity: string, attribute: string) => `${entity}.${attribute}`
/** A term's code as it appears in its URN and as the anchor on its vocabulary page (IDENTIFIERS.md section 2). */
export const termAnchor = (code: string) => code.toLowerCase().replaceAll('_', '-')

/** The page a URN resolves to, or null when it is not a minetl URN. A term lands on its vocabulary's page, at the term. */
export function resolveUrn(raw: string): string | null {
  try {
    const ref = parseUrn(decodeURIComponent(raw))
    if (ref.kind === 'term') {
      const [vocabulary, ...code] = ref.path.split('/')
      return `${BASE}/vocabularies/${vocabulary}${ref.edition ? `@${ref.edition}` : ''}#${code.join('/')}`
    }
    return permalink(ref)
  } catch (e) {
    if (e instanceof IdError || e instanceof URIError) return null
    throw e
  }
}
