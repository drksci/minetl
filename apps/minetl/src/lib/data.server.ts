// The pages' view of the live edition, through the data service in this Worker (in-process, no extra request).
import { dataDeps } from '@/data/service'
import { pointer } from '@/data/pointer'
import type { Card } from './card'
import { loadCard, loadLive, PAGES_DATASET, type Live } from './edition'

/** The commit the pages are rendered from, for the page cache key; null when nothing is published or KV and the Hub are down. */
export async function currentSha(): Promise<string | null> {
  try { return (await pointer(dataDeps(), PAGES_DATASET))?.sha ?? null } catch { return null }
}

export const live = (): Promise<Live> => loadLive(dataDeps())
export const card = (l: Live, urn: string): Promise<Card | null> => loadCard(dataDeps(), l, urn)
