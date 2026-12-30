# Write

> **Draft.** Designed, not built, and it comes after [Read](read.md): the first version of the API only reads.

An application can ask for more than is there. It gives its query a **budget**, and minetl finds what is missing and writes it, for this caller and everyone after:

```graphql "budget: 9"
query { house(id: 3, budget: 9) { name ghosts owner } }
```

<!-- figure: fill -->

## Plan

Ask for the cells without their values, and the answer is a plan. Each gap lists the [polyfills](../polyfill.md) that could fill it, the smallest budget
first:

```graphql "polyfills { how by with from budget }"
query HousePlan($id: ID!) {
  house(id: $id) {
    budget
    cells {
      ghosts { ...plan }
      owner { ...plan }
    }
  }
}

fragment plan on Cell {
  missing
  polyfills { how by with from budget }
}
```

```json '"budget": 9' '"missing": "not_asked"'
{
  "house": {
    "budget": 9,
    "cells": {
      "ghosts": {
        "missing": "not_asked",
        "polyfills": [
          { "how": "read", "by": "ghosts-from-letters", "with": "ocr-5",
            "from": "letters/old-mill.pdf", "budget": 3 },
          { "how": "model", "by": "ghosts-from-letters-ai", "with": "claude-haiku-5-5",
            "from": "letters/old-mill.pdf", "budget": 6 }
        ]
      },
      "owner": {
        "missing": "not_asked",
        "polyfills": [
          { "how": "model", "by": "owner-from-letters-ai", "with": "claude-haiku-5-5",
            "from": "letters/old-mill.pdf", "budget": 6 }
        ]
      }
    }
  }
}
```

A proposal has the same fields as a [finished value](read.md#provenance), with a budget where the confidence will be. The house's budget is 9: the
smallest for each gap, 3 and 6. A plan starts no work, and is the same for everyone.

## Loading

The same query does the work when it brings a budget. GraphQL's own keywords decide how the caller waits:

```graphql "@defer" "@stream" "$budget: Int = 0"
query House($id: ID!, $budget: Int = 0) {
  house(id: $id, budget: $budget) {
    name
    height_m
    ... @defer { ghosts owner }
    steps @stream { did on result }
  }
}
```

| | `budget` | Directive | The answer |
|---|---|---|---|
| Lazy | 0 | none | what is known, at once |
| Sync | 9 | none | complete, after the work |
| Async | 9 | `@defer` on fields, `@stream` on lists | what is known at once, the rest as it comes |

- The polyfill with the smallest budget is used first. If it does not fit, the gap stays and keeps its proposals.
- Once started, work is finished even if the caller disconnects. The next query finds the value.
- If the work takes longer than a connection can stay open, the gap says `pending`. The same query, sent later, has the value.

## Steps

`steps` lists the work as it happens: what was fetched, read, asked and checked. Streamed, it lets an AI agent show its progress. A server for agents
([MCP](https://modelcontextprotocol.io)) can pass each one on as a progress message:

```json
{ "did": "fetch", "on": "letters/old-mill.pdf", "result": "2 pages" }
{ "did": "read", "on": "page 2", "result": "We counted seven on the stairs" }
{ "did": "ask", "on": "claude-haiku-5-5", "result": { "owner": "M. Moss" } }
{ "did": "check", "on": "page 2", "result": "the words are there" }
```

## Grants

A budget of 0 is for anyone. Anything more needs a **grant**: a signed token
([JWT](https://www.rfc-editor.org/rfc/rfc7519)) that the owner of the data gives to an application, sent as the usual `Authorization` header.

| Claim | Example | Means |
|---|---|---|
| `sub` | `ghost-map` | who may use it |
| `exp` | 31 January | when it ends |
| `rules` | `ghosts-from-letters` | which work it may ask for |
| `budget` | 500 | the most it may use, in all |

The smallest of three limits holds: the grant's, the rule's and the publisher's. What was filled is published for everyone, so the same work
is not done twice.
