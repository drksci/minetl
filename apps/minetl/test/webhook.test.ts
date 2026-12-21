import { describe, expect, it } from 'vitest'
import { route } from '../src/router'
import { secretsEqual } from '../src/webhook'
import { fakeHf, makeDeps, SHA, SHA2 } from './helpers'

const post = (secret: string | undefined, env: { HF_WEBHOOK_SECRET?: string }, deps: ReturnType<typeof makeDeps>['deps']) =>
  route(new Request('https://drksci.com/dossier/minetl/_hooks/hf', { method: 'POST', headers: secret === undefined ? {} : { 'x-webhook-secret': secret } }), env, deps)

describe('webhook', () => {
  it('503 when the secret is not configured', async () => {
    expect((await post('x', {}, makeDeps(fakeHf({ sha: SHA }).fetcher).deps)).status).toBe(503)
  })
  it('401 for a missing or wrong secret, without refreshing', async () => {
    const hf = fakeHf({ sha: SHA }); const { deps } = makeDeps(hf.fetcher)
    expect((await post(undefined, { HF_WEBHOOK_SECRET: 's3' }, deps)).status).toBe(401)
    expect((await post('nope', { HF_WEBHOOK_SECRET: 's3' }, deps)).status).toBe(401)
    expect(hf.calls).toHaveLength(0)
  })
  it('200 and a refreshed sha for the right secret', async () => {
    const state = { sha: SHA as string | null }; const hf = fakeHf(state); const { deps } = makeDeps(hf.fetcher)
    await route(new Request('https://drksci.com/dossier/minetl'), {}, deps)
    state.sha = SHA2
    expect((await post('s3', { HF_WEBHOOK_SECRET: 's3' }, deps)).status).toBe(200)
    const body = await (await route(new Request('https://drksci.com/dossier/minetl'), {}, deps)).text()
    expect(body).toContain(SHA2.slice(0, 12))
  })
  it('405 for GET', async () => {
    const r = await route(new Request('https://drksci.com/dossier/minetl/_hooks/hf'), { HF_WEBHOOK_SECRET: 's' }, makeDeps(fakeHf({ sha: SHA }).fetcher).deps)
    expect(r.status).toBe(405)
  })
  it('compares secrets exactly', async () => {
    expect(await secretsEqual('abc', 'abc')).toBe(true)
    expect(await secretsEqual('abc', 'abd')).toBe(false)
    expect(await secretsEqual('abc', 'abcd')).toBe(false)
  })
})
