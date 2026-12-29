# API

> **Draft.** This page describes a design. Nothing on it is built or running: today the published files are the only way to read
> minetl's data, as [data](data.md) shows. The address in the examples is made up.

The API answers a question about one thing or one area over HTTP. An answer says who said each value, how sure they are, and why
a value is not there. It adds nothing to the data.

<!-- figure: answer -->

It is the face of a third layer, **serve**, which reads the [unified](unify.md) tables. How an answer is found and kept is on the
[Caching](caching.md) page.

| It adds | It never |
|---|---|
| one thing by its id, the things in a box | holds a fact that is not in the lake |
| the caller's choice of what it accepts | computes a value, a match or a choice |
| credit and licence in every answer | fetches or fills while a caller waits |
| one cached address | stands between a reader and the files |

The files stay the truth. Whoever has DuckDB reads them as before, and if the service is lost, nothing is.

## Example

Oak Hill is made up, and so are its publishers. A survey and a register both record it; the [unify layer](unify.md) made them one
site. An application asks for it by its id:

```http
GET /collections/site/items/urn:minetl:site:xx_survey%2F4417 HTTP/1.1
Host: minetl.example
```

```json
{
  "type": "Feature",
  "id": "urn:minetl:site:xx_survey/4417",
  "geometry": { "type": "Point", "coordinates": [146.031, -17.262] },
  "properties": { "name": "Oak Hill Mine", "status": "CLOSED", "depth_m": 45, "ore_tonnes": null },
  "cells": {
    "name": { "value": "Oak Hill Mine", "origin": "source", "source": "xx_register", "confidence": 1, "said": 2 },
    "status": { "value": "CLOSED", "origin": "source", "source": "xx_register", "confidence": 1, "said": 2 },
    "depth_m": { "value": 45, "origin": "source", "source": "xx_register", "confidence": 1, "said": 2 },
    "ore_tonnes": { "value": null, "missing": "not_asked", "rule": "tonnage-of-deep-sites" }
  },
  "attribution": [
    { "source": "xx_register", "publisher": "Mines register", "licence": "CC-BY-4.0" },
    { "source": "xx_survey", "publisher": "Geological survey", "licence": "not stated" }
  ],
  "commit": "9f2c41d",
  "notice": "Not for navigation or safety. A record says nothing about whether a site may be entered."
}
```

`properties` holds plain values, so a GIS program shows them as columns. `cells` says of each one where it came from. `said` counts
the records that gave a value: the survey's 36.6 m is kept, and the [order of choice](unify.md#values) put the register's 45 first.

## Faces

The same answers are offered in two forms. Both are generated from the [vocabulary](unify.md#vocabulary), so a new property appears
in each without anyone writing it twice.

| Face | Form | For |
|---|---|---|
| REST | the shape of [OGC API Features](https://ogcapi.ogc.org/features/), described by OpenAPI | QGIS, GDAL and other GIS programs, which read it as it is; any HTTP client |
| GraphQL | a schema with every kind and property, and named operations | an application that wants a site with its workings and documents in one request |

| Address | Gives |
|---|---|
| `/collections` | one collection for each [kind](unify.md#kinds) of thing |
| `/collections/site/items?bbox=…` | the sites in a box, a page at a time |
| `/collections/site/items/<id>` | one site |
| `/collections/site/schema` | its properties, as JSON Schema |
| `/collections/site/coverage` | how full each property is, by origin and by reason |
| `/graphql?id=<operation>` | a named operation |
| `/openapi.json`, `/schema.graphql` | the two contracts |

A GraphQL operation is written once, kept in minetl's repository under a name, and sent by that name:

```graphql
query SiteWithDocuments($id: ID!, $accept: Accept) {
  node(id: $id) {
    id
    ... on Site {
      name
      depth_m
      cells(accept: $accept) { depth_m { origin source confidence } }
      documents { id title }
    }
  }
}
```

```http
GET /graphql?id=SiteWithDocuments&variables={"id":"urn:minetl:site:xx_survey/4417"} HTTP/1.1
Host: minetl.example
```

A query that is not on the list is refused. That keeps every answer cacheable and its cost known. Questions nobody named in advance
are for DuckDB over the files, which has no such limit.

The service does not hand out files, blobs or map tiles. An answer links to them in the lake, which serves them directly.

## Provenance

Every value has an [origin](loading.md#origins) and a confidence. A caller says what it accepts, and the service gives the first
published value that passes. It never reorders and never works anything out.

| Parameter | Means | If left out |
|---|---|---|
| `origin=source,curated` | only values of these origins | all origins |
| `confidence=0.8` | only values at least this sure | any |

Suppose Oak Hill's operator was never stated by a publisher, and an AI model inferred it from a report. A caller that accepts only
what publishers and people said gets no operator, and is told that one exists:

```http
GET /collections/site/items/urn:minetl:site:xx_survey%2F4417?origin=source,curated HTTP/1.1
Host: minetl.example
```

```json
{
  "operator": { "value": null, "excluded": "inferred" },
  "ore_tonnes": { "value": null, "missing": "not_asked" }
}
```

The two are different. `excluded` means the caller's own filter left a value out. `missing` means the data has none, and gives the
unify layer's reason, unchanged:

| `missing` | Says |
|---|---|
| `unknown` | the publisher says it is not known |
| `not_applicable` | the property does not apply to this thing |
| `not_asked` | nobody has looked for it |
| `pending` | it is being looked for |
| `error` | looking for it failed |
| `invalid` | a value was found and did not pass its check |
| `not_fillable` | nothing minetl has could give it |

To learn what there is before reading anything, a caller asks for a kind's coverage: for each property, how many values of each
origin, and how many missing for each reason.

## Requests

A read is answered at once, and no work is done while a caller waits. Where a [rule](loading.md#rules) allows it, a read of a
missing value also leaves a **claim**: a note that somebody wanted this value. The next run takes the claims, and the rule decides.

<!-- figure: asking -->

In the example, `ore_tonnes` is `not_asked` and names a rule, so reading Oak Hill leaves one claim for that cell. The caller reads
the site again later, with the `ETag` it has. While nothing has changed the answer is `304`. When a run has looked, the cell holds a
value, or `error`, or `not_fillable`.

| What holds it in bounds | How |
|---|---|
| only where a rule allows | the run marks each missing value a rule covers; a value without the mark never makes a claim |
| the same request again is the same claim | a claim is kept under the thing and the property, so a thousand readers are one row |
| an anonymous reader never starts paid work | a fill that costs money is done only for a claim made with a consumer's token |
| a claim spends nothing | only the rule does, inside its limit, when the run comes |
| a crawler cannot flood it | a page of many things makes no claim, and neither does a cached answer |

A consumer with a token can claim many values at once, without reading each thing:

```http
POST /requests HTTP/1.1
Host: minetl.example
Authorization: Bearer <a consumer's token>
Content-Type: application/json

{ "cells": [{ "id": "urn:minetl:site:xx_survey/4417", "property": "ore_tonnes" }] }
```

```json
{
  "cells": [{ "id": "urn:minetl:site:xx_survey/4417", "property": "ore_tonnes", "answer": "listed", "rule": "tonnage-of-deep-sites" }]
}
```

If the list of claims is lost or cannot be written, every answer is the same as before, and a later read makes the claim again.

## Limits

| Limit | Value |
|---|---|
| things in one page | 100 |
| files read for one request | 20 |
| a box | any size, read a page at a time |

Reading needs no account and no token: every byte is public in the lake already.

## Safety

Old mine workings are dangerous and recorded positions can be wrong. Every answer carries the same notice, and the service has no
field, filter or sort about access. A record says nothing about whether a site may be entered.

## Portability

The service is one small program on the web's standard `fetch` interface, with two seams: where the lake is, and where the cache
is. It is designed for Cloudflare's free plan, and for any other host or a laptop by changing those two. Its behaviour is a list of
requests with the answers they must get; an implementation that passes them is the service.

## Later

Not in the first version: search by name, map tiles as one file in the lake, and claims kept online. Until search is built, Hugging
Face's own viewer searches and filters the published tables.

Next: [caching](caching.md) for how an answer is found and kept, or [loading](loading.md) for rules and fills.
