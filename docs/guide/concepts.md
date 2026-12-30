# Concepts

minetl turns the lists of many offices into one table, and every value in it says where it came from. You describe the lists. The table is worked out from them:

**Table = F(published lists)**

When a list changes, or the way it is understood does, only what depends on it is worked out again. This page follows one number, the ghosts of Raven Hall, from an office's list to
the answer. The county is [made up](examples.md).

<!-- figure: layers -->

## Source

A **source** is one list that an office publishes. You describe it in an entry, which says where it is and how to read it:

```yaml "kind: file"
xx_town_hall:
  country: XX
  url: https://townhall.acme.example/town_hall.csv
  kind: file
  options: {format: csv}
```

`kind` names a **connector**, the code that speaks one protocol. There are connectors for 11 kinds of service, from a CSV file to a map server, so most sources need an entry and no code. [Catalogue](catalogue.md), [connectors](connectors.md)

## Snapshot

A **snapshot** is the record of one fetch. The bytes are kept exactly as the office served them, under their SHA-256, and are never changed:

```text title="town_hall.csv, 4cef3028…" "RAVEN HALL,3"
HOUSE_NO,HOUSE_NM,GHOST_CT,HT_FT,STATUS,LON,LAT
1,RAVEN HALL,3,30,HAUNTED,0.00100,0.00200
```

The next fetch adds a snapshot beside this one. Everything that follows is made from the bytes, so it can be deleted and made again, and no mistake above this line is final. The price is that the
data is stored twice. [Source](source.md)

## Statement

A **statement** is one fact, with the office that said it. The Town Hall has a column for ghosts, and the Tourist Board hides its number in a sentence. As statements, the two can be compared:

| About | Says | Said by | Where |
|---|---|---|---|
| house 1 | `ghosts` 3 | Town Hall | `GHOST_CT` |
| house 1 | `ghosts` 13 | Tourist Board | `about`: “13 ghosts, best seen at midnight” |

`ghosts` is a shared word, and the set of shared words is the **model**. Nobody designs it first. An AI proposes what each new column means, a test decides whether that is used, and a column that is not understood is shown as a
gap. *Being built: today's meanings were written by hand.* [Model](model.md), [map](map.md)

<!-- figure: vocabulary -->

## Match

A **match** says that records of two offices describe one house, and why: here, 11 metres apart and the same name. Their statements then belong together. A fixed order picks the answer to show, and the
other is kept beside it. From the answer you can go back to the byte. [Match](match.md)

<!-- figure: trace -->

## Polyfill

A **polyfill** finds a value that no list has, when somebody asks for it. The Old Mill's ghosts are only in a scanned letter, so the first question costs a fetch and a reading, and the next one costs nothing:

```graphql "budget: 3"
query { house(id: 3, budget: 3) { name ghosts } }
```

The Ghost Society has 1,000 letters. To scan them all first and have an AI read them would take a budget of 9,000. If people ask about 40 houses, with a letter each, it takes 360. A value found this way says how it was found, so an
application can refuse it. *Designed, not built.* [Polyfill](polyfill.md), [API](api.md)

## Ripple

A **ripple** is what an update sets off. Each step remembers what it was made from, so when the Town Hall corrects one number, its table and the houses of that county are made again, and nothing else. The same
holds when the meaning of a column changes. *Built for the source layer, and coarser than this in the unify layer today.* [Ripple](ripple.md)

<!-- figure: change -->

## Stream

A **stream** passes work on as soon as there is some, instead of waiting for all of it. Four servers are asked at once, and a source that is done is decoded while the others are still being fetched. From end to end it goes page by page:
a page becomes rows while the next is on its way, and an answer arrives with what is known, then fills in. *Asking and decoding side by side is built. Page by page is a draft.* [Read](read.md#streaming), [API](api/write.md#loading)

<!-- figure: stream -->
