# Design: clues and lookups

Motivation is in [proposal.md](proposal.md). This file says how. Words are those of `docs/guide/glossary.md` and of
`unify-layer`; two are new and are added with the build: **lookup** (how a value is found again) and **clue** (a value
that has a lookup). A claim about a library is marked *verified* (read in its documentation or measured, 31 December
2026) or *unconfirmed*, with the test that settles it.

## Context

### What was read

`AGENTS.md`; `openspec/config.yaml`; `docs/minetl/rebuild/NAMING.md`; `docs/COSTS.md`; `unify-layer` (design sections
1 to 9, 12 to 14, 16, 18; `plan.md`; `tasks.md`); `later-shared-work`; `s4-document-text`, `s5-links`,
`s6-document-layout`; `serve-layer`; `errata-sources`; `catalog/key_spaces.yaml`; `contracts/columns.py` and
`statement.py`; `producers/chunk.py`, `text.py`, `docx_text.py`; `unify/readers.py` and `map.py` on `unify-readers`;
`unify/matching.py`, `link.py`, `calls.py`, `questions.py`, `gaps.py` on `unify-run`. The CocoIndex skill and its
pages for text, embedding, data types and connectors; DuckDB 2.0's pages for full-text search, `vss` and `hf://`; the
Hub's dataset viewer; both pages for the satellite data. No data of the satellite set was downloaded.

### What is there already

The question put to this design was whether an extraction table beside each source would hold things twice. It would.

| Wanted | Is already | Where |
|---|---|---|
| a value read out of a text, with the words it was read from | a `statement` of origin `derived`, with `said` and the reader's name | `unify/readers.py`, `map.py`; one partition a source |
| a value that a model read | a `statement` of origin `inferred`; the reply whole in `calls.jsonl` | `unify-layer` sections 5 and 7 |
| a passage, a page, a table, a figure | a `piece`, keyed by the file's content, with `token_count` | `unify-layer` section 8; built today as `chunk` |
| a candidate tie between two things, with its method, score and evidence | a `link` row, used or not, with the reason | `unify/link.py` |
| a reference that finds nothing | a `link` with no `to_id` and `unused_reason = no_record` | the same |
| a paid result that a rebuild must not buy again | the published row, and the call's record | `calls.jsonl`; `attempt` (task 6.1) |
| the values that matching reads: names, positions, commodities, references | five files of `matching.extract`, chosen by constants in code | `unify/matching.py` |

So nothing new is extracted into a table of its own. **What is missing is small:** a property does not say how its
values are found again; what matching reads is not published, so nobody else can look anything up; there is no table
for vectors; and there is one function for pairs of records but none for a question.

### Constraints that shape it

No service that must stay up. No local model is planned (`unify-layer` section 3). Nothing that costs money without
the owner's yes. Free producers run for every record. Source data is never altered. A similarity never joins. Nothing
may say or imply that a mine is open, safe or accessible. `unify-layer`'s work up to task 2.3b waits for nothing here.

## Goals / Non-Goals

**Goals**

- One way to find related material across sources: from a record, a document, an image or a question.
- A model is given the few passages, rows or columns that a lookup found, never a whole document or table.
- Every row that was read out, cut, embedded or answered leads back to the publisher's row or file by one query.
- The parts that need no model and no money come first, and are useful alone.

**Non-Goals**

- A search service, an API, or ranking tuned by hand. Digitising and placing mine plans (their own change).
- Any table shaped for one application. Any judgement of access or safety.
- Replacing `matching`'s stated and near pairs, or the order of the join.

## Decisions

### 1. Three ideas, two of them already there

| Idea | Is | New |
|---|---|---|
| **Clue** | a statement whose property declares a lookup: a report number, a name, a position, a passage | no information. A view of `statement`, written as one sorted table so that it can be read by key |
| **Resolver** | one function for each kind of lookup: clues in, candidates out, each with a score and the reason | `resolve`, generated SQL. It is `matching`'s pair queries with the constants taken out |
| **Link** | what resolvers agree on, with the evidence | none: the `link` table as it is |

Tables added: **`clue`** and **`vector`**. Tables not added: an extraction table a source, a table of mentions, a table
of candidates, a table of questions, `piece_vector`, `chunk_embedding`.

**The owner's sketch, tested.** An `_extraction` child beside each source, like the errata child, is set aside. The
errata child is a source because people write it: it is an input. What is read out of a source is an output that can
be made again, and it already has its place, one partition a source (`statement/<source>`, `piece/<collection>`). The
part of the sketch that holds is the declaration: a lookup, and a vector space, are controlled entries of the
vocabulary that a property or a kind of piece takes on, as a mixin would.

**The architect's first view, tested.** It holds, with five changes:

| First view | Here | Why |
|---|---|---|
| six lookups, a satellite embedding one of them | five: `exact`, `name`, `place`, `words`, `vector`. The satellite set is a *space* of `vector` | one resolver serves every model; "never compared" becomes "one partition a space" |
| extraction is an output, one partition a source | there is no extraction output at all | `statement` and `piece` hold it |
| full text is the first tier | links are the first tier, then words over what the links left | a site's documents are a few hundred passages: ranking them needs no index. An index over everything is a later, measured step |
| a property declares its lookup | so does a kind of piece; and a relation needs no declaration | a passage is no property; a relation's value is already a record id |
| exact after normalising | the normal form is the record id; a written number is normalised by the reader that finds it | `readers.py` already turns "ML 1234" in a text into a key space and a key |

**Is it over-general?** In one place, and it is cut there. A scorer that weighs any mix of clues is not built. The
ways clues may combine stay a closed, named list (`LinkMethod`), each measured on golden pairs, as today.

### 2. How a property declares its lookups

One annotation, `lookup`, beside the five that `unify-layer` added to LinkML's shape. A value is a list. The vocabulary
file, `catalog/unify/minetl.yaml`:

```yaml
slots:
  name:
    range: string
    annotations:
      lookup: [name, words]            # found by its name key, and by its words
  report_reference:
    range: document                    # a relation: its value is a record id, so it is `exact` with nothing declared
  map_sheet_name:
    range: string
    annotations:
      lookup: [name]
  position:
    range: geometry
    annotations:
      lookup: [place]
  narrative:
    range: string
    annotations:
      lookup: [words, {vector: text_1}]   # the second only once the space below exists
enums:
  piece_kind:
    permissible_values:
      passage:
        annotations:
          lookup: [words, {vector: text_1}]
      figure:
        annotations:
          lookup: [{vector: ground_aef_1}]   # only as an example of form; no figure space is proposed
  vector_space:                        # a controlled list: one entry a model and revision
    permissible_values:
      ground_aef_1:
        description: The look of the ground in one year, from the publisher's own vectors.
        annotations:
          made_by: publisher           # we compute nothing: sampled where a thing lies
          source: xx_google_aef_annual
          dimensions: 64
          element: int8
          measure: dot
          per: year
      text_1:                          # absent until the owner answers question 1
        annotations:
          made_by: model
          model: <name>
          revision: <revision>
          sha256: <of the model's file>
          dimensions: 256
          element: float32
          measure: cosine
```

- `Lookup` is an enumeration in `contracts`: `exact`, `name`, `place`, `words`, `vector`. A vector lookup names its
  space; a space that the list does not hold is refused at load.
- **A space is a model and a revision.** Another model is another entry and another partition. Nothing reads two.
- `derive` may propose a `lookup` with a property, as it proposes a type or a unit. It is tried like any change.
- A property with no lookup is found only through its thing. Most are like that: a depth is not looked up.

| Lookup | For | Finds by | Never |
|---|---|---|---|
| `exact` | report, tenure, record numbers; any relation | equality of record ids | a near number: 1234 is not 1235 |
| `name` | names of sites, workings, places, map sheets | the name key of `unify/link.py`, equal; then spelling distance, as a proposal only | a commodity word folded away |
| `place` | positions and extents | distance on the ground, or inside an extent | a position whose frame is not placed (decision 12) |
| `words` | passages, narratives, titles | words in common, ranked | a link by itself |
| `vector` | passages (meaning); ground (look) | nearness within one space | a link by itself; another space |

### 3. `clue`

One row for each statement of a property that declares `exact`, `name` or `place`. Partition: the source, as
`statement`, so that licence, withdrawal and the memo are those of a source. Sorted by `lookup`, `key`.

| Column | Holds |
|---|---|
| `id` | `<statement id>\|<lookup>` |
| `lookup` | `exact`, `name` or `place` |
| `key` | the form that is compared: a record id; a name key; a grid cell |
| `of` | what the key is a key in: the kind for `exact`, the language for `name`, nothing for `place` |
| `subject_id` | the record whose clue it is |
| `property` | the property that gave it |
| `statement_id` | the statement it is a view of |
| `lon`, `lat` | for `place`: the point, or the centre of an extent |
| `confidence` | the statement's |
| the common columns | `source`, `licence`, `origin`, `producer`, `producer_version`, `input_hash`, `row_hash` |

- **A view in meaning, a file in fact.** It holds nothing that `statement` and the vocabulary do not. It is written
  because a Parquet file is found by key only where it is sorted by that key, and `statement` is sorted by record.
- **Words and vectors are clues too, and are not copied.** The words stay in `piece.text` and `statement.text`; the
  vector stays in `vector`. A row of `clue` for them would hold the text twice.
- **The grid cell** is a key of DuckDB's `spatial` (`ST_QuadKey`, *unconfirmed* that it is in the version installed:
  task 2.1 tries it; else the two numbers of a rounded longitude and latitude). No H3: it is no dependency of ours
  (`matching.py` says the same).
- **It is `matching.extract` made public.** `extract` picks names, positions and references by four constants
  (`NAMES`, `POSITION`, `COMMODITIES`, `SAME_AS`). `clue` picks them by the vocabulary's `lookup`. When `unify-layer`
  has passed task 2.3b, `extract` may read `clue` (task 6.2), with the check that every pair is the same.

### 4. `vector`

Replaces `piece_vector` (`unify-layer` section 8) and `chunk_embedding` (`later-shared-work`). Partition: the space.

| Column | Holds |
|---|---|
| `id` | `<subject_id>\|<space>\|<starts>` |
| `subject_id` | a piece's id, a statement's id, or a record's id |
| `space` | a term of `vector_space` |
| `starts` | the year the vector is of; empty for a text |
| `vector` | the numbers, in the element type that the space declares |
| the common columns | as above; `source` and `licence` are the subject's, or the publisher's for a publisher's vectors |

- **Computed from what is mapped, never mapped by a source.** A text vector is made from a piece's text or a
  statement's. A ground vector is read from the publisher's file at a thing's position. A source that publishes vectors
  is an ordinary source with a catalogue entry; its files are stored as served.
- **Read back with a cast.** A fixed-size list in Parquet comes back from DuckDB as a plain list, and
  `array_cosine_similarity` refuses it until it is cast to `FLOAT[n]` (*verified* by running it, DuckDB 2.0.1).
- **No index.** Nearness is an exact scan of the rows that the other lookups left (decision 6). DuckDB's HNSW index is
  experimental, must fit in memory, and is kept on disk only behind a flag that warns of lost data (*verified*, its
  page). It is not used.
- **Whether one facet may hold `int8` in one partition and `float32` in another** is not settled by what was read. If
  it may not, every space is `float32` and the publisher's bytes stay in its own table. Task 5.1 settles it.

### 5. One set of provenance columns

Every row that was read out, cut, embedded, linked or answered names where it came from in the same words. All of
them exist; none is new.

| Says | The one name | On |
|---|---|---|
| the source; its licence | `source`, `licence` | every facet row |
| who said the value | `origin` | every facet row |
| what made the row, and from what | `producer`, `producer_version`, `input_hash` | every facet row |
| the publisher's record | `record_id` | `statement`; `link.from_id`; `clue.subject_id` |
| the publisher's row | `row` | `statement` |
| the file | `sha256` | `piece`, `blob`; the key `sha256` of a statement's `evidence` |
| the place in the file | `page`, `box`, `span_start`, `span_end` | `piece`; the same keys in `evidence` |
| the words | `said` | `statement` |
| the row it was made from | `statement_id` on `clue` and `cell`; `subject_id` on `vector`; the key `statement_id` of a link's `evidence` | |
| the model | the space, for a vector; `call_id` in `evidence`, for an answer, which leads to `model`, `revision` and the tokens in `calls.jsonl` | |
| how sure | `confidence` | `statement`, `link`, `clue` |
| when it was read | `as_at` | `statement` |

**Records that differ today, and what would change.** None is changed by this change; each is named for its owner.

| Record | Differs | Would change |
|---|---|---|
| `chunk` | names its document, not its file; no `sha256` | task 5.2 of `unify-layer` makes it `piece`, keyed by the file. Keep `span_start` and `span_end` as built, in place of the one `span` of section 8 |
| `chunk.word_page` | not `page` | nothing: it is the publisher's Word numbering, which is another meaning, and pages are never invented |
| `document.file_sha256` | `sha256` under another name | goes with task 5.1 |
| a reader's statement | the reader's name is in `evidence.reader`, with its version inside the name (`dimensions_v1`); `producer` is the mapper. The words are in `said` and again in `evidence.quote` | `trace` reads `reader` from the evidence. Saying the words once is `unify-layer`'s to decide |
| `calls.jsonl` | `sha256` is the hash of a model's file | nothing: it is still the hash of a file |
| `ocr_text` (a table of a source) | its producer's version is in the file's metadata, not a column | nothing: a table resource has the publisher's columns (`NAMING.md` section 4) |
| `attempt` | not built | it records work, not a value. An inferred value names its call |
| a run | no row names one | none proposed. A row is reused by later runs, so a run is not a fact of the row. What made it is `producer_version` and `input_hash`; when it was published is the commit |

**`trace`** is a view over those columns: one row for each row of `statement`, `piece`, `vector`, `clue` and `link`,
with `id`, `table`, the names above, and `from_id`, the row it was made from. Leading anything back is one query:

```sql
WITH RECURSIVE back AS (
    SELECT * FROM trace WHERE id = $id
    UNION ALL
    SELECT t.* FROM trace t JOIN back b ON t.id = b.from_id
)
SELECT "table", id, source, record_id, "row", sha256, page, span_start, span_end, said, producer, producer_version,
       reader, space, call_id, confidence
FROM back;      -- the last row has a publisher's `row` or a file's `sha256`, and no `from_id`
```

### 6. One operation: `resolve`

```python
class Lookup(Named):
    EXACT = "exact"; NAME = "name"; PLACE = "place"; WORDS = "words"; VECTOR = "vector"

@dataclass(frozen=True)
class Clue:
    subject_id: str                 # a record, a piece, or a question's own id
    lookup: Lookup
    key: str | None                 # exact, name, place
    text: str | None                # words
    vector: Sequence[float] | None  # vector
    space: str | None
    of: str | None
    lon: float | None; lat: float | None; within_m: float | None

@dataclass(frozen=True)
class Candidate:
    subject_id: str
    found_id: str                   # a record or a piece
    lookup: Lookup
    score: float
    reason: str                     # "report number equal"; "name key equal, 412 m apart"; "3 of 4 words"
    clue_id: str | None             # the clue of the found thing that met ours

def resolver(lookup: Lookup) -> Callable[[Relation, Scope], Relation]:
    """The one signature. A relation of clues in, a relation of candidates out. It is set at a time: the same
    query serves one question and ten million records."""

def resolve(clues: Relation, among: Scope) -> Relation:
    """exact, then place, then name, then words, then vector. Each narrows what the next reads:
         found  = exact(clues)                          # each a hit by itself
         near   = place(clues, among)                   # a box, then true distance
         named  = name(clues, near or among)            # equal keys first; spelling distance proposes
         ranked = words(clues, pieces of found|named)   # BM25 over the survivors only
         alike  = vector(clues, the same survivors)     # only for a space that exists
       Candidates are returned as they are, each with its lookup and reason. Nothing is added up here."""

def links_of(candidates: Relation, methods: Sequence[Method]) -> Relation:
    """`link` rows, by the closed list of methods (below). A candidate that no method takes is a link that is not used,
    with the reason, as today."""
```

**The three callers.**

| Caller | Clues | Among | Writes |
|---|---|---|---|
| matching (`same`) | every record's | records of the same kind, by area | `link`, then the join. **Unchanged:** `stated`, `place_name` and `place` stay the methods, in their order, with their refusals |
| a thing's related material (`about`, `site_link`, `within`) | every record's and every piece's | all | `link` |
| a question | the question's, read by the readers | all, or one thing's links | nothing. A read never writes (D182) |

So search, matching and "the documents of this mine" are one operation. They differ in who calls and what is kept.

**Methods are named mixes, not weights.**

| `LinkMethod` | Is | Today |
|---|---|---|
| `erratum`, `stated` | one `exact` candidate | built |
| `place_name` | `place` and `name` agree | built |
| `place` | `place` alone, for a source that copies positions | built |
| `tenement_name`, `tenement`, `name` | the mixes of `site_document` (`producers/resolve.py`): an exact tenure with a name; a tenure; a name inside the stated extent | built there, under those names; they become rows of this list |
| `sheet_name` | a map sheet (`exact`) and a name in the same document | `s5-links` group B, not built |

- A new mix is a new name with its golden pairs. It is used only at its measured precision (`unify-layer` section 6).
- **`words` and `vector` are in no method.** They order what a method or a link has already found, and they propose.
  A candidate that only they found is never a link that is used: `UnusedReason.SIMILARITY_ALONE`, a new value.
- **A score is divided by how many things the clue could mean,** as `site_document` does. A name that forty sites
  share says little.
- **Where matching stays as it is:** the pairs of `same`, their order in the join, the refusals (`same_key_space`,
  `two_things`), and a compiled record. They decide ids. Nothing here re-orders them, and `resolve` is not put under
  the join until the same golden pairs give the same members (task 6.2).

### 7. A question, and how the lookup is picked

A question is a record that lasts one read. **The model picks a property; the property's declaration picks the lookup.**

1. The question's text is read by the same free readers that read a publisher's text (`unify/readers.py`): report and
   tenure numbers, map sheets, coordinates. Each finding is a clue of the reader's property.
2. Runs of capitalised words are looked up as names in `clue`. Those found are `name` clues.
3. The words left over are one `words` clue.
4. Only where a rule allows a model: it is shown the properties that have a lookup (name, one line, lookup) and answers
   with more clues as `{property, value}`. It writes no SQL and sees no vector.
5. `resolve` runs. The answer is candidates with reasons, and `trace` leads each to its publisher's row.

The command is `python -m minetl.runner find "<question>"`. It reads the stored tables, prints the candidates and
their way back, and writes nothing. With `--offline` it uses the four free lookups alone.

### 8. Worked example, on invented data

Acme County has a mines register (`xx_acme_mines`) and a reports library (`xx_acme_reports`). All of it is invented.

**The question:** "What does report AR 1234 say about water in the Ghost Lode shaft, near Haunted Hollow?"

| Step | Finds | Reason given |
|---|---|---|
| readers | `report_reference` = `urn:minetl:document:xx_acme_reports/AR1234` (exact) | pattern "AR" and a number |
| names in `clue` | "Ghost Lode" (key `ghost lode`); "Haunted Hollow" (a place) | name keys that exist |
| words | "water shaft" | what was left |
| `exact` | the document AR 1234. Not AR 1235, which a vector would also have returned | report number equal |
| `name` | sites 417 "Ghost Lode Mine" and 902 "Ghost Lode No. 2" | name key equal; the clue could mean 2 |
| `place` | 417 lies 800 m from Haunted Hollow; 902 lies 14 km away | within 2 km |
| a link that exists | `about`: AR 1234 to site 417, method `stated` | the publisher's own field |
| `words` | AR 1234 has 212 passages; 3 rank for "water shaft", first `…9c1e/p47/passage3` | 2 of 2 words |

The first passage reads: "The Ghost Lode shaft was found flooded to within 30 ft of the collar." The register also
holds, for site 417, a depth that the reader `depth_phrase_v1` took from the words "main shaft 120 ft deep".

**Back to the publisher,** with the query of decision 5 and each id in turn:

| `$id` | The rows that come back, last first |
|---|---|
| the passage | `piece` (page 47, characters 1,204 to 1,611, `chunk_text` 1) ← the file `…9c1e` ← its `blob_origin`: the library's address, and the row `AR1234` of its listing |
| the depth | `statement` (`derived`, reader `depth_phrase_v1`, said "main shaft 120 ft deep") ← row `417` of the register's table, column `REMARKS` |
| the link | `link` (`about`, `stated`) ← the statement of `REPORT_NO` ← row `417` |
| a vector of the passage, once a space exists | `vector` (space `text_1`) ← the passage, and on as above |

### 9. Fewer tokens for a model

A model is given what a lookup found, capped by a budget. It never gets a vector, and never a whole document where
three passages will do.

```python
def pack(ranked: Sequence[Piece], budget_tokens: int, most_per_document: int) -> Pack:
    """Take passages in order of score while the sum of `token_count` stays inside the budget. A passage is given
    whole or not at all. At most `most_per_document` from one document, so that one report cannot fill the budget."""
```

- **The budget** is a setting of the question's kind, in tokens, beside its model and effort. `token_count` is counted
  with the tokenizer named on the row, not with the model's own. A factor of 1.3 is allowed for that until it is
  measured on a hundred passages (*unconfirmed*; task 4.2).
- **What the model is told was left out.** A block of counts, never text: for each document, how many passages it
  has, how many were given, how many more matched (with their ids and sizes), and how many no lookup touched. The
  answer's schema has `more`: piece ids, or a page range, or another clue. The run then asks once more, inside the
  rule's budget. Through the API the model has no tools, so `more` is the only way it can ask.
- **How a missed passage is noticed.** A cheap search that misses makes a wrong answer look sure. Four guards:
  1. An answer must quote. A quote that is not in the passages given is refused (the check that exists for evidence).
  2. "Not stated" is accepted only when every passage of the narrowed documents was given. Otherwise the answer is
     recorded as *not found in what was given*, and the value stays missing with that reason.
  3. One question in twenty is asked again with the whole document, under the same rule. The share of answers that
     change is the lookup's miss rate, a row of `check`. A lookup over its bound is not trusted alone.
  4. Where the links say a document is about the thing and `words` finds nothing in it, that is said, not passed over.
- **An estimate for the worked question** (estimate, from measured sizes: 359 tokens a passage on average, 9,160 a
  report on average, over 1,289 stored reports). Without the lookup, the invented report of 212 passages is about
  76,000 tokens, and a site's six reports of average size about 55,000. With it: 3 passages, about 1,100 tokens, and
  about 300 for what was left out. **About 1,400 against 55,000 to 76,000:** a fortieth to a fiftieth.
- **Does it help the questions of `unify-layer`?** Mostly not, today. Its `table` and `vocabulary` questions show the
  vocabulary, about 8,000 tokens, the same each time and read from the cache at a tenth or a twentieth of the price.
  A lookup that picked 1,500 tokens of it would cost more, since they would not be cached, and a property that it
  missed would be invented a second time. It helps two kinds: `standard`, where the definitions of a few elements are
  wanted out of a whole standard, and `code`, where a list of terms is long. It will help the others when the
  vocabulary is too long to show whole. This is reasoning from the prices in that design, not a measurement.

### 10. The three uses, and what each reads

| Use | Reads | Gives |
|---|---|---|
| **(a) The right query for related documents and media** | `property` (the lookups), `clue`, `link`, `member`, `piece`; `vector` once a space exists | candidates with reasons; a pack inside a budget |
| **(b) Probing, exploring and mapping** | the links that found nothing, by the key space they name; `blob_origin` (files listed and not fetched); `catalog/key_spaces.yaml`; the rules | what to map or fetch next, as a row of `check`; new links on the next run |
| **(c) Cheap reading of meaning** | `piece.text` and mapped text, through the readers a mapping allows | `derived` statements with their words; they are the next clues |

- **A clue that finds nothing stays open by itself.** A stated reference with no record is a `link` with no `to_id`.
  Links are worked out on every run, so when the source that holds the record is mapped, the next run finds it. Nothing
  is queued. Today 240,689 stated links find no record (the lead's count). A view counts them by the key space they name: that list is
  the order in which to map or fetch.
- **Exploring is the same step again.** A document that is found is fetched under a rule, cut into pieces and read by
  the free readers. Its statements are new clues, and the next run resolves them. The bound is the rule: its scope is a
  query over `link`, and its budget is a number (`unify-layer` section 9). There is no loop to stop.

### 11. What is made again

| When this changes | Made again | Not touched |
|---|---|---|
| a part of a source's table | that part's statements, then that source's `clue` | other sources |
| a property's `lookup` | `clue` of the sources that state the property | statements |
| `name_noise.yaml` | name keys: `clue` of kind `name`, and matching | everything else |
| a file's text, or the splitter's version | that file's pieces; their vectors | other files |
| a reader's version | the statements of the columns that allow it | pieces, vectors |
| a model | a new space and a new partition, under its rule and budget. The old partition goes when the new one is whole | every other space |
| a new year of the satellite set | the rows of that year | earlier years |
| a thing's position | its ground vectors | others' |
| a question | nothing is stored | |

A vector is kept by the hash of its text and its space, so the same text is never embedded twice in one space, also
after the engine's state is lost: the published row is the copy. CocoIndex's embedders memoise each distinct text
(*verified*, its pages for `sentence_transformers` and `litellm`).

### 12. Spatial material, as far as search and links need

One shape was proposed for map sheets, cadastre, plans, sections, survey data and imagery: **material**, **frame**,
**feature**. Two of the three exist.

| | Is today | New |
|---|---|---|
| **Material** (a sheet, a layer, a photograph, a figure of a report, as published) | a GIS layer is a source's table. A scan is a `document` with a `blob`; a page or a figure of it is a `piece` | nothing |
| **Feature** (a kind, a geometry, the provenance) | a record of a kind (`working`, `place`, `tenure`) with a `position` or an extent, and `evidence` of file, page and box | nothing |
| **Frame** (what positions are measured in, its transform to the ground, the error, or "not placed") | only for a published CRS: `minetl.crs` in a table's metadata, and GeoParquet's `geo` made from it | the frame of a scan's pixels, of a mine grid, of a section line; and the transform |

**Frame is the only new thing.** A GIS layer is the easy case: its frame is known, so its features have ground
positions and give `place` clues at once. A scan is the hard one: its features lie in pixels until it is placed. Both
read alike in a query, because both are records with statements; they differ in whether a `place` clue exists yet.

What search and links need of it, and no more:

- A feature whose frame is not placed gives `name` and `exact` clues only: a shaft's label, a sheet's number.
- **A placing is a link.** It runs from the frame to the ground, and its evidence holds the points that tie them and
  the error. Once it is used, its features get ground positions as `derived` statements that name the link. Those are
  new `place` clues. A plan once placed so gives anchors for the next: the same step again.
- **Standards in place of a form of ours.** GeoParquet with PROJJSON for a published CRS: in use. STAC for sheets and
  imagery: a form in which `document` and `blob` rows of raster material could be published, not a table of ours; no
  source needs it yet. IIIF Georeference for a scan: a Web Annotation whose target is a region of an image and whose
  body is ground control points, each with `resourceCoords` in pixels and a WGS 84 point, and a `transformation` of
  type `polynomial` or `thinPlateSpline` (*verified*, its page). It fits, since `evidence` already uses Web Annotation
  selectors. **It has no field for the error of the fit** (*verified*), and it reaches only from an image to WGS 84:
  not a mine grid, not a section line. Those two, and the error, would be ours. They are the plans change's to set out.

**Does the abstraction carry plans?** It holds with one strain. An anchor (a shaft, a survey mark, a grid crossing, a
point of a plan already placed) is a clue. Placing is a resolver, but it takes its clues together and gives one
transform with residuals, not a candidate for each clue. That fits the signature only because a resolver takes a
relation and returns one: here the candidate is the frame, its score the residual. The provenance needs two things it
lacks: a `box` must say that it is in the pixels of the stored file, not of a rendering at some resolution; and a
position that is not on the ground must name its frame, since `geometry_wkb` is WGS 84 by rule. Nothing more on plans.

### 13. The test of completeness: one site's page

The owner named a target: one query by site must give what a live page about one Queensland site shows (the public
dossier of Mount Molloy Mine, read as a page only, 31 December 2026). No table is shaped for it.

| On the page | Given by | State |
|---|---|---|
| name, other names, type, status, size, commodity; the record table | `site`, `cell` | `unify-layer`, being built |
| position and its accuracy | `site.position`, `position_accuracy_m` | `unify-layer` |
| key figures: depth, length, production, grade | `site`; `event` for production | `unify-layer` (the register's tables) |
| a value's sources, and how sure | `cell` to `statement`; `trace` | `unify-layer`; `trace` is **this change** |
| 9 points where sources disagree | `cell.value_count > 1`, and every statement behind it | `unify-layer` (task 2.7); the query below keeps them |
| 26 documents | `link` of relation `about`; `document` | built as `site_document`; `unify-layer` tasks 5.1 and 5.3 |
| which passages of them matter | `words` over the pieces of those documents | **this change** |
| 28 figures of the reports, with page and class | `piece` of kind `figure` | `s6-document-layout` |
| geology: style, form, minerals, host rock, unit, age | `site` properties `of` a term | `unify-layer` |
| workings by type, from the register | `working`, the link `site_link` | `unify-layer` task 3.3 |
| 81 workings read from plans, a confidence each; levels | `working` records whose key space is the document; `inferred` statements | the tables: `unify-layer` task 5.4. The reading: the plans change |
| 12 nearest sites; 5 public places, with distance | the `place` lookup; `place` records from OpenStreetMap | **this change**; the places are `s5-links` |
| tenure over the site, with holder and dates | `tenure`, `party`, and a link by `place` | `unify-layer`, once that source is mapped; the link is **this change**'s `place` |
| six records merged; the first record; an id; a citation | `member`; the source cards | `unify-layer`. The id changes form at the cutover |
| analyses that can be asked for, with a cost | rules, `attempt`, the reasons for missing | `unify-layer` task 6.1; asking is `serve-layer` section 7 |
| posters; workings in three dimensions | | the plans change, and the application |
| map downloads; the address of the page | | `serve-layer` and the application |
| the safety notice; the layout; the wording | | the application. We say nothing of access |

**On the page, and with no home in any change.** This list matters more than the rest of the section.

1. **Ground marks from imagery** (14, a confidence each, with the image they were seen on). Reading imagery is an
   outline in `later-shared-work` and a task in no change. The tables would hold it (a record, an `inferred`
   statement, a file and a box); nothing makes it.
2. **Dates read from report text** (the timeline of production, exploration and recording). `s5-links` reads
   coordinates, map sheets and place names from passages. No reader or question reads a date or an event.
3. **Conditions that the reports describe.** The same gap: the register's own are mapped; those in report text have
   no reader. They would be the report's words, quoted, and never our judgement.
4. **The cited history.** Prose with a citation on each paragraph is a model's answer over chosen passages. This
   change chooses the passages. Where the prose is kept, and under which rule it is written, is in no approved change.
5. **A figure's title and scale.** `s6-document-layout` gives a figure a class and a caption. No change reads a scale.
6. **Bearing.** A link has `distance_m`. Nothing has a bearing. It can be computed by the reader of the data.
7. **Rules of law and of land** (what a person may dig, who must agree). Not data of ours, and any judgement of access
   is private by rule. It stays with the application, and is listed so that nobody looks for a table.

**The one query, by site.** Everything said of a site and of what is tied to it, each row with who said it and where,
and every disagreeing value kept:

```sql
WITH mine AS (                                   -- the site's own records
    SELECT id AS record_id FROM member WHERE thing_id = $site
), tied AS (                                     -- and every record one link away: documents, workings, tenure, places
    SELECT record_id, NULL AS relation, NULL AS method, NULL AS link_confidence, TRUE AS used FROM mine
    UNION ALL
    SELECT CASE WHEN l.from_id IN (FROM mine) THEN l.to_id ELSE l.from_id END,
           l.relation, l.method, l.confidence, l.used          -- unused links too, with their reason elsewhere
    FROM link l
    WHERE l.from_id IN (FROM mine) OR l.to_id IN (FROM mine)
)
SELECT t.relation, t.method, t.link_confidence, t.used,
       s.record_id, s.kind, s.property, s."of", s.text, s.number, s.unit, s.qualifier, s.term, s.starts, s.ends,
       s.said, s.origin, s.confidence, s.source, s.licence, s.as_at, s.evidence,
       c.statement_id IS NOT NULL AS is_shown,   -- the value that the choice took
       c.value_count                             -- more than 1: sources disagree, and every one is a row here
FROM tied t
JOIN statement s USING (record_id)
LEFT JOIN member m ON m.id = s.record_id
LEFT JOIN cell c ON c.thing_id = m.thing_id AND c.property = s.property
                AND c."of" IS NOT DISTINCT FROM s."of"
ORDER BY t.relation NULLS FIRST, s.kind, s.property, s."of", is_shown DESC, s.confidence DESC;
```

Passages are a second read, because they are large: `resolve` with a `words` clue, among the pieces of the documents
that the query returned. Nothing is averaged. A value that was not chosen is a row with `is_shown` false.

### 14. The framework's way, and what is ours

| Part | The framework's way | Used | Ours |
|---|---|---|---|
| splitting text | CocoIndex `RecursiveSplitter`: chunks with character offsets (*verified*). Its page does not say what `chunk_size` counts, and offers no tokenizer (*unconfirmed*) | not yet. `chunk_text` is built on `semantic-text-splitter`, a maintained library, and cuts by exact token count. Task 4.1 runs both on the pinned reports; CocoIndex's replaces it only if no passage is over the limit | none |
| embedding | CocoIndex `LiteLLMEmbedder` (hosted, or an endpoint of our own; batches of 64; memoised) and `SentenceTransformerEmbedder` (local; memoised) (*verified*). Its `Embedder` protocol is one method | whichever the owner's answer needs | for a static model, a few lines that give that protocol |
| memo | CocoIndex `memo=True` | yes | the published row as the lasting copy, as for `chunk` |
| a store for vectors | CocoIndex writes to LanceDB, Qdrant, Postgres and others (*verified*, its index of pages) | no: each is a service, or a second format | rows of Parquet |
| full text | DuckDB `fts`: `create_fts_index` on a table, `match_bm25`, a Porter stemmer by default; the index does not follow the table (*verified*). It is not installed on the iMac | over the survivors, in memory | none |
| nearness of vectors | DuckDB `array_cosine_similarity`, an exact scan (*verified* by running it) | yes | none |
| reading from the Hub | DuckDB `hf://` with globs and `@revision` (*verified*) | yes | none |
| the Hub's own search | the dataset viewer's `/search`: BM25 over every text column, the first 5 GB only, rows in file order and not by score, at most 100, no commit (*verified*) | pointed to for people; not a lookup of ours | none |
| finding related records | CocoIndex `resolve_entities`: names only, by embedding nearness and a model (*verified*, its index of pages) | no: a similarity may not join | **`clue`, `resolve` and the list of methods** |
| what a model is shown | none | | **`pack`** and the block of what was left out |

Ours, for the owner's agreement and an ADR: `clue` and `resolve` (question 3). `pack` is some fifty lines and is
reported with it.

### 15. Sizes and times

Measured on the iMac on 31 December 2026, on a copy that was removed after: two threads, and the machine under load
(load average 35), so the times are slow ones.

| Measured | Figure |
|---|---|
| passages stored | 32,894, of 1,289 reports: 11.8 million tokens, 37 million characters, 12 MB of Parquet |
| a passage; a report | 359 tokens; 25.5 passages and 9,160 tokens |
| statements stored | 2,484,972, in 130 MB |
| names | 159,498 statements, 108,909 different names |
| references | 169,534: 93,791 to documents, 29,714 to places, 21,265 to tenure, 13,811 to sites, 10,953 to parties |
| one equality over every statement | 0.04 s |
| the ten nearest spellings among all names | 0.07 s |
| two words sought in every passage, by a plain scan | 0.4 s |
| the ten nearest of 200,000 vectors, exact, from Parquet | 256 numbers: 2.8 s. 384 numbers: 5.7 s |
| 200,000 vectors as Parquet | 256 numbers: 190 MB as `float32`, 41 MB as `int8`. 384: 285 MB and 59 MB |

**Not measured:** the full-text index. `fts` is not installed on the iMac, and nothing was installed by hand. Task 3.1
installs it as a declared dependency and measures it; `unify-layer`'s experiment E6 is that task.

| Estimate | Today (142,000 sites; Queensland's 84,054 reports with a text) | At 10 million sites, 3 million documents |
|---|---|---|
| `clue` rows | about 480,000 | about 33 million: under 1 GB |
| passages | 2.1 million; 770 million tokens; about 0.8 GB | 77 million; 27 billion tokens; about 28 GB |
| text vectors, 256 numbers | 2.0 GB as `float32`, 0.4 GB as `int8` | 73 GB, or 16 GB |
| an exact scan of every text vector | about 30 s: so never unnarrowed | not done: narrowed first, a few hundred rows |
| a paid embedding of every passage, at 0.02 US dollars a million tokens | about 15 dollars once | about 540 dollars once |
| ground vectors: one point a site, 9 years, 64 bytes each | 82 MB | 5.8 GB |

The price is one provider's list price for its cheapest model, read on its pricing page on 31 December 2026. A static
local model costs nothing to run; its speed on the iMac is not measured.

### 16. The satellite set: an example, not planned

Nothing here is a task. It is kept to show that a publisher's vectors fit `vector` as one more space.

AlphaEarth Foundations Satellite Embedding, version 1, annual. Read from the publisher's page, the registry page of the free copy, and the page of
that copy's host. Nothing was downloaded.

| | |
|---|---|
| Licence | CC-BY 4.0 |
| Credit, as its pages ask | "The AlphaEarth Foundations Satellite Embedding dataset is produced by Google and Google DeepMind." The free copy's registry page adds the date of access and its own address |
| Years | 2017 to 2025 by the publisher's page and by the host of the free copy. The registry page of the free copy says 2018 to 2024: the two disagree, and its own listing would settle it |
| Form | Cloud Optimized GeoTIFF, 8,192 by 8,192 squares of 10 m, 64 channels of signed 8-bit numbers, one UTM zone a folder; -128 is no data. The numbers are turned back by `(v / 127.5)² × sign(v)`, and a vector then has length 1 |
| An index | `aef_index.parquet`: each file's footprint, zone and year |
| The free copy | hosted by a third party, "not officially supported" by the publisher; its files are stored bottom-up, and its page says to read them through the `.vrt` beside each |
| The publisher's own bucket | "provider pays" as of July 2026, by its page |
| Not stated on any page | the block size inside a file, so what one site costs to read; whether two years may be compared |

- It is an ordinary source with a catalogue entry. Its windows are fetched through our client by the connector that
  reads windows of grid files today, chosen by `select: {near: site}`, and stored as served.
- `vector` rows of the space `ground_aef_1` are read from the stored windows at each thing's position.
- **What it may say.** That two places looked alike from above in a year. Nothing of a mine's state. A candidate found
  only by it is never a link that is used, and no card, column or reason of ours words it as a condition of the site.

### 17. How it is measured that a lookup finds the right things

The measures are rows of `check`, each with its figure and its bound, as `unify-layer`'s golden measures are.

| Lookup | Golden | Measure | Bound |
|---|---|---|---|
| `exact` | every key | finds itself, and nothing whose key differs | precision 1.0: one failure stops the build |
| `name`, `place` | the publisher's own stated links whose target exists (13,811 to sites today), the link hidden | of the hidden, how many the lookup finds, and how many it finds wrongly | published; a method is used at its measured precision |
| `words` | passages that a reader took a value from: a question made of the site's name and the property's word must bring the passage back inside the budget | found within the budget | published; under it, the lookup is not trusted alone (decision 9) |
| `vector` | the same questions, counting only what `words` missed | what it adds at the same budget | **a space is adopted only if it adds**, and the figure is in the owner's question |

Golden rows come from what publishers state and what readers found, so they cost nothing to make. They are fixed in
a file, never edited to pass.

### 18. What it takes over, named and not edited

| From | Taken over | Left there |
|---|---|---|
| `later-shared-work` | `chunk_embedding`, `embed_chunks`, the `Embedder` port; the extension `query-embedding`; group A1, retrieval by meaning | everything else |
| `s4-document-text` | nothing built. `chunk`'s `token_count` and spans are read as they are | text and passages |
| `s5-links` | how what its readers find is looked up: "a search by area finds it"; the names of the `site_document` methods as rows of the method list | the readers themselves, and the place names |
| `s6-document-layout` | the embeddings it dropped | layout, figures, OCR |
| `unify-layer` | section 8's paragraph on search, `piece_vector`, experiment E6 | every table. Nothing of it waits |
| `serve-layer` | nothing. "Search is later" stays true of the service; this gives it tables to read | the service |

### 19. Weighed and set aside

| Set aside | Why |
|---|---|
| an `_extraction` table beside each source | it would say again what `statement`, `piece` and `link` say (decision 1) |
| a vector for every lookup | a vector cannot tell report 1234 from 1235, nor one "Lady Jane" from another |
| a vector database, or DuckDB's HNSW index | a service, or a second format; experimental and in memory (decision 4) |
| a published full-text index now | not needed while a search is narrowed by links first; measured before it is decided (task 3.4) |
| the Hub's `/search` as our lookup | the first 5 GB, no ranking, no commit (decision 14) |
| one score from weights over all clues | nobody can say why it matched; a named method can be measured and refused |
| a model that writes the search | it picks a property; the declaration picks the lookup (decision 7) |
| a table of questions, or of candidates | a read never writes; a candidate worth keeping is a `link` |
| mentions as tables of their own | `s5-links` already made them statements |
| a paid embedding service for readers | a reader would need a key and a service to ask a question |
| H3 | no dependency of ours |
| a `run` column | a row outlives its run (decision 5) |

## Risks / Trade-offs

- **`clue` says again what `statement` says.** → It is declared a view, built by one query, and has no column that a
  statement lacks. If reading `statement` by key proves fast enough over the Hub, it is dropped (task 2.5 measures).
- **A source a partition means one footer a source to open.** → Fine on a disk. Over the Hub at 589 sources it is
  unmeasured; task 2.5 times it, and the other layout is one partition a lookup.
- **Words miss what is said in other words, and OCR text is poor in places.** → The four guards of decision 9; the
  measured miss rate; a document's `usable_share` is shown with its passages.
- **A stemmer for English only.** → DuckDB's `stemmer` is a setting; a language with none is indexed unstemmed
  (*unconfirmed* which languages it has; task 3.1 lists them).
- **A similarity read as a fact about a mine.** → No method uses one; `SIMILARITY_ALONE`; the wording check of
  `unify-layer` covers the reasons that `resolve` writes.
- **A rows-of-one-source licence that binds** (OpenStreetMap's). → A clue is in its source's partition, so it stays in
  that source's files, as `unify-layer` requires of statements.
- **This design leans on tables that are not all built.** → Each task names what it needs; groups 1 to 3 need only
  what is built on `unify-run` and `unify-readers`.

## Migration Plan

None. Nothing published changes form. `clue` and `vector` are new tables; when either changes, it is built again from
`statement` and `piece` (D174).

## Open Questions

For the owner. Each is money, a local model, or something of our own in place of a framework's.

1. **Text vectors.** (a) None for now. (b) A static model on our own machine: about 30 MB, MIT, needs only `numpy`
   and `tokenizers`, no torch, no money; it reverses "no local model is planned". (c) A paid service through
   CocoIndex's `LiteLLMEmbedder`: about 15 dollars once for today's reports, about 540 at 3 million documents, and
   every reader then needs that service and a key to ask a question. (d) A transformer through CocoIndex's
   `SentenceTransformerEmbedder`: free, with torch, some gigabytes in the image. *Recommended: (a) until task 3.3
   shows what words miss; then (b), if it adds enough at the same budget. Never (c) for the asking side.*
2. **The satellite set as a source,** read at sites only: 82 MB today, no money, a public host's bandwidth.
   *Recommended: yes, after the word tier, one country first, and only as a way to propose.*
3. **`clue` and `resolve` as our own,** since no framework finds related records without joining on a similarity.
   *Recommended: yes, by an ADR.*
4. **A published full-text index** (a DuckDB file in the dataset, a new kind of path). *Recommended: not now; decide
   on task 3.4's figures.*

For the architect: whether CocoIndex's splitter replaces `chunk_text` (task 4.1 gives the figures); whether one
facet may hold two element types (task 5.1); and who owns the seven things of decision 13 that have no home.
