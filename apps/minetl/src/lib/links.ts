// Where things live on the site. Page slugs are minted at build by slugIndex (src/lib/ids.ts, scripts/postprocess.ts)
// and carried in the JSON; vocabularies are linked from many places, so their slugs come as one small map.
import vocabularySlugs from '@/data/vocabulary-slugs.json'

export const HF_ORG = 'https://huggingface.co/drksci'
export const GITHUB = 'https://github.com/drksci/minetl'

/** The page slug of a vocabulary, by its machine id (`site_status`) or URN id (`site-status`). */
export const vocabularySlug = (id: string): string => (vocabularySlugs as Record<string, string>)[id.replaceAll('_', '-')] as string
/** The anchor of an attribute in the ontology reference: `site.depth_m`. */
export const attributeAnchor = (entity: string, attribute: string) => `${entity}.${attribute}`
/** A term's code as it appears in its URN and as the anchor on its vocabulary page (IDENTIFIERS.md section 2). */
export const termAnchor = (code: string) => code.toLowerCase().replaceAll('_', '-')
