// Which shard holds a site (D87): `<assets>/data/sites/<bucket>.json`, an object {id: payload}. The same function is
// written in Python by the data step (docs/SPEC-APP.md section 3a); this module is the only place the app states it,
// so a change of scheme is a change here and in the Python twin, with the vectors in test/site/bucket.test.ts.
// Ids are ten characters of lower-case base32 (a-z, 2-7); the bucket is the first BUCKET_CHARS of them
// (32^2 = 1,024 shards, about 135 sites each at 137,000 sites).

export const BUCKET_CHARS = 2
export const SITE_ID = /^[a-z2-7]{10}$/

/** The bucket of a canonical (lower-case) site id, or null if it is not one. */
export function bucketOf(id: string): string | null {
  return SITE_ID.test(id) ? id.slice(0, BUCKET_CHARS) : null
}

/** The shard's path under the static assets. */
export function shardPath(assets: string, bucket: string): string {
  return `/${assets}/data/sites/${bucket}.json`
}
