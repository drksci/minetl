import { describe, expect, it } from 'vitest'
import { load } from '../src/lib/data'
import { handleWebhook, secretsEqual } from '../src/lib/webhook'
import { fakeHf, makeDeps, SHA, SHA2 } from './helpers'

const post = (secret: string | undefined) =>
  new Request('https://drksci.com/dossier/minetl/hooks/hub', { method: 'POST', headers: secret === undefined ? {} : { 'x-webhook-secret': secret } })

describe('webhook', () => {
  it('503 when the secret is not configured', async () => {
    expect((await handleWebhook(post('x'), {}, makeDeps(fakeHf({ sha: SHA }).fetcher).deps)).status).toBe(503)
  })
  it('401 for a missing or wrong secret, without refreshing', async () => {
    const hf = fakeHf({ sha: SHA }); const { deps } = makeDeps(hf.fetcher)
    expect((await handleWebhook(post(undefined), { HF_WEBHOOK_SECRET: 's3' }, deps)).status).toBe(401)
    expect((await handleWebhook(post('nope'), { HF_WEBHOOK_SECRET: 's3' }, deps)).status).toBe(401)
    expect(hf.calls).toHaveLength(0)
  })
  it('200 and a refreshed sha for the right secret', async () => {
    const state = { sha: SHA as string | null }; const hf = fakeHf(state); const { deps } = makeDeps(hf.fetcher)
    expect((await load(deps)).sha).toBe(SHA)
    state.sha = SHA2
    expect((await handleWebhook(post('s3'), { HF_WEBHOOK_SECRET: 's3' }, deps)).status).toBe(200)
    expect((await load(deps)).sha).toBe(SHA2)
  })
  it('compares secrets exactly', async () => {
    expect(await secretsEqual('abc', 'abc')).toBe(true)
    expect(await secretsEqual('abc', 'abd')).toBe(false)
    expect(await secretsEqual('abc', 'abcd')).toBe(false)
  })
})
