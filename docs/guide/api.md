# API

> **Draft.** The API is designed, not built. Today the data is read as [files](data.md), which needs no service at all.

A small service for applications that show one site or one screen of a map, where opening a file would take too long. It gives one thing
by its id, or the things in a box, with who said each value. It keeps nothing of its own.

| Page | Answers |
|---|---|
| [Read](api/read.md) | How does an application ask for a site, over REST or GraphQL? |
| [Write](api/write.md) | How does it ask for what is missing, and how much work would that be? |
| [Cache](cache.md) | How is an answer found, and how long is it kept? |
