import { describe, expect, it } from 'vitest'
import { amaIdOf, bucketOf, indexPath, shardPath, urlIdOf } from '../../src/site/bucket'

// Computed with the Python twin, ama.sitepayload.bucket(id, n), for n = 1, 7, 64, 701, 32768.
const VECTORS: [string, number[]][] = [
  ['AMA-H4RX4557EW', [0, 3, 17, 370, 8081]],
  ['AMA-223M7NBL5J', [0, 1, 27, 144, 27483]],
  ['AMA-A64E6TW247', [0, 1, 28, 287, 988]],
  ['AMA-275S3RXRHV', [0, 2, 61, 306, 27645]],
  ['AMA-224APBMF2E', [0, 2, 28, 145, 27484]],
  ['AMA-AAAAAAAAAA', [0, 0, 0, 0, 0]],
  ['AMA-7777777777', [0, 0, 63, 521, 32767]],
  ['AMA-2T645RTO4X', [0, 4, 62, 624, 27262]],
]
const NS = [1, 7, 64, 701, 32768]

describe('bucketOf', () => {
  it.each(VECTORS)('%s', (id, buckets) => expect(NS.map((n) => bucketOf(id, n))).toEqual(buckets))
  it.each([['ama-h4rx4557ew', 7], ['AMA-H4RX4557E', 7], ['AMA-H4RX4557EW1', 7], ['AMA-H4RX4557E1', 7], ['H4RX4557EW', 7], ['AMA-H4RX4557EW', 0], ['AMA-H4RX4557EW', 1.5]])(
    'not valid: %s mod %d', (id, n) => expect(bucketOf(id as string, n as number)).toBeNull())
})

describe('ids and paths', () => {
  it('URL id to atlas id and back', () => {
    expect(amaIdOf('h4rx4557ew')).toBe('AMA-H4RX4557EW')
    expect(amaIdOf('H4RX4557EW')).toBe('AMA-H4RX4557EW')
    expect(amaIdOf('h4rx4557e1')).toBeNull()
    expect(urlIdOf('AMA-H4RX4557EW')).toBe('h4rx4557ew')
  })
  it('paths', () => {
    expect(indexPath('dossier-ama-assets')).toBe('/dossier-ama-assets/data/sites/index.json')
    expect(shardPath('dossier-ama-assets', 370)).toBe('/dossier-ama-assets/data/sites/370.json')
  })
})
