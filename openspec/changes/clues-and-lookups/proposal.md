# Proposal: clues and lookups

**Status: approved by the architect on 2026-12-31. It starts after `unify-layer` task 2.3b.** Design: [design.md](design.md).

## Why

The layer can say what a record states and which records are one thing. It cannot yet be asked "what else is there
about this?" from a report number, a name, a map sheet, a place or a sentence, and what it reads out of sources is
found only by code that knows where to look. A model that is asked about a site is given whole documents. This change
gives one way to find related material across sources, for a record, a document or a question, with the free parts
first.

The owner left the design open. The sketch was an extraction child beside each source, with embeddings as a declared
kind of extraction. Tested against what is built, most of it is there already under other names, and a table of
extractions would say it twice (design, "What is there already").

## What Changes

- **A property declares how its values are found again:** `lookup`, one annotation in the vocabulary, with five
  values: `exact`, `name`, `place`, `words`, `vector`. A vector lookup names its space, and a space is one model.
- **`clue`:** the statements of those properties, sorted by the key that is compared. It adds no information; it is
  what matching already reads, published.
- **`resolve`:** one operation, clues in and candidates out, each with a score and a reason. Matching, a thing's
  related documents and a question are its three callers. The ways clues combine stay a closed list of named methods.
- **`vector`:** one table for every vector, a partition a space. It replaces the planned `piece_vector` and
  `chunk_embedding`. Empty until the owner answers question 1 or 2.
- **`trace`:** a view that leads any row that was read out, cut, embedded or linked back to the publisher's row or
  file, by one query, with the provenance columns that exist today.
- **`pack`:** what a model is shown is what a lookup found, inside a budget of tokens, with a count of what was left
  out and a way to ask for more.
- **Measures** of each lookup as rows of `check`, from golden rows that cost nothing to make.
- **Not added:** an extraction table a source; a table of mentions, candidates or questions; a vector database; a
  search service; an index file (decided later, on figures).

Nothing published changes form, and nothing is **BREAKING**.

## Milestones

| | Shows | Needs | Time |
|---|---|---|---|
| L1 | a property's lookups are declared, and `clue` is built from the pinned statements | what is on `unify-run` | 2 days |
| L2 | a report number, a name and a place each find their record, with the reason, and each result leads back to the publisher's row | L1 | 3 days |
| L3 | words rank the passages of the documents that the links left; the miss rate is a figure | L2; `fts` installed as a declared dependency | 3 days |
| L4 | a question becomes clues with no model; a pack keeps to its budget and says what it left out | L3; the readers of `unify-readers` | 3 days |
| L5 | a space of vectors, only on the owner's answers | L3's figures; questions 1 and 2 | not planned |
| L6 | matching reads `clue`, with the same pairs | `unify-layer` task 2.3b | 1 day |

L1 to L4 use no model, no network and no money. **`unify-layer`'s work up to task 2.3b waits for nothing here**, and
no task of this change edits a file of that work before L6.

**Implementer:** Sonnet. **Reviewer:** Opus. Design and its review: Fable, one agent.

## How it is shown

On the pinned sample, each within its limit:

| Command | Expected | Limit |
|---|---|---|
| `uv run pytest -q tests/minetl/rebuild/unify/test_clue.py` | passes; a second build prints `0 clue files written` | 10 s |
| `uv run pytest -q tests/minetl/rebuild/unify/test_resolve.py` | passes: the Acme County example of the design, row for row; report 1234 never returns 1235 | 10 s |
| `uv run python -m minetl.runner find --offline "<the Acme question>"` | the three candidates of the design with their reasons, and the publisher's row of each | 5 s |
| `uv run pytest -q tests/minetl/rebuild/unify/test_pack.py` | passes: no pack over its budget; a quote that was not given is refused | 10 s |
| `uv run python -m minetl.runner unify --only check` | a row of `check` for each lookup, with its figure and bound | 60 s |

Success is each capability shown by its command, not an amount of data.

## What it may touch

- `src/minetl/contracts/**` and its vectors: `Lookup`, the columns of `clue` and `vector`, `UnusedReason.SIMILARITY_ALONE`.
- `src/minetl/unify/model.py` (the annotation), and new modules `clue.py`, `resolve.py`, `pack.py`, `trace.py`.
- `src/minetl/unify/steps.py` and `runner/__main__.py`: the steps and the command `find`.
- `src/minetl/unify/matching.py`: only in L6.
- `catalog/unify/minetl.yaml`; `catalog/minetl/rebuild/facets.yaml`; one source entry under `catalog/sources/`, in L5.
- `tests/minetl/rebuild/unify/**`.
- `docs/minetl/rebuild/NAMING.md`, a new ADR under `adr/`, `docs/guide/glossary.md`, `docs/COSTS.md`.

Anything else is out of scope. No other change is edited: what this takes over from `later-shared-work`,
`s4-document-text`, `s5-links`, `s6-document-layout` and `unify-layer` is named in the design and left in place.

## Owner decisions it touches

| Decision | How |
|---|---|
| Mainstream libraries before our own; nothing bespoke without agreement | `clue` and `resolve` are ours, since no framework finds related records without joining on a similarity. **Question 3.** |
| No service that must stay up | kept: lookups are queries over files. A paid embedding service for readers is set aside for that reason |
| Model calls are selective and behind rules | kept: L1 to L4 call none; a pack is what a rule's call is shown |
| No local model is planned (`unify-layer`) | untouched unless the owner chooses it. **Question 1.** |
| Nothing that costs money without the owner's yes | no task spends. **Question 1 (c).** |
| Source data is never altered; what we infer stands apart | kept: `clue` and `vector` point back; a publisher's vectors are stored as served |
| No judgement of access or safety | kept, and extended: no similarity makes a link that is used, and none is worded as a state of a site |
| No migrations (D174) | kept: both tables are built again from `statement` and `piece` |
| A read never writes (D182) | kept: a question stores nothing |

## Questions for the owner

In the design, "Open Questions", each with a recommendation: (1) text vectors: none, a static local model, a paid
service, or a transformer; (2) the satellite set as a source read at sites; (3) `clue` and `resolve` as our own;
(4) a published full-text index.

**Answers, 2026-12-31.** (3) The owner agreed that `clue` and `resolve` are our own, on DuckDB; task 6.3 writes the ADR.
The architect ruled on the rest, as recommended: (1) no text vectors until words measurably miss, and then a local model
or a paid service is the owner's to choose; (2) the
satellite set was an example of what an embedding can be and is not planned; (4) no
published full-text index now. The seven parts of the page that have no home (design, decision 13) are not taken in here.

## Capabilities

### New Capabilities

- `lookup`: how a value is found again: the declared lookups, clues, the one operation that resolves them, the rule
  that a similarity never joins, what a model is shown, and how each lookup is measured.

### Modified Capabilities

- `naming-and-contracts`: the names of the lookups, of `clue` and `vector`, and of the reason for a link that only a
  similarity found.

## Impact

- New tables in `drksci/minetl-facets`: `clue`, and `vector` once a space exists. A new command, `find`.
- One new dependency that is declared and not bundled: DuckDB's `fts` extension, installed as `spatial` and `httpfs`
  are. No new Python package in L1 to L4.
- `matching.py` changes only in L6, and only in where it reads from.
- No published file changes form. No cost: `docs/COSTS.md` gains rows only if the owner answers question 1 or 2.
