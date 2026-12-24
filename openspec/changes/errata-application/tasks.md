# Tasks

On hold until the mapping layer (`mapping-as-built`) is approved. These were 3.1 to 3.5 of `errata`.

## 1. Applying them

- [ ] 1.1 `corrected`, for `replace`, `clear` and `exclude`, called by `statement`; that source's errata in its input hash. Verify: a changed erratum redoes its own source and no other; the files under `tables/` are byte for byte the same.
- [ ] 1.2 `link` and `unlink` in `site` and in the producer of `site_document`. Verify: a pair is joined, a pair is parted, and a pair joined again through a third record is held.
- [ ] 1.3 The facet `erratum_use` and `erratum_id` on `statement`. Verify: a test goes from a corrected value of a site to the publisher's cell by the published tables alone.
- [ ] 1.4 The holds: a conflict, no list. Verify: each leaves the published facets as they were, and `run` says why.
- [ ] 1.5 At the cutover: the 11 decisions on documents and grouped sites become rows, and their YAML and its reader are deleted in the same step. Verify: `errata` reports them `applied`, and nothing in `src/` reads `documents` or `members` from `catalog/dossier/sites/`.
