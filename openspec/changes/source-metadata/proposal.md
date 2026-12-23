# Proposal

## Why

A source that could not work was only visible in the `status` command or in a list kept by hand, and nothing published
said what each kind of connector is. The owner asked on 2026-12-24 that a source that cannot work stay in the catalogue
and say so.

**Milestone M6**, with `named-values` ([OPERATING.md](../../../docs/minetl/rebuild/OPERATING.md)): sources and
connectors describe themselves. Written on 2026-12-24, after the work: the tasks stood in `s1-first-table` and the
requirements in `s2-first-publish`. No time target was set. **Implementer:** Sonnet. **Reviewer:** Opus, who merged it; the architect's drift check (Fable) is still to do.

## What Changes

- `catalog_source` has a row for every catalogue entry, with its state and the reason, from the code `status` uses.
- `catalog_source` carries six measured health columns from the run history.
- `catalog_connector` has a row for each registered connector kind, with the JSON Schema of its options.
- **BREAKING:** an option that several kinds have has one name. `ckan` `rows` and `fq` are `page_size` and `where`;
  `arcgis_image` `item_where` is `where`. No alias is kept (D174).

**Out of scope:** source parameters worked out by SQL and a storage mode for each resource (both held for the owner);
the `wfs` names `sort_by`, `output_format` and `cql_filter`, held for the cutover because the live edition reads them;
the rest of the `cards` capability, which stays in `s2-first-publish` and is not approved.

**Left before the milestone passes:** the architect's drift check. All four tasks are ticked.

**Success criteria** (iMac):

| Command | Expected | Limit |
|---|---|---|
| `uv run pytest -q tests/minetl/rebuild/test_source_state.py tests/minetl/rebuild/test_option_names.py` | all pass, no request to a publisher | 60 s |

## Capabilities

### New Capabilities

- `cards`: what the published tables say of a source's state and health and of a connector kind, and the names of
  shared options. The capability is introduced by `s2-first-publish`; no main spec exists yet.

### Modified Capabilities

None. Two sentences of requirements that stay in `s2-first-publish` ("Fetch history on a source card", "The
documentation is one generated file") were changed there with this work (#316).

## Impact

- **Files touched:** `src/minetl/runner/{add,catalog_tables,cycle,discover,docs_json,facet_card,publish_facets,report_files,status}.py`,
  `src/minetl/connectors/{arcgis,arcgis_image,ckan,cog_grid,file,ogc_api,ports,registry,wfs}.py`,
  `src/minetl/contracts/schemas/docs.json`, `src/minetl/jobs/capture.py`, `src/minetl/sources/ingest.py`,
  `catalog/sources/**`, `tests/minetl/rebuild/**`, `tests/minetl/test_minetl_{documents,streams}.py`,
  `docs/minetl/rebuild/OPERATING.md`. Pull requests #315 and #316.
- **Owner decisions touched, none contradicted:** no aliases (D174); reads never materialise; PLAN.md section 17,
  "Source, facet and property cards from one definition; catalogue tables published".
