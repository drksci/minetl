# API

> **Draft.** The API is designed, not built. Today the data is read as [files](data.md), which needs no service at all.

The API answers an application that shows one house, or one screen of a map, where opening a file would take too long. A question and its answer:

```http
GET /collections/house/items/3 HTTP/1.1
Host: acme.example
```

```json "not_asked"
{
  "type": "Feature",
  "id": "3",
  "properties": { "name": "OLD MILL", "ghosts": null },
  "cells": {
    "name": { "value": "OLD MILL", "origin": "source", "source": "town_hall" },
    "ghosts": { "value": null, "missing": "not_asked" }
  }
}
```

Every value says who said it, and a gap says why it is empty. The answer can also show what would fill the gap and the budget that would take, before any work is done. The service keeps nothing of its own.

<!-- figure: accept -->

| Page | Answers |
|---|---|
| [Read](api/read.md) | How does an application ask for a house, over REST or GraphQL? |
| [Write](api/write.md) | How does it ask for what is missing, and how much work would that be? |
| [Cache](cache.md) | How is an answer found, and how long is it kept? |
