# Proposal: source-upkeep

## Why

The rebuild is about to run every day with nobody watching. Two things that PLAN.md promises for that are not there
(`docs/minetl/rebuild/OPERATING.md`, the differences table):

- **A publisher changes its terms.** Today the new data is fetched and published under the old licence, and nobody is told.
- **A publisher objects.** Policy is to take the source down (D177). Today that is work by hand on two datasets that name
  each other's files.

**Milestone 1**, "runs unattended and explains itself". **Demonstrates:** a source whose own licence text changes is held
with both texts in `status`, and one command removes a source from both datasets, which no later run brings back.
**Time target:** agent time about 3 hours; no machine time beyond tests. **Implementer:** Opus. **Reviewer:** Opus.

## What Changes

1. **Licence hold.** What a publisher's answers say of the licence is kept beside the change marker in the run history. A
   text that says something new holds the source as a far smaller fetch does: the last good data stays public, `status`
   quotes the old and the new words, and `run <source> --accept <source>` releases it. The first sight of a text only
   records it. No request is added.
2. **`withdraw <source> --reason "…"`.** Says which files of the source are in the two datasets and, with `--confirm`, deletes them in one
   commit each. It reads the datasets, never the store, and writes no data. The reason is the commit message.
3. **A withdrawn source** is one whose entry says both `redistribute: no` and `not_filled: terms`. No run publishes
   anything of it, and the next one makes the shared tables without it. The command refuses until both are set, and `status` and `run`
   say so while the withdrawal is not finished.
4. **`--accept` releases only what `status` has shown.** This also changes the holds that exist: a missing column is no longer
   released unseen together with a drop.
5. The row on the 90-day trim of the run history in `OPERATING.md` says when it falls due. The trim is not built.

### Which connectors can say it

| Connector | Where the text is already in hand | Entries that are read |
|---|---|---|
| `arcgis` | `copyrightText` of each layer's description, asked for with the change marker | 266, less those that are staged |
| `arcgis_image` | `copyrightText` of the service, the same | 3 |
| `wfs` | `AccessConstraints` and `Fees` of the capabilities, only where the entry names no `output_format` | 13 of 44 |
| `wmts`, `wms` | the same, in the capabilities that are the source itself | 3 and 0 |
| `stac` | `license` of each document followed | 1 |
| `ckan` | the licence of each record, where the entry reads that column | up to 5 |

| Cannot | Because |
|---|---|
| `ogc_api` (4 entries) | only pages of items are asked for; the licence is on the landing or collection page |
| `wfs` with an `output_format` (31) | the capabilities are not asked for |
| staged `arcgis` layers | pinned copies are read, not the server |
| `file` (40), `cog_grid`, `kml_links`, `osm_pbf` | the answer is the data, with no licence in a known place |
| `ckan_files`, `cog_grid_files`, `arcgis_image_windows`, `kml_link_files` | their answers are files; the source that lists them is the one that can say it |

A text is there only if the publisher filled the field in, so fewer sources are watched than the first table counts.

### Different from what was assumed

- An entry with `redistribute: no` alone is **not** marked enough for a takedown: its snapshots are still published. One
  with `not_filled` alone still has what is stored published. So the command asks for both.
- The hold is seen even when the change marker says that nothing changed, because a marker does not cover the licence.
- The refusal of a whole facet set made from a source that may not be passed on stays as it is for a source with only
  `redistribute: no`. A withdrawn one is left out instead, or one takedown would stop all publishing.

## Capabilities

### New Capabilities

- `withdrawal`: taking one source out of the public datasets.

### Modified Capabilities

- `landing`: a changed licence text is held.

## Impact

`src/minetl/connectors/{kind,arcgis_layer,arcgis,arcgis_image,capabilities,wfs,stac,ckan}.py`,
`src/minetl/landing/{licence,land,connector,ports}.py`, `src/minetl/contracts/records.py` (words only),
`src/minetl/runner/{withdraw,catalogue,cycle,fill,guide,holds,publish,publish_facets,run,__main__}.py`, tests,
`docs/guide/`, `docs/minetl/rebuild/{README,OPERATING}.md`. The `Publisher` port is not changed. The frozen pipeline calls
none of the new connector member and asks for what it asked for before.

**Owner decisions touched, none contradicted:** nothing twice (D79); no migrations (D174: a run history without licence
texts is read as it is, and the next fetch records them); source data unaltered (D176); open by default and take down on
objection (D177). PLAN.md section 17: no row.

**Needs the owner, each time:** running `withdraw --confirm` on a real dataset, and removing the history of a dataset on
Hugging Face, which this change does not do.

## Success criteria

- `pytest tests/minetl/rebuild/test_licence.py tests/minetl/rebuild/test_withdraw.py` passes
- the connector contract suite passes unchanged
- `openspec validate --all --strict`, `ruff check` and `pyright` have nothing to say

## Approval

Approved by the architect, 2026-12-29, after two independent reviews. The first showed that a takedown which rebuilt and
republished the shared tables could put old rows over new ones, so `withdraw` was made again: it works from the published
datasets alone and only deletes. The second found three faults, corrected in `c1136b08`. A `withdraw --confirm` on a
published source, and the removal of its history on the Hub, each need the owner's yes at the time.
