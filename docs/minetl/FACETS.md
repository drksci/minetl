# Declaring a facet

A facet is the one unit of computation (D151, PLATFORM 3.4). Declare it; do not write a module unless the *method* is new.

1. **File.** `catalog/minetl/facets/<group>/<id>.yaml`, the file name equal to `id`. Model: `facets/spec.py::FacetSpec`.
2. **Inputs.** Each is one of `table: registry/sites` (a layer table), `source: <id>` (optionally `part:` for one table of
   a multi-table source), `facet: <group>/<id>` (list it in `depends_on`), or `catalogue: <glob>` (files under the
   catalogue folder, hashed). The binding named `sites` is the subject: a scoped run filters it by `site_id`. Bind the same
   table twice (`sites`, `all_sites`) when a facet must see the whole registry while it runs over a scope.
3. **Executors**, in the order `rule`, `gis`, `library`, `api`, `infer` (procedural first). Each is `{kind, name, params}`;
   the executor is a function registered with `@executor(kind, name, uses=...)` under `facets/<group>/`. An earlier
   executor's row for a key wins over a later one's. Generic executors that exist: `rule:link_by_name`, `rule:link_by_key`,
   `rule:project`, `rule:dimensions`, `rule:fill_rates`, `rule:union`, `rule:vocabulary`, `gis:gazetteer`,
   `rule:decide` (a cited rules file over per-site facts), `gis:areas_of`, `gis:overlaps`, `gis:overlay` (the polygons
   under a site as land rows), `gis:near` (`carry`, `omit`), `gis:nearest_geometry`, `gis:within_areas` (points in or near
   a named study area), `infer:judge_links`.
4. **Outputs.** `table`, `key`, `columns` (types `string int float bool list_string binary`), or `columns_from: <name>` to take a
   shared shape from `catalog/minetl/facets/_schemas/<name>.yaml` (every discovery facet uses `links`). The runner adds
   `facet`, `facet_version`, `inputs_id`, `origin`, `executor`, `model`, `adapter`; an executor never writes them.
   `accumulate: true` makes the table a cache of a pure function of its key (D79), such as OCR of a file by its
   SHA-256: one file for every scope (no `derived/scopes/...` copy); the executor gets the rows so far at this facet
   version as `ctx.prior` and returns rows only for keys not yet there; the runner keeps the old rows and puts the new
   ones after them (a new row wins for its key). Rows of an earlier version are dropped, so a change to what a row
   means is a version bump. `incremental: true` is the cache of a costly row of many inputs (D79), such as a site's
   3D scene: the executor gets the rows so far at this version for the same scope as `ctx.prior`, returns every row,
   and copies a row whose inputs are unchanged by a hash it keeps in the row (`terrain/site_scene`'s `input_hash`).
   Rows it does not return are gone, so a site removed from the registry loses its row.
5. **Validation** (load time): executors registered and in order; every binding used by an executor, every `uses` bound;
   dependencies known and acyclic; key columns declared.
6. **Running.** `minetl facets --facet geo/site_geography [--sites-file ids.txt]` or, from code,
   `facets.runner.run_facets(root=, catalog_dir=, facet_ids=, scope=Scope(frozenset(site_ids)), ai=, budget=)`: the
   entry the request core's `facet.run` handler calls. A second run with the same inputs, version and model does nothing;
   a scoped run writes beside the full output (`derived/scopes/<scope>/...`); a failure writes nothing and keeps the last
   good file; dependents of a failed facet are skipped.
7. **Models.** An `infer` executor asks `ctx.ai` (the AI port: `session` or `batch`, same contract). With no answers
   yet the facet is `pending` and `ai/requests.jsonl` lists the questions; answer into `ai/responses.jsonl` in the Message
   Batches result shape and run again.

# Procedural first, models selectively

The owner's principle (2026-12-22): "procedural versions, automated as much as possible, with selective AI/inference
enhancement later". A facet that describes a site in a rich form (a 3D scene, a reach, a plan) is built in two passes
over **one schema**:

1. **Procedural, for every site.** A `rule`/`gis`/`library` facet uses every recorded attribute and derives what can be
   computed deterministically. Each value carries a `basis`: `recorded` (the publisher's value) or `rule:<name>`, and
   the payload lists each rule it used with one sentence on what it does. It runs statewide on the shared runner and
   is part of the edition chain.
2. **Enhanced, selectively.** A digitised plan, a document reading or a model replaces or adds elements in the same
   schema with `basis: model:<id>`, a `confidence` and its `evidence`. It runs per site on demand through the request
   mechanism (`facet.run` with a scope), never as a bulk pass, and its rows win over the procedural rows for the same
   element id.

A consumer draws by basis, never by source: a recorded value plainly, a rule's value marked (dashed, with the rule's
sentence), a model's value marked with its confidence.

## The site scene (`terrain/site_scene`, schema `minetl.site_scene/1`)

The one per-site 3D payload: `catalog/minetl/schemas/site_scene.schema.json`. Output table
`derived/terrain/site_scene/site_scene.parquet`, one row a site: `scene` (the JSON), `heightmap` (a PNG: decimetres
above `terrain.min_m` in red and green, north-up), and counts.

- **Surface.** No site is drawn on a flat plate. `terrain_source` is an ordered list, finest first, and a site takes
  the first that covers `min_cover` of its window: Queensland's QldDem (`arcgis_image`, 5 m cells, 384-pixel tiles),
  else Copernicus DEM GLO-30 (`cog_grid`, 30 m cells, 128-pixel tiles, only for sites QldDem does not cover).
  `minetl capture-views <source>` fetches each entry's `options.views` tiles on a fixed Web Mercator grid,
  nearest-neighbour, so no pixel is averaged. The window is the same about 610 m whichever source it is: a 30 m
  source is interpolated linearly to the 5 m heightmap and `terrain.effective_cell_m` says 30. GLO-30 is a surface
  model (vegetation and buildings are in it). `terrain` names its source, licence and attribution per site.
  (QldDem is 0.5 m LiDAR at Irvinebank town and the 30 m SRTM DEM-H at Governor Norman, Great Southern and Lancelot.)
- **Elements.** Every recorded opening and outline in the window (mine openings, underground workings points and
  outlines), at its position on the surface. The rules: `work_extent_depth` and `work_extent_length` (a site's recorded
  work extent goes to its nearest shaft or adit within 150 m), `into_slope` (an adit or decline with no recorded direction
  is driven from its recorded point toward the rising ground; `level_ground`: northwards where there is none), `workings_alignment` (else the site's recorded alignment of mine workings), `default_*` (short marked stubs
  where nothing is recorded), `surface` (z sampled from the surface).
- **The lode.** MINOCC's recorded orebody orientation (strike, dip, dip azimuth) as a plane through the site's
  position, its extent the site's work extent (`kind: lode`, `rule:site_point`).
- **Estimated positions.** A working the record names without a position (an opening published without one, a work
  extent with no opening near it to carry it, a kind of working listed without position or size, a dossier's unplaced
  item) is drawn with its recorded depth or length at an estimate: `position_basis: estimated`, `position_radius_m`
  (the site's coordinate accuracy, never under `estimate_floor_m`; twice that at the site point) and
  `basis.position: rule:<name>`. In order: the plan tie the enhanced row gives; the lode (`estimated_on_lode`; an adit's
  portal downslope of the site point along the strike, driven back toward it, `estimated_portal_downslope`); the site
  point (`estimated_site_point`, several spread on a ring). A bare statement that a kind exists is met by any element of
  that kind. `unplaced` keeps only what cannot be drawn (no kind named; drives, levels, crosscuts, stopes, orebodies).
- **Portals.** Where the scene has a surface, every adit and decline carries `portal` (`x`, `y`, `z` on the ground,
  `status` recorded, inferred or caved, `basis`). An outer end further than `surface_tolerance_m` (30 m surfaces:
  `coarse_surface_tolerance_m`) from the ground is carried outward along its line, at its recorded grade or level, up to
  `projection_max_m` and no further than the window: that tail is a separate element, `<id>/projected`, with
  `basis.path` and `basis.position` `projected`. What never meets the ground, and a shaft whose top is off it, carries
  `surface_gap_m`; the scene check (`checks/scene.py`) counts them in the run's notes and holds nothing. A status says
  how the portal is known, never that a working can be entered.
- **Enhancements.** A selective enhancement (a digitised plan, a document reading, a model) writes
  `derived/terrain/site_scene_enhanced/site_scene_enhanced.parquet` (`site_id`, and `elements`, `unplaced`, `rules` as
  JSON, basis `model:<id>`), an optional input. Its placed elements are in the site dossier's frame (x metres east and y
  metres north of the site's recorded position, z metres relative to the collar, negative down); the facet moves them
  into the scene's frame: the collar's datum is the surface at the dossier's main shaft (its first shaft at z 0), an
  on-ground kind takes the surface where it lies, and an adit or decline at z 0 its own portal. Each replaces the
  scene's element of its id and any element of its kind within 30 m that is the site's own or no site's (its stand-in), or is added; a modelled orebody (stope, lode) also replaces the site's lode sized by rule. Every z of a scene, of an element or in its path, is an absolute height above the surface datum, and only site_scene is drawn in 3D: a dossier's own workings sections are evidence and text, never geometry for a view. The orebody model and digitised levels arrive this way (BACKLOG SC2, SC3). Request outputs are pushed to the
  blob store and merged into this file, newest row a site, by the Job before its facets (DELIVERY.md "Request outputs → next edition"); the
  scene is planned in the Job once `minetl capture-views` has left `imagery/elevation_tiles` in its home.
- **No model by default.** The statewide run and the edition chain use recorded values and rules only: the executor
  withholds the AI port unless the run is an on-demand request (`params.on_demand`, the deep dossier of the top list).
  Model elements reach a scene only through the enhancements table.

## The on-demand site dossier

One template for every site (`catalog/minetl/dossier.yaml`), run by the request `dossier.build` over the facets of
group `dossier`. Procedural sections run for any site at no cost; model-read sections run only on request, through
the AI port, as **work items**: the generic executor `infer:work_item` (`facets/dossier/work_item.py`) prepares one
question per site or per row (the versioned prompt file under `catalog/minetl/prompts/`, bound as a `catalogue:`
input; the context rows matched to the item; pictures: pages of fetched originals, chips of captured rasters), the
adapter answers (`session`: a Claude Code session reads `ai/requests.jsonl` and the pictures under
`ai/attachments/`, and writes `ai/responses.jsonl`; `batch`: the same items through the API), and the runner stores
the validated answer with `basis: model:<id>`, the prompt version and `review_state: proposed`.

| Section | Facet | Kind | Runs |
|---|---|---|---|
| A reviewer's overrides (documents to include or exclude, plans to hold, tie hints, ground marks, aliases, notes, QA thresholds) from `catalog/dossier/sites/<site id>.yaml`, validated against `site_overrides.schema.json`; one row an entry (`kind`, `ref`, `value`, `reason`); no file, no rows | `dossier/site_overrides` | rule | any site, procedural |
| Document candidates (every linked document with its catalogue metadata and files; a reviewer's include and exclude marked in `override`, `override_reason`) | `dossier/document_candidates` | rule | any site, procedural |
| Plan files (files of a site's open documents whose published names show a plan or section of the workings; no fetch) | `dossier/plan_files` | rule | any site, procedural |
| Triage (score, keep or skip, reason, files to fetch, for every candidate; a document a reviewer decided is decided by `rule:triage_overrides`, never asked) | `dossier/document_triage` | rule, infer | on request |
| Fetch of kept files, the fetch index | stage `fetch` of `dossier.build` (`document.fetch` sub-requests) | request | on request |
| Page text (every page of every fetched file rendered once and read by OCR: text lines with boxes, image measures; keyed by the file's SHA-256 and accumulated, so a file is read once whatever request names it) | `dossier/page_text` | rule, OCR | on request, procedural (no model) |
| Figures in the fetched documents (figure kind, scale, grid, north point, OCR text per page), by rule over the page text | `dossier/document_figures` | rule | on request, procedural (no model) |
| Survey (first pages and contents: which pages to read, which are plans) | `dossier/document_survey` | infer | on request |
| Digest (summary, key facts with page and quotation, plans listed) | `dossier/document_digest` | infer | on request |
| Plans and sections digitised into workings geometry | `dossier/plan_digitise` | infer, pictures | on request |
| Ground features from open imagery and LiDAR (MK6-shaped marks) | `dossier/surface_reading` | infer, chips | on request |
| Plans placed on the ground (least-squares fit of each plan's ties: residuals, RMS, scale check; plans chain through placed elements; a reviewer's held plans left unplaced (`method: held`), tie hints added, ground marks usable as ties) | `dossier/plan_placement` | rule | with the plans |
| Recorded openings (published: each adit, decline, incline, shaft and winze with length, level and last recorded state; recorded overprint, rehabilitation, flooding, tenure and hazards; all cited; no judgement of access) | `dossier/recorded_openings` | infer | on request |
| Access assessment (PRIVATE, the owner's selection: verdict walk_in, shaft_only, not_accessible or uncertain; levels on foot; rationale). Its table stays in the request's home and stage `private` copies it to the ops bucket; the dossier never reads it, so it never reaches an edition, the blob store or a page | `dossier/access_assessment` | infer | on request |
| Workings in 3D (site-scene elements, conflicts reconciled, estimates with their working) | `dossier/workings_synthesis` | infer | on request |
| History with sentence-level citations | `dossier/history` | infer | on request |
| Tenure and access (record status, accuracy, tenure rows) | `dossier/site_dossier` | rule | any site, procedural |
| Hazards and condition (cited facts from the digests, fixed notice) | `dossier/site_dossier` | rule over infer | with the digests |
| Plan sheets: one unstyled semantic SVG (plan, each level, long and cross section, A1) | stage `figures` (`requests/converters/plan_sheet.py`) | rule | with the workings |
| Scene enhancements (the workings as `derived/terrain/site_scene_enhanced` rows for the next edition's `terrain/site_scene`) | stage `scene` of `dossier.build` | rule | with the workings |
| The dossier document (`minetl.site_dossier/1`) | `dossier/site_dossier` | rule | any site that has a section |
| QA gates (placement RMS and ties per plan, unplaced share, every working drawn once, every section present and non-empty, published wording never implies entry or gives directions), each `pass`, `warn` or `hold` with what it needs; thresholds in the template's `qa:` | `dossier/qa` | rule | stage `qa`; a held site is not published |
| The dossier documents as request results (`derived/dossier/site_dossier`, pushed by `minetl results-push`, read by the next edition's Job through `publish.yaml` `results`, and published as the edition table `derived/dossier/site-dossier` through `results.publish`) | stage `publish` of `dossier.build` | rule | with the dossier |

Each stage of `dossier.build` runs only its own facets (`run_facets(upstream=False)`): the stages before it ran
theirs, in order, and their tables are read as written.

**Who may run it.** Facets of group `dossier` are request-only (`facets/spec.py` `REQUEST_GROUPS`): a run of all
facets, as the scheduled edition chain makes, leaves them out, so nothing scheduled calls the model. `dossier.build`
validates its targets against the template's `sites` list (owner, 2026-12-22: "no inference for 3D sites by default,
only our top list for now"); a site outside it is refused.

**Selecting dossier sites.** The owner's selection ranks candidate sites by a base score (walk-in access, recorded
depth and extent, size, documentation), then multiplies it by the site's plans (owner, 2026-12-22: "the more the
better, a 2x score multiplier"): `score = s × (1 + min(n_plan_files, 5) / 5)`, `n_plan_files` from `dossier/plan_files`,
so five or more plan files double a site's score. A plan file is a file of an open catalogue document linked to the
site whose published name is a plan or section (`include`) of the workings (`subject`: levels, stopes, adits,
shafts, drives, lodes) and not of exploration data (`exclude`: drilling, geochemistry, geophysics, grids, tenure).
The rule reads names only, so it runs for any site before anything is fetched; the rule scan of fetched pages
(`dossier/document_figures`) is the finer count once a site is fetched.

**Document figures** (`facets/documents_figures.py`). Every page of every fetched file is rendered and tagged, in this
order: rules on the publisher's file name, rules on the page's OCR text (RapidOCR over ONNX Runtime when installed;
`engine: none` otherwise), then image measures (ink and mid-tone shares, colourfulness). Terms come from
`catalog/ontology/figure_kind.yaml`, and `plan_feature.yaml` gives the furniture that lets a plan be scaled and
placed. Each row keeps the deciding rule (`kind_basis`), a confidence from that rule's standing, the content box, and
`needs_model` when no rule was sure. The model reads only those rows, on request.

**Plan sheets.** The converter `workings-sheet+json → image/svg+xml` draws the placed workings as one root `<svg
class="mp-sheets">` of A1 sheets in millimetres. These are a plan of all workings, one plan per level, a long section
along the lode strike and a cross section, each with an MGA grid, scale bar, north arrow, legend, notes and a title
block. Elements carry classes and data attributes (`mp-el kind-<k> basis-<b> [est] [level-band-N]`, `data-id`,
`data-depth-m`, `data-confidence`), and estimates are dashed. No colour is baked in: `plan_sheet.css` sets only the
`--mp-*` custom properties, with black fallbacks, and a consumer themes the sheet by setting them. The sheet is a
public figure (CC BY 4.0, drawn from the cited reports) in the dossier's `sheets` section.

A stage whose work items are not answered holds the request (`awaiting_model`); `minetl request release <urn>` runs it
on after the answers are in, and every finished step is a cache hit. Proposed next sections, not built: geology and
host unit (GD3), water and rainfall (GD8), reported finds (GD9), historic photographs (GD16), then-and-now scene pairs
(MK5), the nearest towns and roads (geo facets).

**Site overrides.** What a reviewer knows about one site is a file, `catalog/dossier/sites/<site id>.yaml`, never
code: `documents: {include, exclude}` (document URNs, each excluded one with its reason), `plans: {hold}` (a plan id,
item id or document URN, with a reason), `ties` (`{plan, point, to, note}`, `to` one of `site_point`, `opening:<id>`,
`mark:<id>`, `element:<plan>/<element>`), `ground_marks` (`{id, class, x_m, y_m, note}`), `aliases`, `notes`, and `qa`
(a gate's keys over the template's). The facets that apply them bind `dossier/site_overrides`; the work items of
`surface_reading`, `plan_digitise` and `workings_synthesis` carry the site's tie hints and ground marks as the context
`reviewer`, which is left out when a site has none (`omit_empty`), so adding overrides asks again only the sites they
change.

**Running a batch** with `minetl dossier run` (docs/minetl/DOSSIER-RUNBOOK.md). Learnt on Vulcan Tin, the first site:
1. Capture the imagery windows for the study area, once (`minetl capture --study-area dossier-deep-20 --window-m 500`,
   about 15 minutes a site).
2. `minetl dossier run` for every site in one request. Each stage holds until its work items are answered.
3. Answer each held stage across all sites at once (`minetl dossier items`, then `minetl dossier answer`): triage,
   then survey, then digest, then plans. Sonnet reads the bulk (survey, digests, history); plans, ground and the
   synthesis need the stronger reader.
4. `answer` resumes the run; repeat for ground and the synthesis.
5. On success `dossier run` pushes the results and the public figures and sheets (content-addressed, so a rerun
   uploads only what is new) and checks they resolve; then pin the dossiers in the consumer.

Answering by stage across sites, not site by site, keeps one prompt in the reader's head and lets the cache of
pictures work. `minetl dossier answer` validates every answer against the full schema (`services/claude.py::conform`,
the function the AI port itself applies), trimming strings over their `maxLength`, which the API schema drops.

## Facets that decide from cited rules (no model)

`access/site_land` (what covers a site: reserves, tenements, fossicking areas, linked heritage places),
`access/site_access` (who must agree, from `rules/au_qld_fossicking.yaml`), `ground/site_ground` (ground type, methods,
advice, from `rules/ground_advice.yaml`), `places/site_public_places` (five nearest OpenStreetMap towns and localities)
and `places/area_waypoints` (named places in and within 25 km of a study area); the two `places` tables are published
under ODbL; so is `geo/nearest_cities` (each site's nearest OpenStreetMap `place=city`, at any distance, straight
line). A rules file is a catalogue input: every rule has an id and the section it cites, and a section that could
not be verified is written without a number and a TODO.
