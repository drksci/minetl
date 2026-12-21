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
   `rule:project`, `rule:dimensions`, `rule:fill_rates`, `rule:union`, `rule:vocabulary`, `rule:match_near`,
   `gis:areas_of`, `gis:overlaps`, `gis:near`, `infer:judge_links`.
4. **Outputs.** `table`, `key`, `columns` (types `string int float bool list_string binary`), or `columns_from: <name>` to take a
   shared shape from `catalog/minetl/facets/_schemas/<name>.yaml` (every discovery facet uses `links`). The runner adds
   `facet`, `facet_version`, `inputs_id`, `origin`, `executor`, `model`, `adapter`; an executor never writes them.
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

- **Surface.** `minetl capture-views <source>` fetches decimated elevation tiles on a fixed Web Mercator grid
  (`options.views` of an `arcgis_image` entry: Queensland's QldDem, 5 m cells, 384-pixel tiles) for every registry
  site, nearest-neighbour, so no pixel is averaged. `terrain.effective_cell_m` reports the surface's own resolution
  (QldDem is 0.5 m LiDAR at Irvinebank town and the 30 m SRTM DEM-H at Governor Norman, Great Southern and Lancelot).
- **Elements.** Every recorded opening and outline in the window (mine openings, underground workings points and
  outlines), at its position on the surface. The rules: `work_extent_depth` and `work_extent_length` (a site's recorded
  work extent goes to its nearest shaft or adit within 150 m), `into_slope` (an adit with no recorded direction is driven
  uphill), `workings_alignment` (else the site's recorded alignment of mine workings), `default_*` (short marked stubs
  where nothing is recorded), `surface` (z sampled from the surface).
- **The lode.** MINOCC's recorded orebody orientation (strike, dip, dip azimuth) as a plane through the site's
  position, its extent the site's work extent (`kind: lode`, `rule:site_point`).
- **Unplaced.** What the record names without a usable position (an opening published without one, a work extent with
  no opening near it to carry it, a kind of working listed without position or size) goes in `unplaced` with its
  reason, never on the ground. One exception, so a site with a position never shows an empty scene: when none of the
  site's workings has a position, its principal working (the deepest shaft, else the longest adit, else the open cut)
  is drawn at the site's recorded position (`rule:site_point`, `confidence` from the stated location accuracy) and its
  list entry says so (`placed: true`). Recorded positions always win.
- **Enhancements.** A selective enhancement (a digitised plan, a document reading, a model) writes
  `derived/terrain/site_scene_enhanced/site_scene_enhanced.parquet` (`site_id`, and `elements`, `unplaced`, `rules` as
  JSON in this schema, basis `model:<id>`), an optional input: its elements replace the procedural ones of the same id
  or are added. The orebody model and digitised levels arrive this way (BACKLOG SC2, SC3).
- **No model by default.** The statewide run and the edition chain use recorded values and rules only: the executor
  withholds the AI port unless the run is an on-demand request (`params.on_demand`, the deep dossier of the top list).
  Model elements reach a scene only through the enhancements table.
