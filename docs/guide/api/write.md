# Write

> **Draft.** Designed, not built, and it comes after [Read](read.md): the first version of the API only reads.

A caller cannot write data. What it can do is ask for work: see what could fill a gap, learn how much work that is, and request it.

## Requests

A read is answered at once, and no work is done while a caller waits. Where a [rule](../polyfill.md#rules) allows it, a read of a
missing value also leaves a request, which the next run takes. What keeps that safe is in [polyfill](../polyfill.md#requests).

<!-- figure: asking -->

In the example, `ore_tonnes` is `not_asked` and names a rule, so reading Oak Hill leaves one request for that cell. The caller reads
the site again later, with the `ETag` it has. While nothing has changed the answer is `304`. When a run has looked, the cell holds a
value, or `error`, or `not_fillable`.

## Options

`OPTIONS` is HTTP's way to ask what can be done with a resource. For a site it lists each gap, the [polyfills](../polyfill.md) that could
fill it, cheapest first, and what each needs. The figures here are made up:

```http
OPTIONS /collections/site/items/urn:minetl:site:xx_survey%2F4417 HTTP/1.1
Host: minetl.example
```

```json
{
  "ore_tonnes": [
    { "rule": "tonnage-in-text", "from": "report text already held", "origin": "derived", "estimate": { "minutes": 0.1 }, "needs": null },
    { "rule": "tonnage-of-deep-sites", "from": "scanned report", "origin": "inferred", "estimate": { "requests": 2, "tokens": [9000, 30000] }, "needs": "grant" }
  ]
}
```

The list comes from the rules and from what each source allows, so a gap that nothing can fill has an empty list. With a grant in the request,
it shows only what that grant covers.

## Estimate

For many sites at once, an application asks for an estimate. `dry_run` changes nothing and starts nothing. It says how complete the
answer is already, and how much work filling the rest would be. The figures here are made up:

```http
POST /requests?dry_run=true HTTP/1.1
Host: minetl.example
Content-Type: application/json

{ "ids": ["urn:minetl:site:xx_survey/4417"], "properties": ["name", "depth_m", "ore_tonnes", "operator"] }
```

```json
{
  "asked": 4,
  "have": { "source": 2, "derived": 0, "inferred": 1 },
  "missing": { "not_asked": 1 },
  "fill": [
    { "rule": "tonnage-of-deep-sites", "cells": 1, "estimate": { "requests": 2, "tokens": [9000, 30000] }, "needs": "grant" }
  ]
}
```

The estimate is a range, from what the same rule has really used before. How many pages a report has is not known until it is
opened, so it is never a promise. The budget of the grant is what holds.

## Grants

Free work, such as reading text already held, can be asked for by anyone. Metered work, which uses up a publisher's patience, hours of a computer or a model's tokens, needs a **grant**: a signed token
([JWT](https://www.rfc-editor.org/rfc/rfc7519)) that the owner of the data issues to an application. It says:

| Claim | Example | Means |
|---|---|---|
| `sub` | `map-app` | who may use it |
| `exp` | 31 January | when it ends |
| `rules` | `tonnage-of-deep-sites` | which work it may ask for |
| `budget` | `{requests: 500, tokens: 2000000}` | the most it may use, in all, in the same parts as a rule's [budget](../polyfill.md#budget) |

A grant never widens a rule. The smallest of three limits holds: the grant's, the rule's and the publisher's. The service can check a
grant but not issue one, and it uses nothing itself: the run does, and adds up what each grant has used. What was filled is published for
everyone, so nobody pays for the same value twice.

## Batches

With a grant, an application asks for many values at once, without reading each thing:

```http
POST /requests HTTP/1.1
Host: minetl.example
Authorization: Bearer <the grant>
Content-Type: application/json

{ "cells": [{ "id": "urn:minetl:site:xx_survey/4417", "property": "ore_tonnes" }] }
```

```json
{
  "cells": [{ "id": "urn:minetl:site:xx_survey/4417", "property": "ore_tonnes", "answer": "listed", "rule": "tonnage-of-deep-sites" }]
}
```

A page of many things leaves no request, and neither does a cached answer, so a crawler cannot fill the list. If the list is lost,
every answer is the same as before, and a later read asks again.
