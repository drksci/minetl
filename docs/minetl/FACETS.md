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
4. **Outputs.** `table`, `key`, `columns` (types `string int float bool list_string`), or `columns_from: <name>` to take a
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
