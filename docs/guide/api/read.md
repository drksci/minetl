# Read

> **Draft.** This page describes a design that is not built, and the address in the examples is made up. Today the published
> [files](../data.md) are the way to read the data.

An application asks about one house or one area over HTTP. Each answer says who said each value, how sure they are, and why a value is not
there.

<!-- figure: at_api -->

## Request

```http
GET /collections/house/items/1 HTTP/1.1
Host: acme.example
```

```json
{
  "type": "Feature",
  "id": "1",
  "geometry": { "type": "Point", "coordinates": [0.001, 0.002] },
  "properties": { "name": "RAVEN HALL", "status": "HAUNTED", "ghosts": 3, "height_m": 9.1, "built": null },
  "cells": {
    "name": { "value": "RAVEN HALL", "origin": "source", "source": "town_hall", "confidence": 1, "said": 2 },
    "status": { "value": "HAUNTED", "origin": "source", "source": "town_hall", "confidence": 1, "said": 1 },
    "ghosts": { "value": 3, "origin": "source", "source": "town_hall", "confidence": 1, "said": 2 },
    "height_m": { "value": 9.1, "origin": "derived", "source": "town_hall", "confidence": 1, "said": 1 },
    "built": { "value": null, "missing": "not_asked" }
  },
  "attribution": [
    { "source": "town_hall", "publisher": "Town Hall, Acme County", "licence": "CC-BY-4.0" },
    { "source": "tourist_board", "publisher": "Tourist Board, Acme County", "licence": "CC-BY-4.0" }
  ],
  "commit": "9f2c41d"
}
```

`properties` holds plain values, so a GIS program shows them as columns. `cells` says where each came from, and `said` counts the statements that
gave a value.

## Interfaces

The same answers come through two interfaces. Both are generated from the [shared words](../ontology.md#vocabulary), so a new property appears in each by itself.

- **REST**, in the shape of [OGC API Features](https://ogcapi.ogc.org/features/) and described by OpenAPI. QGIS, GDAL and any HTTP client read it.
- **GraphQL**, with a list of named operations, for a house with its rooms and documents in one request.

| Address | Gives |
|---|---|
| `/`, `/conformance` | what the service is, and which parts of the standard it keeps to |
| `/collections` | one collection for each kind of thing |
| `/collections/house/items?bbox=…` | the houses in a box, a page at a time |
| `/collections/house/items/<id>` | one house |
| `/collections/house/schema` | its properties, as JSON Schema *(ours, not in the standard)* |
| `/collections/house/coverage` | how full each property is, by origin and by reason *(ours)* |
| `/graphql?id=<operation>` | a named operation |
| `/openapi.json`, `/schema.graphql` | the two contracts |

A GraphQL operation is kept with minetl's code under a name, and sent by that name:

```graphql
query House($id: ID!, $accept: Accept) {
  node(id: $id) {
    ... on House {
      name
      ghosts
      cells(accept: $accept) { ghosts { origin source confidence } }
      documents { id title }
    }
  }
}
```

A query that is not on the list is refused. That keeps every answer cacheable and its size known. Any other question is for DuckDB, over the files.

## Provenance

A caller says which [origins](../polyfill.md#gaps) it accepts, and how sure a value has to be:

<!-- figure: accept -->

In REST these are `?origin=source,curated` and `?confidence=0.8`. A value that the caller's own filter left out is `excluded`. One that the data does not
have is `missing`, with a [reason](../match.md#values).

## Completeness

`HEAD` gives what `GET` would, without the body. That is enough to see how complete a house is:

```http
HEAD /collections/house/items/1 HTTP/1.1
Host: acme.example

HTTP/1.1 200 OK
ETag: "4cef3028"
Minetl-Cells: source=3, derived=1, inferred=0, missing=1
Minetl-Budget: 6
```

`Minetl-Budget` is the [budget](../polyfill.md#budget) that filling the gaps would take. In GraphQL every record can give its own, for the fields that the
query names:

```graphql
query GhostsInBox($bbox: [Float!]!) {
  houses(bbox: $bbox) {
    budget
    items { id budget name ghosts }
  }
}
```

```json
{
  "houses": {
    "budget": 3,
    "items": [
      { "id": "1", "budget": 0, "name": "RAVEN HALL", "ghosts": 3 },
      { "id": "2", "budget": 0, "name": "GLOOM COTTAGE", "ghosts": 13 },
      { "id": "3", "budget": 3, "name": "OLD MILL", "ghosts": null }
    ]
  }
}
```

The page's budget is the sum. What each gap could be filled with is a question for [`OPTIONS`](write.md#options).

## Limits

- A page holds at most 100 things. A box can be any size, and is read a page at a time.
- Reading needs no account and no token: every byte is public already.
- There is no search and no map tiles in the first version.
- For mine sites, every answer carries a notice that a record says nothing about whether a site may be entered.

## Portability

The service is one small program on the web's standard `fetch` interface. It is designed for Cloudflare's free plan, and for any other host or a laptop by
changing two settings: where the files are, and where the cache is.
