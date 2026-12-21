// Which data the site shows: the live edition through the data service (by commit, cached), else the bundled preview.
import { createServerFn } from '@tanstack/react-start'
import { live } from './data.server'

export interface SiteStatus {
  origin: 'hf' | 'preview'
  edition: string | null
  sha: string | null
  staleSince: string | null
  notice: string | null
  build: string
}

export const getStatus = createServerFn({ method: 'GET' }).handler(async (): Promise<SiteStatus> => {
  const d = await live()
  return { origin: d.origin, edition: d.edition, sha: d.sha, staleSince: d.staleSince, notice: d.notice, build: __BUILD_COMMIT__ }
})
