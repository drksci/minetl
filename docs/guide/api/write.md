# Write

> **Draft.** Designed, not built, and it comes after [Read](read.md): the first version of the API only reads.

A caller cannot write data. What it can do is ask for work: see what could fill a gap and the budget it takes, and request it.

## Options

`OPTIONS` is HTTP's way to ask what can be done with a resource. For a site it lists each gap, the [polyfills](../polyfill.md) that could
fill it, lightest first, each with its [budget](../polyfill.md#budget). The figures here are made up:

```http
OPTIONS /collections/site/items/urn:minetl:site:au_qld_minocc%2F493659 HTTP/1.1
Host: minetl.example
```

```json
{
  "ore_tonnes": [
    {
      "rule": "tonnage-in-text",
      "from": "report text already held",
      "origin": "derived",
      "budget": 0
    },
    {
      "rule": "tonnage-of-deep-sites",
      "from": "scanned report",
      "origin": "inferred",
      "budget": 10
    }
  ]
}
```

The list comes from the rules and from what each source allows, so a gap that nothing can fill has an empty list. With a grant in the request,
it shows only what that grant covers.

## Budget

For many sites at once, `dry_run` gives the same answer as one sum. It changes nothing and starts nothing. It says how complete the
answer is already, and the budget that filling the rest takes. The figures here are made up:

```http
POST /requests?dry_run=true HTTP/1.1
Host: minetl.example
Content-Type: application/json

{
  "ids": ["urn:minetl:site:au_qld_minocc/493659"],
  "properties": ["name", "status", "depth_m", "ore_tonnes"]
}
```

```json
{
  "asked": 4,
  "have": { "source": 2, "derived": 1, "inferred": 0 },
  "missing": { "not_asked": 1 },
  "fill": [
    { "rule": "tonnage-of-deep-sites", "cells": 1, "budget": 10 }
  ]
}
```

The same question of the same published version always gives the same number. So a caller can shape its question before it asks for any work. One
with 500 to use, whose first question comes to 4,200, can:

- ask about a smaller area, or fewer sites;
- ask for fewer fields;
- keep to the lighter rules, and leave the other gaps as they are.

Which of these is the caller's to decide, by its own rules. The caller may be a map, a script, or an AI agent that reaches the API through a tool
([MCP](https://modelcontextprotocol.io)). minetl states the number and holds to it, and chooses nothing for them.

## Requests

A read is answered at once, and no work is done while a caller waits. Where a [rule](../polyfill.md#rules) allows it, a read of a
missing value also leaves a request, which the next run takes. What keeps that safe is in [polyfill](../polyfill.md#requests).

<!-- figure: asking -->

In the example, `ore_tonnes` is `not_asked` and names a rule, so reading Mary Kathleen leaves one request for that cell. The caller reads
the site again later, with the `ETag` it has. While nothing has changed the answer is `304`. When a run has looked, the cell holds a
value, or `error`, or `not_fillable`.

## Grants

Work with a budget of 0, such as reading text already held, can be asked for by anyone. Anything more needs a **grant**: a signed token
([JWT](https://www.rfc-editor.org/rfc/rfc7519)) that the owner of the data issues to an application. It says:

| Claim | Example | Means |
|---|---|---|
| `sub` | `map-app` | who may use it |
| `exp` | 31 January | when it ends |
| `rules` | `tonnage-of-deep-sites` | which work it may ask for |
| `budget` | 500 | the most it may use, in all |

A grant never widens a rule. The smallest of three limits holds: the grant's, the rule's and the publisher's. The service can check a
grant but not issue one, and it uses nothing itself: the run does, and adds up what each grant has used. What was filled is published for
everyone, so the same work is not done twice.

## Batches

With a grant, an application asks for many values at once, without reading each thing:

```http
POST /requests HTTP/1.1
Host: minetl.example
Authorization: Bearer <the grant>
Content-Type: application/json

{
  "cells": [
    { "id": "urn:minetl:site:au_qld_minocc/493659", "property": "ore_tonnes" }
  ]
}
```

```json
{
  "cells": [
    {
      "id": "urn:minetl:site:au_qld_minocc/493659",
      "property": "ore_tonnes",
      "answer": "listed",
      "rule": "tonnage-of-deep-sites"
    }
  ]
}
```

A page of many things leaves no request, and neither does a cached answer, so a crawler cannot fill the list. If the list is lost,
every answer is the same as before, and a later read asks again.
