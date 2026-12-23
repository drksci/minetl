# minetl

minetl collects open government data about mine sites, keeps it exactly as each publisher served it, and
expresses it through one ontology, so that a site recorded by several agencies can be read as one record with the
source of every value. The results are public datasets on Hugging Face.

Old mine workings are dangerous and recorded positions can be wrong. This data is not for navigation or safety
decisions, and a record says nothing about whether a site may be entered.

## What is published

| Dataset | Holds | Made by |
|---|---|---|
| [`drksci/minetl-source`](https://huggingface.co/datasets/drksci/minetl-source) | each source as served, with its tables decoded in the publisher's own columns; 52 sources on 2026-12-23, 49 of them Australian and three Czech | rebuild |
| [`drksci/minetl`](https://huggingface.co/datasets/drksci/minetl) | the registry: one record a site, its other names, and where sources disagree | current pipeline |
| [`drksci/minetl-sources`](https://huggingface.co/datasets/drksci/minetl-sources) | the current pipeline's copy of the sources, and the same values in minetl's schema | current pipeline |
| [`drksci/minetl-derived`](https://huggingface.co/datasets/drksci/minetl-derived) | tables worked out from the sources and the registry, one folder a facet | current pipeline |
| [`drksci/minetl-osm`](https://huggingface.co/datasets/drksci/minetl-osm) | places from OpenStreetMap and what rests on them, under the ODbL | current pipeline |

Any of them can be read without an account, for example in DuckDB:

```sql
SELECT * FROM 'hf://datasets/drksci/minetl-source/tables/au_act_minocc/data/v1/part-*.parquet' LIMIT 10;
```

[drksci.com/dossier/minetl](https://drksci.com/dossier/minetl) shows the sources, the ontology and the state of
the current edition. Applications built on the data live in their own repositories: `drksci/prospect` is the atlas.

## Two pipelines

The repository holds two pipelines while the second replaces the first.

| | Current pipeline | Rebuild |
|---|---|---|
| State | live and **frozen**: fixes for live breakage or security only (D172) | where all new data-layer work goes (D173) |
| Feeds | the registry and derived datasets, and through them the live site and atlas | `drksci/minetl-source`; `drksci/minetl-facets` is planned and does not exist yet |
| Command | `minetl` | `python -m minetl.runner` |
| Runs | on the owner's iMac, started by launchd when there is work | by hand; nothing is scheduled |
| Packages in `src/minetl/` | `jobs`, `requests`, `facets`, `checks`, `policy`, `publish`, `cards`, `usage` | `contracts`, `store`, `landing`, `producers`, `engine`, `runner`, `harness` |
| Start reading at | [ARCHITECTURE.md](docs/minetl/ARCHITECTURE.md) | [rebuild/README.md](docs/minetl/rebuild/README.md) |

Both use `core`, `services`, `connectors`, `sources` and `registry`, and the same catalogue. The current pipeline is
deleted once the atlas reads the rebuild's tables ([CUTOVER.md](docs/minetl/rebuild/CUTOVER.md)).

## Quick start

Needs Python 3.12 or later and [uv](https://docs.astral.sh/uv/). The commands below fetch one small source, the
mineral occurrences of the Australian Capital Territory, into `out/`. They need no credentials and publish nothing.

```sh
uv sync
uv run python -m minetl.runner check au_act_minocc              # does the source still answer?
uv run python -m minetl.runner fill au_act_minocc               # fetch it and decode its tables
uv run python -m minetl.runner run au_act_minocc                # express it as statements and sites
uv run python -m minetl.runner status au_act_minocc             # what is held, and since when
uv run python -m minetl.runner publish au_act_minocc --dry-run  # what a publish would send
```

`fill` with no source named fetches every source that is due. Sources published as Access databases also need
`mdbtools`.

## Layout

```
src/minetl/    the package, both pipelines (table above)
catalog/       the data that drives it: sources, ontology, mappings, crosswalks, settings
apps/minetl/   the Cloudflare Worker: the minetl page and the data service
schemas/       JSON Schemas of what an edition of the current pipeline delivers
tests/         the tests and their fixtures
docs/          design, decisions, costs and studies
openspec/      the rebuild's steps, as OpenSpec changes
scripts/       shell entry points of the current pipeline, the browser fetch step, the pre-merge check
ops/           the launchd job of the current pipeline
```

## Documentation

[docs/README.md](docs/README.md) lists every document and what it is for. [CONTRIBUTING.md](CONTRIBUTING.md) covers
setting up, the test tiers and the checks a pull request needs.

## Licences

Code is MIT ([LICENSE](LICENSE)). The schemas, mappings, identifiers and documentation are CC BY 4.0
([LICENSE-DATA](LICENSE-DATA)). Upstream data stays under its publisher's licence, recorded with its evidence for
each source in `catalog/sources/*.yaml`; where the two differ, the stricter terms govern. See [NOTICE](NOTICE) for
attribution and [CITATION.cff](CITATION.cff) to cite the data.
