// Which data the site shows: the current Hugging Face manifest (by commit sha, cached), else the bundled preview.
import { createServerFn } from '@tanstack/react-start'
import { load } from './data'
import { deps } from './deps.server'

export interface SiteStatus {
  origin: 'hf' | 'preview'
  sha: string | null
  staleSince: string | null
  notice: string | null
  build: string
}

export const getStatus = createServerFn({ method: 'GET' }).handler(async (): Promise<SiteStatus> => {
  const d = await load(deps())
  return { origin: d.origin, sha: d.sha, staleSince: d.staleSince, notice: d.notice, build: __BUILD_COMMIT__ }
})
