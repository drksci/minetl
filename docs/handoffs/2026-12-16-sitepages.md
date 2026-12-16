# Handoff: site pages, workings, Source cells and the live map band (2026-12-16)

Branch `sitepages-render`, from `main`. Worker: sitepages. Companion PR: branch `sitepages-model` (party names and source ids in
the views; needs a rebuild on the runner before its effect shows here).

## Done

- Workings table (`sitepages.py`): "Positioned" counted only openings linked by the source's own reference and ignored the
  nearest-site links that gold already makes (within `FEATURE_LINK_M`, 250 m), so Victorian and WA pages said "Positioned 0"
  beside "Recorded workings: Shaft 22". Both kinds now count, and a note says how many came from the nearest-site rule.
  Where no opening is positioned, the column is dropped and a note says the workings are known from the records only. Where
  no working carries its own depth, a note points to the site's recorded depth in Facts instead of an empty Depth column.
- `sitepayload.py`: a column that is empty in every row is dropped from detail tables.
- Source cells: documents, parties and workings rows cite their product when the view row names one (`source_id`,
  `record_id`, `source_ids`). The views gain those columns in the companion PR; until they are rebuilt the cells stay empty.
- Live map band: `.livemap-canvas { position: absolute }` lost to `mapbox-gl.css` (`.mapboxgl-map { position: relative }`,
  loaded later), so the canvas container had no height and the band showed blank. The rule is now `.livemap > .livemap-canvas`.
  The band's start is wrapped in try/catch so a failing map leaves the band hidden and the inline locator in place.
- Fixtures regenerated (`sitepayload.write_fixtures`), Absolon's Shaft added (AMA-FTJOFWZTZC), snapshots updated,
  `data/pages/manifest.json` regenerated (it was already stale on `main`).

## Checked locally (wrangler dev over the regenerated shards)

22 pages (2 per state, the 3 deepest QLD sites, a thin Victorian site, Absolon, Albion, Mount Morgan, Lazarus): bare id 301 to
the canonical slug, canonical 200, `noindex` only on thin pages and off drksci.com, JSON-LD parses (BreadcrumbList, Place),
229 internal links all 200. Unknown id 404 `no-store`; wrong description or upper-case id 301 with the query kept; the
sitemap index and its 10 files 200.

## Open

- Real Mapbox imagery has not been seen: Mapbox is blocked here, so the band was tested with mapbox-gl 3.36.0 and a stub
  style and token. A refused token (401) keeps the band hidden. The owner should look at one page on drksci.com after deploy.
- Map loads: unchanged in count (the map was initialised before, into a zero-height box); now they show something.
- The depth cells read "depth 12 to 3,353 m" (the word repeats the column heading); left as `_range` writes it.
- Layer 62 outlines are still not in gold, so sites have no mapped outline yet.
- `docs/SOURCE-COMPLETENESS.md` is stale on `main` (`tests/test_completeness.py` fails there too); not touched here.
