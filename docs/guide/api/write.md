# Write

> **Draft.** Designed, not built, and it comes after [Read](read.md): the first version of the API only reads.

A caller cannot write data. It can ask for work: see what could fill a gap, and request it.

<!-- figure: fill -->

## Options

`OPTIONS` is HTTP's way to ask what can be done with a thing. It lists each gap and the [polyfills](../polyfill.md) that could fill it, lightest
first:

```http
OPTIONS /collections/house/items/3 HTTP/1.1
Host: acme.example
```

```json
{
  "ghosts": [
    { "rule": "ghosts-from-letters", "from": "scanned letter", "origin": "derived", "budget": 3 },
    { "rule": "ghosts-from-letters-ai", "from": "scanned letter", "origin": "inferred", "budget": 6 }
  ]
}
```

A gap that nothing can fill has an empty list. With a grant in the request, the list shows only what that grant covers.

## Budget

For many houses at once, `dry_run` gives the same answer as one sum. It starts nothing:

```http
POST /requests?dry_run=true HTTP/1.1
Host: acme.example
Content-Type: application/json

{ "ids": ["1", "2", "3"], "properties": ["name", "status", "ghosts"] }
```

```json
{
  "asked": 9,
  "have": { "source": 8, "derived": 0, "inferred": 0 },
  "missing": { "not_asked": 1 },
  "fill": [{ "rule": "ghosts-from-letters", "cells": 1, "budget": 3 }]
}
```

The same question of the same published version always gives the same number. If it is more than the caller has, it can ask about fewer houses, ask for
fewer fields, or keep to the lighter rules. The caller may be a map, a script, or an AI agent that reaches the API through a tool
([MCP](https://modelcontextprotocol.io)).

## Requests

With a grant, the caller asks for the work:

```http
POST /requests HTTP/1.1
Host: acme.example
Authorization: Bearer <the grant>
Content-Type: application/json

{ "cells": [{ "id": "3", "property": "ghosts" }] }
```

```json
{ "cells": [{ "id": "3", "property": "ghosts", "answer": "listed", "rule": "ghosts-from-letters" }] }
```

The next run does it. The caller reads the house again later, with the `ETag` it has, and gets `304` until something has changed.

Where a [rule](../polyfill.md#requests) allows it, a plain read of one house leaves the same request. A page of many houses leaves none, and neither does a
cached answer, so a crawler cannot fill the list.

## Grants

Work with a budget of 0 can be asked for by anyone. Anything more needs a **grant**: a signed token
([JWT](https://www.rfc-editor.org/rfc/rfc7519)) that the owner of the data gives to an application.

| Claim | Example | Means |
|---|---|---|
| `sub` | `ghost-map` | who may use it |
| `exp` | 31 January | when it ends |
| `rules` | `ghosts-from-letters` | which work it may ask for |
| `budget` | 500 | the most it may use, in all |

The smallest of three limits holds: the grant's, the rule's and the publisher's. What was filled is published for everyone, so the same work
is not done twice.
