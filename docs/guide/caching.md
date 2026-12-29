# Caching

> **Draft.** This page describes a design that is not built.

How the [API](api.md) finds an answer without scanning a table, how long an answer is kept, and what happens when the repository does
not answer.

<!-- figure: serving -->

The service keeps no data of its own. Everything it gives is read from files of one commit of the dataset, and kept only in the
caches of the platform it runs on. If all of that is deleted, the next request reads the files again.

## Finding

The service never opens Parquet. The run writes **shards** beside the unified tables, in the same commit: small files of plain
JSON, one thing a line.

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

A day, not longer, because a source that is [withdrawn](write.md#withdrawal) has to leave the caches too.

## Freshness

A new commit is visible within minutes, and no answer mixes two commits. A caller that needs the same answer tomorrow names the
commit, as with the [files](data.md#versions).

A thing that did not change keeps its `ETag` from one commit to the next, so a caller that sends it back gets `304` and no body. The
`ETag` of a page of things is made from those of everything on it.

## Failure

- **The repository fails and the answer is cached:** the caller gets the cached answer.
- **The repository fails and nothing is cached:** the caller gets `503`, with the time to try again and the address of the files.
- **The list of requests fails:** the answer is the same, and a later read asks again.
- **The service fails:** nothing is lost, and the files are read directly.

## Budget

The design is sized for a free hosting plan, where the number of requests in a day is the limit that binds, not storage or
computing time. So bytes that the repository can serve itself (tables, documents, map tiles) never pass through the service, an answer
that was given before is given from the cache, and one named [GraphQL operation](api.md#faces) fetches in one request what would
take several.

Next: [API](api.md) for the answers themselves.
