# Tasks

Group A is sprint 2 (tasks 2.2 and 2.7 of `docs/minetl/rebuild/SPRINTS.md`), one worker, and finishes #246. Group B is
**after the cutover** (review of sprint 2, ruling 8): B.1, B.2 and B.3 are three workers side by side, each with its own
files; B.4 follows them.

## A. Links from what the publisher states (sprint 2)

- [x] A.0 `site_document` from title, tenement and stated extent; tests in `tests/minetl/rebuild/test_resolve.py` (#246).
- [x] A.1 Wire it: an entry in `runner/derived/links.py`, parameters and the stop-word list in its input hash. Verify: `run` on the fixtures builds and publishes `site_document`; a second run calls nothing; adding a site runs only this producer.
- [x] A.2 The publisher's own links, `method` = `stated`. Verify: counts of what `REPORT_IS_OF_SITE_MINE` holds are in the pull request before any code; fixture expectations; a stated link outranks every other method for the same pair.
- [x] A.3 `document_extent` from the records' stated geometry (`producers/extent.py`). Verify: fixture expectations; the CRS is converted, or recorded as unnamed; an envelope that only repeats a finer shape gets no row.
- [x] A.4 Precision. Verify: 30 links of each method, drawn with a fixed seed from the real store, read by hand against the titles; the counts are in `MEASUREMENTS.md`, and the "Hill Prospect" case of #246 is a test.
- [x] A.6 No link from an extent alone (task 2.7, before `site_document` is first published): the method `extent`, `extent_score` and `extent_max_sites` are removed; the card of `site_document` gives the measured precision of `name` and says that a `document_id` is a `urn` of `tables/<source>/documents` in the source dataset. Verify: a site that only lies in a report's extent has no row; a name inside the extent still links with `name_in_extent_score`; a pair found by tenement and extent has `method` = `tenement`; `extent` is not among the values of `method` in `facets.yaml`.
  Proven by `tests/minetl/rebuild/test_resolve.py::test_a_site_that_only_lies_in_the_stated_extent_has_no_row`,
  `::test_a_pair_found_by_tenement_and_extent_is_a_tenement_link`, `::test_a_shared_name_is_settled_by_the_stated_extent` and
  `::test_run_publishes_both_facets_calls_nothing_again_and_a_new_site_reruns_only_the_join`.
- [ ] A.5 Summaries for both facets; `README.md`. Verify: cards render; `openspec validate --all --strict`; the fast tier once, with the result in the pull request.

## B. Mentions read from text (after the cutover)

- [ ] B.1 `coordinates_from_text`: write `coordinates.tsv` with at least twenty real formats from stored reports, then the producer and its entry. Verify: every line passes; the text at `evidence.span` equals `as_written`; a value outside the source's bbox is rejected.
- [ ] B.2 `mapsheets_from_text`, with the 1:100k and 1:250k index as a source in the catalogue. Verify: fixture expectations; the index is fetched by `run` like any source.
- [ ] B.3 `places_from_text`, with an OpenStreetMap extract as a source (filtered while reading, through `osm_pbf`; never the public API in bulk). Verify: "Mt Morgan" and "Mount Morgan" give one place; `place`, `mention_place` and `document_place` files carry `ODbL-1.0` and no other facet file does; the share of hand-listed place names OSM lacks is in `MEASUREMENTS.md`, grouped by kind.
- [ ] B.4 `resolve_mentions` adds its methods to `site_document` and writes `document_place`, scores from the catalogue; required relations are checked at compaction. Verify: changing `near_m` changes the result with no code change; the new-site test; the version-bump test; a link to a site id that is gone is left out and counted.
- [ ] B.5 Summaries for the five facets; `EXAMPLE.md` if a name changed. Verify: cards render; `openspec validate --all --strict`; the fast tier once, with the result in the pull request.
