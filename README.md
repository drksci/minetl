# minetl

minetl collects open government data about mine sites, keeps it exactly as each publisher served it, and
expresses it through one ontology, so that a site recorded by several agencies can be read as one record with the
source of every value. The results are public datasets on Hugging Face.

Old mine workings are dangerous and recorded positions can be wrong. This data is not for navigation or safety
decisions, and a record says nothing about whether a site may be entered.

```mermaid
flowchart LR
    subgraph publishers ["Publishers"]
        direction TB
        gov["Geological surveys,<br/>mining agencies"]
        cat["Data portals"]
        open["Open datasets"]
    end
    subgraph mac ["minetl, on one Mac"]
        direction TB
        source["<b>Source layer</b><br/>fetch, keep as served, decode"]
        shared["<b>Intermediate layer</b><br/>one ontology, one record a site<br/><i>being redesigned</i>"]
        source --> shared
    end
    subgraph hub ["Hugging Face"]
        direction TB
        ds[("minetl-source<br/>as published")]
        df[("minetl-facets<br/>made by minetl")]
    end
    gov --> source
    cat --> source
    open --> source
    source --> ds
    shared --> df
    ds --> apps["Apps, SQL, notebooks"]
    df --> apps
```

**[Read the guide](docs/guide/README.md)**: [how a source travels](docs/guide/source-layer.md), [the
connectors](docs/guide/connectors.md), [every source by country](docs/guide/sources.md), [what a run
does](docs/guide/running.md), [what is in the datasets](docs/guide/data-model.md).

## Where it stands

| Part | State |
|---|---|
| Source layer: connectors, storage, decoding, publishing | built |
| Intermediate layer: shared tables made from the sources | a first version is published; being redesigned |
| Scheduled runs | none: a run is started by hand, so the datasets are as fresh as the last run |
| The live site and atlas | still read the current pipeline, below |

## What is published

| Dataset | Holds | Made by |
|---|---|---|
| [`drksci/minetl-source`](https://huggingface.co/datasets/drksci/minetl-source) | each source as served, and its tables in the publisher's own columns | rebuild |
| [`drksci/minetl-facets`](https://huggingface.co/datasets/drksci/minetl-facets) | what minetl makes from the sources: values, sites, documents and the catalogue as tables | rebuild |
| [`drksci/minetl`](https://huggingface.co/datasets/drksci/minetl) | the registry: one record a site, its other names, and where sources disagree | current pipeline |
| [`drksci/minetl-sources`](https://huggingface.co/datasets/drksci/minetl-sources) | the current pipeline's copy of the sources, and the same values in minetl's schema | current pipeline |
| [`drksci/minetl-derived`](https://huggingface.co/datasets/drksci/minetl-derived) | tables worked out from the sources and the registry, one folder a facet | current pipeline |
| [`drksci/minetl-osm`](https://huggingface.co/datasets/drksci/minetl-osm) | places from OpenStreetMap and what rests on them, under the ODbL | current pipeline |

Any of them can be read without an account, for example in DuckDB:

```sql
SELECT * FROM 'hf://datasets/drksci/minetl-source/tables/au_act_minocc/data/part-*.parquet' LIMIT 10;
```

## Two pipelines

The repository holds two pipelines while the second replaces the first.

| | Current pipeline | Rebuild |
|---|---|---|
| State | live and **frozen**: fixes for live breakage or security only (D172) | where all new data-layer work goes (D173) |
| Feeds | the registry and derived datasets, and through them the live site and atlas | `minetl-source` and `minetl-facets` |
| Command | `minetl` | `python -m minetl.runner` |
| Packages in `src/minetl/` | `jobs`, `requests`, `facets`, `checks`, `policy`, `publish`, `cards`, `usage` | `contracts`, `store`, `landing`, `producers`, `engine`, `runner`, `harness` |
| Start reading at | [ARCHITECTURE.md](docs/minetl/ARCHITECTURE.md) | [the guide](docs/guide/README.md) |

Both use `core`, `services`, `connectors`, `sources` and `registry`, and the same catalogue. The current pipeline is
deleted once the atlas reads the rebuild's tables ([CUTOVER.md](docs/minetl/rebuild/CUTOVER.md)).

## Quick start

Needs Python 3.12 or later and [uv](https://docs.astral.sh/uv/). These commands fetch one small source, the mineral
occurrences of the Australian Capital Territory, into `out/`. They need no credentials and publish nothing.

```sh
uv sync
uv run python -m minetl.runner check au_act_minocc               # does the source still answer?
uv run python -m minetl.runner run au_act_minocc --no-publish    # fetch it and decode its tables
uv run python -m minetl.runner status au_act_minocc              # what is held, and since when
```

Sources published as Access databases also need `mdbtools`.

## Layout

```
src/minetl/    the package, both pipelines (table above)
catalog/       the data that drives it: sources, ontology, mappings, crosswalks, settings
apps/minetl/   the Cloudflare Worker: the minetl page and the data service
schemas/       JSON Schemas of what an edition of the current pipeline delivers
tests/         the tests and their fixtures
docs/          the guide, design, decisions, costs and studies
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
