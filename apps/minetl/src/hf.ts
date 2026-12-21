// Hugging Face client: the dataset's current commit sha, then files at that sha (immutable).
export const HF_REPO = 'drksci/minetl'
export const HF_ORG_URL = 'https://huggingface.co/drksci'
export const MANIFEST_PATH = 'manifest/status.json'
const TIMEOUT_MS = 4000

export type Fetch = (input: string, init?: RequestInit) => Promise<Response>

/** The repo does not exist (yet): not an outage, so the caller shows preview data rather than a stale banner. */
export class HfNotFound extends Error {}
/** Anything else that went wrong talking to Hugging Face. */
export class HfError extends Error {}

async function getJson(fetcher: Fetch, url: string): Promise<unknown> {
  let res: Response
  try {
    res = await fetcher(url, { headers: { accept: 'application/json' }, signal: AbortSignal.timeout(TIMEOUT_MS) })
  } catch (e) {
    throw new HfError(`${url}: ${e instanceof Error ? e.message : String(e)}`)
  }
  if (res.status === 404 || res.status === 401) throw new HfNotFound(`${url}: ${res.status}`)
  if (!res.ok) throw new HfError(`${url}: HTTP ${res.status}`)
  try {
    return await res.json()
  } catch {
    throw new HfError(`${url}: body is not JSON`)
  }
}

export async function fetchSha(fetcher: Fetch, repo = HF_REPO): Promise<string> {
  const body = await getJson(fetcher, `https://huggingface.co/api/datasets/${repo}`)
  const sha = typeof body === 'object' && body !== null ? (body as { sha?: unknown }).sha : undefined
  if (typeof sha !== 'string' || !/^[0-9a-f]{40}$/.test(sha)) throw new HfError('dataset info has no commit sha')
  return sha
}

export const fetchManifestJson = (fetcher: Fetch, sha: string, repo = HF_REPO): Promise<unknown> =>
  getJson(fetcher, `https://huggingface.co/datasets/${repo}/resolve/${sha}/${MANIFEST_PATH}`)

/** The precomputed JSON card of a thing at a commit (D157: the Worker reads JSON and images, never Parquet). Null when there is none yet. */
export async function fetchCardJson(fetcher: Fetch, sha: string, path: string, repo = HF_REPO): Promise<unknown | null> {
  try {
    return await getJson(fetcher, `https://huggingface.co/datasets/${repo}/resolve/${sha}/${path}`)
  } catch (e) {
    if (e instanceof HfNotFound) return null
    throw e
  }
}
