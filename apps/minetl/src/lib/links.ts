// Where things live on the site: every page is /dossier/minetl/<slug>, the slug minted from the thing's URN
// by the one function in src/lib/ids.ts.
import { slug, sourceUrn } from './ids'

export const HF_ORG = 'https://huggingface.co/drksci'
export const GITHUB = 'https://github.com/drksci/minetl'

/** The slug of a thing that has a page. */
export const page = (urn: string): string => slug(urn) as string
export const sourcePage = (machineId: string) => page(sourceUrn(machineId))
export const tablePage = (id: string) => page(`urn:minetl:table:${id}`)
export const datasetPage = (id: string) => page(`urn:minetl:dataset:${id}`)
/** A vocabulary by its machine id (`site_status`) or URN id (`site-status`). */
export const vocabularyPage = (id: string) => page(`urn:minetl:vocabulary:${id.replaceAll('_', '-')}`)
export const termPage = (vocabulary: string, code: string) => page(`urn:minetl:term:${vocabulary.replaceAll('_', '-')}/${termAnchor(code)}`)
/** The anchor of an attribute in the ontology reference: `site.depth_m`. */
export const attributeAnchor = (entity: string, attribute: string) => `${entity}.${attribute}`
/** A term's code as it appears in its URN and as the anchor on its vocabulary page (IDENTIFIERS.md section 2). */
export const termAnchor = (code: string) => code.toLowerCase().replaceAll('_', '-')
