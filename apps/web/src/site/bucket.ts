// Which shard holds a site (D87, docs/SPEC-APP.md section 3a). Shards are `<assets>/data/sites/<bucket>.json`, each an
// object {ama_id: payload}; `<assets>/data/sites/index.json` gives {v, n, edition, sites}. The bucket of an id is the
// three characters after `AMA-` read as a big-endian RFC 4648 base32 number, mod n. The Python twin is
// `ama.sitepayload.bucket`; the vectors in test/site/bucket.test.ts hold both to the same answers. This module is the
// only place the app states the scheme.

const B32 = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ234567'
export const URL_ID = /^[a-z2-7]{10}$/

/** The atlas id (`AMA-H4RX4557EW`) of a URL's trailing id (`h4rx4557ew`, any case), or null if it is not one. */
export function amaIdOf(urlId: string): string | null {
  const id = urlId.toLowerCase()
  return URL_ID.test(id) ? `AMA-${id.toUpperCase()}` : null
}

/** The URL id of an atlas id: `AMA-H4RX4557EW` -> `h4rx4557ew`. */
export function urlIdOf(amaId: string): string {
  return amaId.replace(/^AMA-/i, '').toLowerCase()
}

/** The bucket of an atlas id among n shards, or null if the id or n is not valid. */
export function bucketOf(amaId: string, n: number): number | null {
  if (!/^AMA-[A-Z2-7]{10}$/.test(amaId) || !Number.isInteger(n) || n < 1) return null
  let v = 0
  for (const ch of amaId.slice(4, 7)) v = v * 32 + B32.indexOf(ch)
  return v % n
}

export function indexPath(assets: string): string {
  return `/${assets}/data/sites/index.json`
}

export function shardPath(assets: string, bucket: number): string {
  return `/${assets}/data/sites/${bucket}.json`
}
