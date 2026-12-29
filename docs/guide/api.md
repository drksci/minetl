# API

> **Draft.** The API is designed, not built. Today the data is read as [files](data.md), which needs no service at all.

A small service for applications that show one house or one screen of a map, where opening a file would take too long. It keeps nothing of its own.
**The answer shows its own gaps:** what is missing, how it could be found, and what that would take, before anything is spent.

<!-- figure: accept -->

| Page | Answers |
|---|---|
| [Read](api/read.md) | How does an application ask for a house, over REST or GraphQL? |
| [Write](api/write.md) | How does it ask for what is missing, and how much work would that be? |
| [Cache](cache.md) | How is an answer found, and how long is it kept? |
