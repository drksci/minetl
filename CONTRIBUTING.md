# Contributing

[AGENTS.md](AGENTS.md) has the rules of the repository. They apply to people and to coding agents.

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

## Try the code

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
site/          the documentation website, made from docs/ and openspec/
openspec/      the rebuild's steps, as OpenSpec changes
scripts/       shell entry points of the current pipeline, the browser fetch step, the pre-merge check
ops/           the launchd job of the current pipeline
```

## Where a change goes

- **New data-layer work** goes to the rebuild: a change under `openspec/changes/`, following
  [docs/minetl/rebuild/README.md](docs/minetl/rebuild/README.md).
- **The current pipeline is frozen** (D172). It takes fixes for live breakage or security. How it is extended is in
  [docs/minetl/PLATFORM.md](docs/minetl/PLATFORM.md). A merge that touches `src/minetl/`, `catalog/`, `pyproject.toml` or
  `uv.lock` starts an edition on the live system
  ([ARCHITECTURE.md](docs/minetl/ARCHITECTURE.md) section 6.1).
- **A new source** is an entry in `catalog/sources/`. Record its licence and where the publisher states it, or
  that none is stated. `redistribute: no` is for terms that rule out passing the data on; quote them (D177).

## Working

1. `uv sync` sets up the environment (Python 3.12 or later).
2. Branch from `main`: one piece of work, one branch, one pull request.
3. Run the checks below and write the results in the pull request. GitHub checks the documentation only
   (`.github/workflows/docs.yml`).
4. Rebase on `main` and run `scripts/premerge.sh` right before merging. A squash merge of a stale branch puts old
   versions of other people's files back (#155 did).

| Check | Command |
|---|---|
| Fast tests, the default tier: contract tests on small fixtures | `uv run pytest -q` |
| Slow tests, once for a pull request that changes shared code | `uv run pytest -q -m slow` |
| Live probes of upstream services, only when needed | `uv run pytest -q -m live` |
| Lint and format | `uv run ruff check . && uv run ruff format --check .` |
| Types | `uv run pyright` |

## Records

- **Decisions** the design does not settle go in [docs/DECISIONS.md](docs/DECISIONS.md) with how to reverse them. The
  lead assigns the number at merge.
- **Commits** have a short subject in the imperative and a body that says why.

Code is contributed under the MIT licence, and schemas, mappings and documentation under CC BY 4.0
([NOTICE](NOTICE)).
