<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="site/src/assets/mark-dark.svg">
    <img src="site/src/assets/mark-light.svg" alt="" width="88">
  </picture>
</p>

<h1 align="center">minetl</h1>

<p align="center">
  <strong>Open government data about mine sites, kept exactly as each publisher served it,<br>with the source of every value.</strong>
</p>

<p align="center">
  <a href="https://drksci.github.io/minetl/"><strong>Documentation</strong></a> ·
  <a href="https://drksci.github.io/minetl/guide/using-the-data/">Use the data</a> ·
  <a href="https://drksci.github.io/minetl/guide/sources/">Find a source</a> ·
  <a href="https://drksci.github.io/minetl/guide/architecture/">Architecture</a> ·
  <a href="https://drksci.github.io/minetl/guide/roadmap/">Roadmap</a>
</p>

<p align="center">
  <a href="https://github.com/drksci/minetl/actions/workflows/docs.yml"><img src="https://github.com/drksci/minetl/actions/workflows/docs.yml/badge.svg?branch=main" alt="State of the documentation checks"></a>
  <a href="https://huggingface.co/datasets/drksci/minetl-source"><img src="https://img.shields.io/badge/data-Hugging%20Face-007a70?style=flat" alt="Data on Hugging Face"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/code-MIT-474643?style=flat" alt="Code: MIT"></a>
  <a href="LICENSE-DATA"><img src="https://img.shields.io/badge/schemas%20and%20docs-CC%20BY%204.0-474643?style=flat" alt="Schemas and documentation: CC BY 4.0"></a>
</p>

Mines are recorded by hundreds of agencies, each in its own format and its own words. minetl reads them, keeps what they
serve byte for byte, decodes it into tables, and expresses it through one model, so that a site recorded by several agencies
can be read as one record. The results are public datasets.

> [!CAUTION]
> Old mine workings are dangerous and recorded positions can be wrong. This data is not for navigation or safety decisions,
> and a record says nothing about whether a site may be entered.

## Try it

No account, and nothing to install but [DuckDB](https://duckdb.org):

```sql
SELECT "OCCURRENCE_NAME", "COMMODITY_NAMES", "ACCURACY_M"
FROM 'hf://datasets/drksci/minetl-source/tables/au_act_minocc/data/part-*.parquet'
LIMIT 10;
```

[Using the data](https://drksci.github.io/minetl/guide/using-the-data/) has more queries, and shows how to follow a value back to who said it.

## How it works

```mermaid
flowchart LR
    publishers["<b>Publishers</b><br/>surveys, agencies,<br/>data portals"] --> fetch["<b>Fetch</b><br/>politely, and only<br/>what changed"]
    fetch --> keep["<b>Keep</b><br/>byte for byte"]
    keep --> decode["<b>Decode</b><br/>the publisher's<br/>own columns"]
    decode --> join["<b>Join</b><br/>one record a site<br/><i>being redesigned</i>"]
    decode --> hub[("<b>Hugging Face</b><br/>open to everyone")]
    join --> hub
```

| It | By |
|---|---|
| **adds a publisher with settings, not code** | [connectors](https://drksci.github.io/minetl/guide/connectors/), one for each protocol: ArcGIS, WFS, OGC API, CKAN, STAC, plain files and more |
| **never alters a source** | storing each answer under its SHA-256, and putting anything it adds in another table |
| **does nothing twice** | asking first whether a source changed, where its publisher can say so reliably; data that did not change is not decoded or sent again |
| **survives being killed** | going on from the last page that arrived, and never publishing a record of something that is not there |
| **is polite** | one request at a time to a host, with pauses; a refused request may be tried in an ordinary browser that says what it is, never past a login or a CAPTCHA |
| **says what it could not read** | [listing every source](https://drksci.github.io/minetl/guide/sources/), with the reason where one is not read |

## Where it stands

| Part | State |
|---|---|
| Source layer: connectors, storage, decoding, publishing | **built** |
| Intermediate layer: shared tables made from the sources | a first version is published; being redesigned |
| Scheduled runs | none: a run is started by hand, so the datasets are as fresh as the last run |
| The live site and atlas | still read the current pipeline, below |

The [roadmap](https://drksci.github.io/minetl/guide/roadmap/) says what comes next.

## What is published

| Dataset | Holds | Made by |
|---|---|---|
| [`drksci/minetl-source`](https://huggingface.co/datasets/drksci/minetl-source) | each source as served, and its tables in the publisher's own columns | rebuild |
| [`drksci/minetl-facets`](https://huggingface.co/datasets/drksci/minetl-facets) | what minetl makes from the sources: values, sites, documents and the catalogue as tables | rebuild |
| [`drksci/minetl`](https://huggingface.co/datasets/drksci/minetl) | the registry: one record a site, its other names, and where sources disagree | current pipeline |
| [`drksci/minetl-sources`](https://huggingface.co/datasets/drksci/minetl-sources) | the current pipeline's copy of the sources, and the same values in minetl's schema | current pipeline |
| [`drksci/minetl-derived`](https://huggingface.co/datasets/drksci/minetl-derived) | tables worked out from the sources and the registry, one folder a facet | current pipeline |
| [`drksci/minetl-osm`](https://huggingface.co/datasets/drksci/minetl-osm) | places from OpenStreetMap and what rests on them, under the ODbL | current pipeline |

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

## Two pipelines

The repository holds two pipelines while the second replaces the first.

| | Current pipeline | Rebuild |
|---|---|---|
| State | live and **frozen**: fixes for live breakage or security only (D172) | where all new data-layer work goes (D173) |
| Feeds | the registry and derived datasets, and through them the live site and atlas | `minetl-source` and `minetl-facets` |
| Command | `minetl` | `python -m minetl.runner` |
| Packages in `src/minetl/` | `jobs`, `requests`, `facets`, `checks`, `policy`, `publish`, `cards`, `usage` | `contracts`, `store`, `landing`, `producers`, `engine`, `runner`, `harness` |
| Start reading at | [ARCHITECTURE.md](https://drksci.github.io/minetl/current-pipeline/architecture/) | [the guide](https://drksci.github.io/minetl/) |

Both use `core`, `services`, `connectors`, `sources` and `registry`, and the same catalogue. The current pipeline is
deleted once the atlas reads the rebuild's tables ([CUTOVER.md](https://drksci.github.io/minetl/design/cutover/)).

## Layout

```
src/minetl/    the package, both pipelines (table above)
catalog/       the data that drives it: sources, ontology, mappings, crosswalks, settings
apps/minetl/   the Cloudflare Worker: the minetl page and the data service
schemas/       JSON Schemas of what an edition of the current pipeline delivers
tests/         the tests and their fixtures
docs/          the guide, design, decisions, costs and studies
site/          the documentation website, made from docs/ and openspec/
openspec/      the rebuild's steps, as OpenSpec changes
scripts/       shell entry points of the current pipeline, the browser fetch step, the pre-merge check
ops/           the launchd job of the current pipeline
```

## Documentation

**[drksci.github.io/minetl](https://drksci.github.io/minetl/)** has every document, with search: the guide, the requirements, the design
and its decisions, the current pipeline, records and studies. It is made from `docs/` and `openspec/` whenever they change.

## Contributing

The most useful things are a [source to add](https://github.com/drksci/minetl/issues/new?template=source.yml), a [record that
is wrong](https://github.com/drksci/minetl/issues/new?template=record.yml), and a word from [a
publisher](https://github.com/drksci/minetl/issues/new?template=publisher.yml) about their data.
[CONTRIBUTING.md](https://drksci.github.io/minetl/guide/contributing/) covers setting up, the test tiers and the checks a pull request needs.

## Licences

Code is MIT ([LICENSE](LICENSE)). The schemas, mappings, identifiers and documentation are CC BY 4.0
([LICENSE-DATA](LICENSE-DATA)). Upstream data stays under its publisher's licence, recorded with its evidence for
each source in `catalog/sources/*.yaml`; where the two differ, the stricter terms govern. See [NOTICE](NOTICE) for
attribution and [CITATION.cff](CITATION.cff) to cite the data.
