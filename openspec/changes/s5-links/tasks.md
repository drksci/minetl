# Tasks

## 1. Reference inputs

- [ ] 1.1 Add the map-sheet index and an OSM place extract (filtered while reading, through `osm_pbf`; never the public API in bulk) to the pin. Verify: under 2 MB; counts only printed; the extract is read as a stream within the scratch cap.
- [ ] 1.2 Measure the OSM miss rate. Verify: share of hand-listed place names in the pinned reports that OSM lacks, in `MEASUREMENTS.md`, with the names grouped by kind (locality, goldfield, historic).

## 2. Mentions

- [ ] 2.1 Write `coordinates.tsv` with at least twenty real formats from the pinned reports and implement `coordinates_from_text`. Verify: every line passes; pinned expectations match.
- [ ] 2.2 Implement `mapsheets_from_text`. Verify: pinned expectations.
- [ ] 2.3 Implement `places_from_text`. Verify: pinned expectations; "Mt Morgan" and "Mount Morgan" resolve to one place.
- [ ] 2.4 Evidence check. Verify: for every mention the text at `evidence.span` equals `as_written`; no mention has a page its chunk lacks.
- [ ] 2.5 Licence stamping. Verify: `place`, `mention_place` and `document_place` files carry `ODbL-1.0` in metadata and the edition; no other facet file does.

## 3. Links

- [x] 3.0 `site_document` from title, tenement and stated extent; tests in `tests/minetl/rebuild/test_resolve.py`. Not wired into `run` (waits for the layout change).

- [ ] 3.1 Implement `resolve_mentions` for `site_document` and `document_place` with scores from the catalogue. Verify: pinned links match; changing `near_m` changes the result with no code change.
- [ ] 3.2 New-site test. Verify: adding a site near a pinned coordinate runs only `resolve_mentions` and adds one link.
- [ ] 3.3 Version-bump test. Verify: only the bumped producer and `resolve_mentions` run; zero PDFs opened.

- [ ] 3.4 Implement `document_extent` from the CKAN records' stated geometry. Verify: pinned expectations; zero PDFs opened; CRS converted, or recorded as unnamed.
- [ ] 3.5 `site_document` with `method` = `extent`. Verify: a one-site extent links at `extent_score`; one over `extent_max_sites` gives no link.

## 4. Documentation and close

- [ ] 4.1 Write facet summaries and property summaries for the five facets; update `EXAMPLE.md` if a name changed. Verify: cards render; `openspec validate --all --strict`.
- [ ] 4.2 Run `uv run pytest -q` once and write the result in the pull request.
