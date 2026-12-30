# Tasks

Not approved: see `proposal.md`. One pull request a task, with its tests, this file's tick and the documents it names.
Targeted tests while working; the whole fast tier once, at the gate. Groups 1 to 4 use no model, no network and no
money. **Needs** names what must be merged first; where it names nothing, `unify-run` is enough.

## 1. The declaration (free)

- [ ] 1.1 `Lookup` in `contracts` (`exact`, `name`, `place`, `words`, `vector`), with its conformance vector; `NAMING.md` section 6 and the glossary gain *lookup* and *clue*. Check: the vector passes; `git grep` finds no bare string compared for a lookup.
- [ ] 1.2 The annotation `lookup` in the loader of the vocabulary (`unify/model.py`), and the list `vector_space`. Check: a property with `lookup: [name, words]` loads; a vector lookup that names no listed space is refused and the message names both; a relation reports `exact` with nothing declared.
- [ ] 1.3 The lookups of today's properties, written in `catalog/unify/minetl.yaml`: those that `matching.py` names in `NAMES` and `POSITION`, the references, the narratives, and the piece kind `passage`. Check: a test lists every property with a lookup, and it holds each name of `NAMES` and `POSITION`.

## 2. `clue`, the three keyed lookups and the way back (free)

- [ ] 2.1 `clue` as a step for each source, memoised on that source's statements and the lookups of the properties it states; its columns in `contracts`; its entry in `facets.yaml`. It tries `ST_QuadKey` for the grid cell and says in the pull request which form was taken. Check: `test_clue.py`: every row names a statement that exists; a second build writes no file; a changed `lookup` rebuilds only the sources that state the property.
- [ ] 2.2 `trace`, the view, and the query that leads back. Check: on the pinned sample, a reader's statement, a mapped statement, a passage, a clue and a link each end at a publisher's row or a file's hash; a row that ends nowhere fails the test.
- [ ] 2.3 The resolvers `exact`, `name` and `place`, and `resolve` over them, each candidate with its reason. The name key is `unify/link.py`'s, called and not copied. Check: `test_resolve.py` on the Acme County fixture of the design: report 1234 finds one document and never 1235; "Ghost Lode" finds two sites and the place leaves one.
- [ ] 2.4 The golden rows for `name` and `place`: the publisher's stated links whose target exists, the link hidden; found and wrongly found as rows of `check`. Check: the two figures are printed for the pinned sample; a golden file that was edited to pass fails its hash.
- [ ] 2.5 The open references, counted by the key space they name, with whether the catalogue holds a source for it, as rows of `check`. Check: a fixture with a reference to an unmapped source counts one; after the source is mapped, the next build counts none and has asked nothing.
- [ ] 2.6 (lead) The time of one lookup by key over `clue` on the local store, and over `hf://` on a private scratch copy, against the same lookup over `statement`. Check: the three figures in `measurements.md` of this change, and the ruling: `clue` stays, changes its partition, or goes.

## 3. Words (free)

- [ ] 3.1 DuckDB's `fts` as a declared dependency, installed where `spatial` and `httpfs` are; the stemmers it has, listed. Check: the setup of a clean checkout installs it; a test builds an index over ten passages and ranks them. **Needs** the lead's word that installing it on the iMac is in order.
- [ ] 3.2 The resolver `words`: BM25 over the passages that the earlier lookups left, built in memory, a stemmer by the passage's language or none. It reads `chunk` today and `piece` when it exists. Check: on the fixture, "water shaft" ranks the flooded-shaft passage first among the report's passages; with no survivors it reads nothing.
- [ ] 3.3 The golden rows for `words`: passages that a reader took a value from, each with a question made of the site's name and the property's word. Found within the budget, as a row of `check`. Check: the figure for the pinned reports is printed.
- [ ] 3.4 (lead) `unify-layer`'s experiment E6, here: an index over every stored passage, its build time, its size and one query, local and over `hf://`. Check: the figures in `measurements.md`; the answer to question 4 of the design, for the owner.

## 4. Questions and packs (free)

- [ ] 4.1 CocoIndex's `RecursiveSplitter` beside `chunk_text` on the pinned reports: passages over the token limit, and spans that differ. Check: the two counts in `measurements.md`; `chunk_text` stays unless the first count is zero, and the architect rules. No producer is changed by this task.
- [ ] 4.2 The ratio of `token_count` to a model's own count, on a hundred stored passages, counted in a session. Check: the factor in `measurements.md` replaces 1.3 in the settings.
- [ ] 4.3 A question read into clues by the readers of `unify/readers.py` and by names found in `clue`; the command `find`. Check: `find --offline` on the Acme question prints the candidates of the design and their publisher's rows in under 5 s, and no file is written. **Needs** `unify-readers`.
- [ ] 4.4 `pack`: passages in order of score inside a budget, whole, at most a set number from one document; the block of what was left out; `more` in the answer's schema. Check: `test_pack.py`: no pack is over its budget; the counts of the block add up to the document's passages; a `more` for a piece id is served once and inside the rule's budget.
- [ ] 4.5 The guards: a quote that was not shown is refused; "not stated" with passages unshown is recorded as not found in what was shown; the reason for a missing value says so. Check: a fixture for each.
- [ ] 4.6 The second look at one question in twenty with the whole document, and the share of answers that change as a row of `check`. Check: on recorded answers of a session, the figure is printed; with no recorded answer nothing is asked. **Needs** a rule of `unify-layer` task 6.1.

## 5. Vectors (only on the owner's answers)

- [ ] 5.1 `vector` in `contracts` and `facets.yaml`, a partition a space; whether a partition may have its own element type, tried. Check: a fixture space of four numbers is written, read with its cast, and its ten nearest are right; a query across two spaces is refused.
- [ ] 5.2 A text space, as the owner answers question 1: the embedder behind CocoIndex's `Embedder` protocol, memoised, under a rule with a budget where it is metered. Check: a second run embeds nothing; a changed passage embeds one; `docs/COSTS.md` has its row. **Needs** the owner's answer.
- [ ] 5.3 The satellite set's catalogue entry: the free copy's address, its licence and credit as stated, the years as its own listing gives them. Check: `check` passes through our client; the block size of one file's header is recorded; nothing but the index and one header is read. **Needs** the owner's answer to question 2.
- [ ] 5.4 Ground vectors read at the positions of one country's sites, stored as served, and `vector` rows of their space. Check: a second run fetches nothing; a moved site reads one window; the card gives the credit and says what the vectors do not say.
- [ ] 5.5 What a space adds: the golden questions that `words` missed, at the same budget. Check: the figure as a row of `check`; a space that adds nothing is not declared on any property.

## 6. Joining up

- [ ] 6.1 The methods of `site_document` (`tenement_name`, `tenement`, `name`) as rows of the list of methods, each a named mix of lookups; `UnusedReason.SIMILARITY_ALONE`. Check: the same links by method as before; a candidate found by `words` alone is written unused with that reason. **Needs** `unify-layer` task 5.3.
- [ ] 6.2 `matching.extract` reads `clue`. Check: on the store of task 2.3b, every pair, every refusal and every member is the same, file for file. **Needs** `unify-layer` task 2.3b. Not before.
- [ ] 6.3 The ADR for `clue` and `resolve` as our own, with what CocoIndex and DuckDB offer and why neither is used for it. Check: the owner's answer to question 3 is recorded in it.
- [ ] 6.4 The one query by site of the design, as a test on the pinned sample: every value with who said it, every disagreeing value as a row, every link used or not. Check: for a fixture site with two sources that disagree on a depth, both rows come back and one is marked as shown.
- [ ] 6.5 The specs and `docs/minetl/rebuild/` updated. Check: `openspec validate --all --strict`; the fast tier once, with its result in the pull request.
