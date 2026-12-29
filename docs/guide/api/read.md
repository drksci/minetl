# Read

> **Draft.** This page describes a design that is not built, and the address in the examples is made up. Today the published
> [files](../data.md) are the way to read the data. An earlier, smaller service of files runs behind the
> [live page](https://drksci.com/dossier/minetl), and this one is to replace it.

The API answers a question about one thing or one area over HTTP. An answer says who said each value, how sure they are, and why
a value is not there. It adds nothing to the data.

<!-- figure: answer -->

It reads the [unified](../ontology.md) tables. How an answer is found and kept is on the
[Cache](../cache.md) page.

It gives one thing by its id, or the things in a box, with credit and licence in every answer. It never works out a value, and never
fetches or fills one while a caller waits.

The files stay the truth. Whoever has DuckDB reads them as before, and if the service is lost, nothing is.

## Example

Queensland and Geoscience Australia both record the Mary Kathleen mine, and the [unify layer](../match.md) makes their records one site. The
values below are real. An application asks for the site by its id:

```http
GET /collections/site/items/urn:minetl:site:au_qld_minocc%2F493659 HTTP/1.1
Host: minetl.example
```

```json
{
  "type": "Feature",
  "id": "urn:minetl:site:au_qld_minocc/493659",
  "geometry": { "type": "Point", "coordinates": [140.0118, -20.7454] },
  "properties": { "name": "MARY KATHLEEN", "status": "ABANDONED", "depth_m": 230, "ore_tonnes": null },
  "cells": {
    "name": { "value": "MARY KATHLEEN", "origin": "source", "source": "au_qld_minocc", "confidence": 1, "said": 5 },
    "status": { "value": "ABANDONED", "origin": "source", "source": "au_qld_minocc", "confidence": 1, "said": 4 },
    "depth_m": { "value": 230, "origin": "derived", "source": "au_qld_minocc", "confidence": 1, "said": 2 },
    "ore_tonnes": { "value": null, "missing": "not_asked", "rule": "tonnage-of-deep-sites" }
  },
  "attribution": [
    { "source": "au_qld_minocc", "publisher": "State of Queensland", "licence": "CC-BY-4.0" },
    { "source": "au_nat_mineview", "publisher": "Geoscience Australia", "licence": "CC-BY-4.0" }
  ],
  "commit": "9f2c41d",
  "notice": "Not for navigation or safety. A record says nothing about whether a site may be entered."
}
```

The id is minetl's own form. It looks like a URN, and `minetl` is not a registered namespace.

`properties` holds plain values, so a GIS program shows them as columns. `cells` says of each one where it came from. `said` counts the
statements that gave a value. Geoscience Australia calls the mine closed: that is kept, and the [order of choice](../match.md#values) put
Queensland's word first. The depth is `derived` because a rule read it out of a sentence.

## Interfaces

The same answers are offered through two interfaces. Both are generated from the [vocabulary](../ontology.md#vocabulary), so a new property appears
in each without anyone writing it twice.

- **REST**, in the shape of [OGC API Features](https://ogcapi.ogc.org/features/) and described by OpenAPI. QGIS, GDAL and other GIS
  programs read it as it is, and so does any HTTP client.
- **GraphQL**, with every kind and property and a list of named operations. An application gets a site with its workings and
  documents in one request.

| Address | Gives |
|---|---|
| `/`, `/conformance` | what the service is, and which parts of the standard it keeps to |
| `/collections` | one collection for each [kind](../ontology.md#model) of thing |
| `/collections/site/items?bbox=…` | the sites in a box, a page at a time |
| `/collections/site/items/<id>` | one site |
| `/collections/site/schema` | its properties, as JSON Schema *(ours, not in the standard)* |
| `/collections/site/coverage` | how full each property is, by origin and by reason *(ours)* |
| `/graphql?id=<operation>` | a named operation |
| `/openapi.json`, `/schema.graphql` | the two contracts |

A GraphQL operation is written once, kept with minetl's code under a name, and sent by that name:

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
GET /graphql?id=SiteWithDocuments&variables=%7B%22id%22%3A%22urn%3Aminetl%3Asite%3Aau_qld_minocc%2F493659%22%7D HTTP/1.1
Host: minetl.example
```

A query that is not on the list is refused. That keeps every answer cacheable and its size known. Questions nobody named in advance
are for DuckDB over the files, which has no such limit.

The service does not hand out files, blobs or map tiles. An answer links to them in the repository, which serves them directly.

## Provenance

Every value has an [origin](../polyfill.md#gaps) and a confidence. A caller says what it accepts, and the service gives the first
published value that passes. It never reorders and never works anything out.

- `origin=source,curated` accepts only values of these origins. Left out, it accepts all.
- `confidence=0.8` accepts only values at least this sure. Left out, it accepts any.

Suppose no publisher stated the operator, and an AI model inferred it from a report. A caller that accepts only
what publishers and people said gets no operator, and is told that one exists:

```http
GET /collections/site/items/urn:minetl:site:au_qld_minocc%2F493659?origin=source,curated HTTP/1.1
Host: minetl.example
```

```json
{
  "operator": { "value": null, "excluded": "inferred" },
  "ore_tonnes": { "value": null, "missing": "not_asked" }
}
```

The two are different. `excluded` means the caller's own filter left a value out. `missing` means the data has none, and gives the
unify layer's [reason](../match.md#values), unchanged.

To learn what there is before reading anything, a caller asks for a kind's coverage: for each property, how many values of each
origin, and how many missing for each reason.

## Completeness

`HEAD` gives what `GET` would, without the body. That is enough to see how complete a site is, and it costs almost nothing:

```http
HEAD /collections/site/items/urn:minetl:site:au_qld_minocc%2F493659 HTTP/1.1
Host: minetl.example

HTTP/1.1 200 OK
ETag: "6794ba34"
Minetl-Cells: source=2, derived=1, inferred=0, missing=1
Minetl-Budget: 10
Allow: GET, HEAD, OPTIONS
```

`Minetl-Budget` is the [budget](../polyfill.md#budget) that filling the gaps would take, by the lightest rule for each. In GraphQL every record
can give its own, for the fields the query names and no others:

```graphql
query DepthsInBox($bbox: [Float!]!) {
  sites(bbox: $bbox) {
    budget
    items { id budget depth_m ore_tonnes }
  }
}
```

```json
{
  "sites": {
    "budget": 20,
    "items": [
      { "id": "urn:minetl:site:au_qld_minocc/493659", "budget": 10, "depth_m": 230, "ore_tonnes": null },
      { "id": "urn:minetl:site:xx_survey/4502", "budget": 10, "depth_m": null, "ore_tonnes": 1200 },
      { "id": "urn:minetl:site:xx_survey/4519", "budget": 0, "depth_m": 12, "ore_tonnes": 300 }
    ]
  }
}
```

All but the first depth is made up. The first site lacks a tonnage and the second a depth, so each has a budget of 10; the third lacks nothing that was
asked for. The page's budget is their sum. A gap that nothing can fill adds 0, and says so in its `missing`. What each gap could be filled with is a
question for [`OPTIONS`](write.md#options).

## Safety

Old mine workings are dangerous and recorded positions can be wrong. Every answer carries the same notice, and the service has no
field, filter or sort about access. A record says nothing about whether a site may be entered.

## Limits

A page holds at most 100 things, and one request reads at most 20 files. A box can be any size, and is read a page at a time.

Reading needs no account and no token: every byte is public in the repository already.

## Portability

The service is one small program on the web's standard `fetch` interface, with two seams: where the repository is, and where the cache
is. It is designed for Cloudflare's free plan, and for any other host or a laptop by changing those two. Its behaviour is a list of
requests with the answers they must get; an implementation that passes them is the service.

## Later

Not in the first version: [requests](write.md), search by name, and map tiles as one file in the repository. Until search is built, Hugging
Face's own viewer searches and filters the published tables.
