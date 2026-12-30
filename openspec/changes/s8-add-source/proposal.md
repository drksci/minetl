# Proposal

**On hold.** This change belongs to a layer that is not approved ([OPERATING.md](../../../docs/minetl/rebuild/OPERATING.md),
"Scope, and the circuit breaker"). No task of it is to be started, built on or archived until the architect approves the
layer and writes the approval and its date here.

## Why

Adding a source should need a URL and a licence. Everything else that can be found by asking the
publisher is found and written down, so a person reviews meaning and nothing else.
Design: `docs/minetl/rebuild/PLAN.md` section 1a.

**Step S8, `add` for an unseen source. Sprints 1 to 3** (`docs/minetl/rebuild/SPRINTS.md`): `discover` (#262) is
task 1.4; group A, the command, is task 2.3; group B, storage and extent, is task 3.5.
**Demonstrates:** `add <url> --licence <id>` on a source the catalogue lacks drafts an entry that loads and passes
`check`; once the entry is merged, `run` fetches and publishes the source and `status` shows it live.
**Time target:** agent time about 2 hours a group. Gating machine time: minutes.
**Implementer:** Sonnet. **Reviewer:** Opus, for what is inferred against what is asked. Architect: Fable.

Revised on 2026-12-23 after S7: `probe` and `check` are commands of the runner, `discover` walks a server and drafts
entries, and `status` names the kind of every source with no reader. `add` composes them; it does not probe again.

**Ruled 2026-12-30** (`unify-layer/plan.md`, section 7): the draft of a mapping from names and types is no longer this
change's. A new source's table and columns are gaps that the Unify layer fills by itself (`unify-layer` task 2.3), and
names alone were measured at a precision of 0.58. The entry, its storage and extent stay here.

## What Changes

- `python -m minetl.runner add <url> --licence <id>`: recognise the kind (a kind that has a connector: ArcGIS, WFS,
  OGC API, CKAN, an OGR-readable file); for a server, list its layers through `discover` and stop, unless
  `--layer` names one; find the key, the watermark and the page size the server allows; draft the entry with every inferred
  value written out; draft a mapping with column-to-property suggestions from names and types against the ontology;
  run `check` on the draft; print the next step.
- The drafts are written under the work folder (`out/work/add/<source>/`), never into `catalog/`. A person reviews
  the mapping and moves both files in; that pull request is the review.
- No pin is recorded: `check` on the draft is the proof, and tests replay recorded responses as the adapter suite
  does. The demonstration of PLAN.md section 1a ("a pin that replays") is replaced by "`check` passes and `run`
  publishes it".
- A kind with no connector is reported as that, with the kind named, and nothing is drafted.
- Group B: proposes a storage mode and a completion, records a stated extent, and names a text file that sits beside
  a document (an OCR extract beside a PDF).
- Nothing is guessed silently: a value that could not be determined is left out and named in the output.

**May touch:** `src/minetl/runner/add.py`, `src/minetl/runner/discover.py`, one command in
`src/minetl/runner/__main__.py`, `tests/minetl/rebuild/test_add.py`, `docs/minetl/rebuild/**`, this change; in group B
also `src/minetl/sources/catalogue.py` (the entry's `storage` and `completion` keys) and `src/minetl/landing/`
(honouring them).

**Success criteria** (fast tier, recorded responses, no network):

| Command | Expected | Limit |
|---|---|---|
| `pytest tests/minetl/rebuild/test_add.py` | for an ArcGIS layer, a WFS and a CKAN record: the draft loads, `check` passes on it, every inferred value is in the file, and every value not found is named in the output | 10 s |
| the same, a URL of a kind with no connector | exit 1, the kind named, no file written | |
| the same, a refused request | the rung of D83 that answered is printed; a block is reported, not worked round | |

Once, on the iMac, on a source the catalogue lacks, taken from `status`'s `no reader` lines: the draft is reviewed and
merged, `run <source>` publishes it and `status <source>` says `live`.

## Capabilities

### New Capabilities

None in this outline.

### Modified Capabilities

None in this outline.

## Impact

- A refused request goes through the D83 ladder, and a block stands unless the owner decides otherwise (D175); `add` reports which rung answered.

## Added by the owner, 2026-12-23 (PLAN.md section 1b)

- `storage` is a mode per resource (`keep`, `reference`, `never`), proposed by `add` from what it measures
  and written into the YAML with its reason. `completion` (`all`, `metadata`, `sample`) says how much a backfill fetches. Whether the item builds the corpus is the first question.
- `add` picks the unit split and its size from what `check` measures, and writes the choice into the YAML.
- No region order: a source goes in when its adapter works and it passes the checks. Mapping, vocabularies, languages,
  units, coordinate systems and ids are region-neutral. Adapter work is ordered by the table in PLAN.md section 1b.
- New formats and protocols use mature libraries (GDAL/OGR through `pyogrio`, OWSLib, `rasterio`, `pystac-client`,
  DuckDB spatial); no hand-written parser.

## Extents and candidate sources (2026-12-23)

- `add` records an extent per resource where the publisher or file states one: WMS and WFS capabilities (layer
  bounding boxes), ArcGIS layer `extent`, raster and vector file headers, CKAN `spatial` fields. It is used to
  choose sources only, never as a record's position (a record's stated extent is S5's `document_extent`).
- Candidates, **unchecked**: GSQ portal package types not in the catalogue, by the portal's counts on
  2026-12-23: borehole 63,656; geochemistry 7,275; seismic 1,404; magnetic 1,058; radiometric 792;
  electromagnetic 182; gravity 139; dataset 127; gravity-gradiometry 35; spectral 28; magnetotelluric 28;
  electrical 9. Their fields, licences and location data have not been read.
- Also unchecked: what the `json` file on most GSQ report records holds (24,788 of the 27,300 above have one),
  and whether data.qld.gov.au records carry spatial fields.
