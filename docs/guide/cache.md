# Cache

> **Draft.** This page describes a design that is not built.

An answer is kept close to the caller, and given again until the data behind it changes. A caller sends back the `ETag` of the answer it has, and gets a line instead of the whole answer when nothing is new:

```http "If-None-Match" "304 Not Modified"
GET /collections/house/items/1 HTTP/1.1
Host: acme.example
If-None-Match: "9f2c41d"

HTTP/1.1 304 Not Modified
ETag: "9f2c41d"
```

When it is new, the [API](api/read.md) finds it by reading one small file, without scanning a table:

<!-- figure: serving -->

The service keeps no facts of its own; at most a list of [gaps that were asked for](api/write.md), which can be lost without harm. Everything it gives is read from files of one commit of the dataset, and kept only in the
caches of the platform it runs on. If all of that is deleted, the next request reads the files again.

## Shards

The service never opens Parquet. The run writes **shards** beside the unified tables, in the same commit: files of plain
JSON, one thing a line, about 4,096 of them for each kind and at most 256 KB each.

- **For one thing**, it reads the one shard named by a hash of the thing's id.
- **For the things in a box**, it reads a list of parts with their boxes, then the few parts that meet the box.

A shard is small enough to read whole, so there is no index format to keep right, and anyone can read one without the service. The
parts follow the areas the unify layer already sorts its tables by.

## Lifetimes

An answer is read at one commit of the dataset and names it. Nothing is purged: a file of an old commit simply stops being asked
for.

| Answer | Kept for |
|---|---|
| which commit is the newest | five minutes |
| an answer at a named commit (`commit=…`) | a day |
| an answer at the newest commit | five minutes, then served while a fresh one is fetched |
| an error | not kept |

A day, not longer, because a source that is [withdrawn](withdrawal.md) has to leave the caches too. The earlier commits of the dataset still
hold it until its history is deleted, so the service has to refuse those; how is not designed yet.

## Freshness

For an address that is read often, a new commit is visible within minutes. For one that is seldom read, the first reader may get an answer
up to a day old while the fresh one is fetched. No answer mixes two commits. A caller that needs the same answer tomorrow names the
commit, as with the [files](data.md#versions).

A thing that did not change keeps its `ETag` from one commit to the next, so a caller that sends it back gets `304` and no body. The
`ETag` of a page of things is made from those of everything on it.

## Failure

- **The public store fails and the answer is cached:** the caller gets the cached answer.
- **The public store fails and nothing is cached:** the caller gets `503`, with the time to try again and the address of the files.
- **The list of gaps fails:** the answer is the same, and a later read asks again.
- **The service fails:** nothing is lost, and the files are read directly.

## Limits

The design is sized for a free hosting plan, where the number of requests in a day (100,000 on Cloudflare's, for the whole account) is the limit that binds, not storage or
computing time. So bytes that the public store can serve itself (tables, documents, map tiles) never pass through the service, an answer
that was given before is given from the cache, and one named [GraphQL operation](api/read.md#interfaces) fetches in one request what would
take several.
