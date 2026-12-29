# ADR 0010: Corrections are data, read as a source; matching and applying them is our code

**Status:** accepted by the architect, 2026-12-24, in the change `errata`, under the owner's delegation of that day. The
list, its checks and the dry run are built; applying errata is in the change `unify-layer` (`errata-application` was closed into it on 2026-12-28).

**Context.** The owner asked for a way to store errata that does not need a merge for each. The inventory in the change
found about 15 decisions about single records, with no good place, and many settings that say how to read a source, which
have one. Publishers' data is never altered (D176).

**Decision.** One CSV, `errata/errata.csv` in `drksci/minetl-facets`, is read as the source `xx_minetl_errata` by the
ordinary connector. A row names one record, one of six operations (`replace`, `clear`, `exclude`, `link`, `unlink`,
`note`), a reason, evidence, and the publisher's value when it was written. If that value has changed, the erratum is
`stale` and not used. A malformed list is refused whole and the last good one stays. Errata are applied to a copy, where
the shared model is built, and each use is published in `erratum_use`. CRS, units, crosswalks and other settings of a
whole column stay in the catalogue.

**What is ours, and why.** Finding the record, comparing the guard, applying the operation and reporting what no longer
fits. No tool we found does this.

**Alternatives.** YAML in `catalog/`: a merge and an edition of about 90 minutes for each. DuckDB SQL: a statement can do
anything, so it cannot be checked before it runs, and it carries no reason and no sign that it is out of date. JSON Patch
(RFC 6902): has the guard, `test`, which we borrow, but addresses a document by a path and not a record by its key. JSON
Logic: decides, cannot set. Table Schema: checks, does not correct. SSSOM: maps terms, and stays for the crosswalks. The
Hub's revisions and pull requests: used for history and proposals; they apply nothing.

**Consequences.** A correction is live on the next run, not on the commit, and has no reviewer before it: nothing we found
on the Hub blocks a commit, so the checks run when the list is read. A changed erratum redoes its whole source, then
`site`. Two errata on one cell hold that source at its last good facets until a person settles it. An operation is added
when a second real case needs it.

**Revised, 2026-12-29 (D188).** One list for every source is replaced by a child source for each, `<source>_errata`. The
operations, the guard and the reasons above stand. What changes is the place: a correction touches only its own source, a
source is withdrawn together with its corrections, and nobody edits a file. Until the change `errata-sources` is built, the
one list stays in use.
