# minetl

Open government data about mine sites, kept as published and expressed through one ontology,
published on Hugging Face by a [CocoIndex](https://cocoindex.io) pipeline that runs as scheduled
Hugging Face Jobs.

**Status:** under construction. Slice 1 (Queensland's mineral occurrence register, from both of its
distributions) is the first live increment; see [docs/BACKLOG.md](docs/BACKLOG.md).

## What it publishes

| Where | What |
|---|---|
| [`drksci/minetl`](https://huggingface.co/datasets/drksci/minetl) | the registry: one record a site, each value with its source and provenance |
| [`drksci/minetl-sources`](https://huggingface.co/datasets/drksci/minetl-sources) | every source exactly as published, plus its harmonised form |
| [drksci.com/dossier/minetl](https://drksci.com/dossier/minetl) | the page: status, sources, ontology and a card per site, read from the Hub on request |

Data is open government data used under each publisher's licence; see [Licences](#licences).
Old mine workings are dangerous and recorded positions can be wrong: this data is not for
navigation or safety decisions.

## Quick start

```
uv sync
uv run minetl --help
uv run minetl extract au_qld_minocc      # raw source layer under .minetl/; publishes nothing
uv run pytest -q                         # the fast tier
```

Python 3.12 or later and [uv](https://docs.astral.sh/uv/) are the only prerequisites.

## Layout

```
src/minetl/      the package: core, connectors, sources, registry, facets, checks, policy, publish, services, jobs
catalog/         the catalogue: sources, ontology, mappings, crosswalks, enrichment candidates, minetl's own config
docs/minetl/     the design: ARCHITECTURE (start here), IDENTIFIERS, DELIVERY, PIPELINE, ONTOLOGY, WATER
docs/            BACKLOG (the order of work), DECISIONS, DELEGATION, COSTS
tests/minetl/    the tests; tests/fixtures/minetl holds their fixtures
scripts/         browser_fetch.mjs, the headless-browser step of the access ladder (D83)
```

## Tests

Three tiers, selected by pytest markers (`pyproject.toml`):

- `fast`: the default, contract tests on small fixtures; the whole tier runs in about 30 seconds.
- `slow`: run once per pull request that changes shared code: `uv run pytest -q -m slow`.
- `live`: probes of upstream services, only in the scheduled Job: `uv run pytest -m live`.

Also `uv run ruff check . && uv run ruff format --check .` and `uv run pyright`.

## Documents

- [docs/minetl/ARCHITECTURE.md](docs/minetl/ARCHITECTURE.md): what it is and how it fits together. Start here.
- [docs/BACKLOG.md](docs/BACKLOG.md): the order of work. [docs/DECISIONS.md](docs/DECISIONS.md): decisions and how to reverse them.
- [CONTRIBUTING.md](CONTRIBUTING.md): how to work on it.

AMA (Abandoned Mines Atlas), this repository's predecessor, is deprecated and removed. Its last
state is the git tag `ama-final`.

## Licences

Code: MIT ([LICENSE](LICENSE)). Our data contribution (schemas, mappings, identifiers, documentation):
CC BY 4.0 ([LICENSE-DATA](LICENSE-DATA)). Upstream data stays under its publisher's licence, recorded
per source in `catalog/sources/*.yaml`; the stricter terms govern. See [NOTICE](NOTICE).
To cite, see [CITATION.cff](CITATION.cff).
