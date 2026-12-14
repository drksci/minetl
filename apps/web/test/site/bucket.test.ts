import { describe, expect, it } from 'vitest'
import { BUCKET_CHARS, bucketOf, shardPath } from '../../src/site/bucket'

// Vectors shared with the Python twin of bucketOf: the same ids must give the same buckets there.
const VECTORS: [string, string | null][] = [
  ['2t645rto4x', '2t'],
  ['g4o3k42r22', 'g4'],
  ['aaaaaaaaaa', 'aa'],
  ['7777777777', '77'],
  ['zz2345abcd', 'zz'],
  ['2T645RTO4X', null], // ids are lower case; the handler lower-cases before asking
  ['2t645rto4', null], // nine characters
  ['2t645rto4x1', null], // eleven
  ['2t645rto18', null], // 1 and 8 are not base32
  ['', null],
]

describe('bucketOf', () => {
  it.each(VECTORS)('%s -> %s', (id, bucket) => expect(bucketOf(id)).toBe(bucket))
  it('uses the first BUCKET_CHARS characters', () => expect(BUCKET_CHARS).toBe(2))
  it('shard path', () => expect(shardPath('dossier-ama-assets', '2t')).toBe('/dossier-ama-assets/data/sites/2t.json'))
})
