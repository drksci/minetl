# Contributing

How to try the code, where a change goes, and what it has to pass. [AGENTS.md](AGENTS.md) has the rules of the repository, which
apply to people and to coding agents alike.

## Try the code

Needs Python 3.12 or later and [uv](https://docs.astral.sh/uv/). These commands fetch one small source, the mineral occurrences of
the Australian Capital Territory, into `out/`. They need no credentials and publish nothing.

```sh
uv sync
uv run python -m minetl.runner check au_act_minocc               # does the source still answer?
uv run python -m minetl.runner run au_act_minocc --no-publish    # fetch it and decode its tables
uv run python -m minetl.runner status au_act_minocc              # what is held, and since when
```

Sources published as Access databases also need `mdbtools`.

## Where a change goes

| To | Change | Read first |
|---|---|---|
| add a source | an entry in `catalog/sources/`, with its licence and where the publisher states it, or that none is stated | [Catalogue](docs/guide/catalogue.md) |
| read a new protocol | one connector class, and its tests | [Plugins](docs/guide/plugins.md) |
| change how a part works | a written requirement first, then the code, its tests and its page of the guide | below |
| mend the guide | the page in `docs/guide/`; the website is built from it | [the guide](docs/guide/README.md) |

`redistribute: no` is for terms that rule out passing the data on. Quote them in the entry.

## Requirements

Nothing is built from a plan alone. A change starts as a proposal that says why and what, with requirements written as scenarios
that say when each promise is kept. It is reviewed, built with tests, checked by someone who did not build it, and only then do its
requirements come into force. The tool is [OpenSpec](https://openspec.dev): proposals are in `openspec/changes/`, and the
requirements in force are in `openspec/specs/`.

## Layout

```
src/minetl/    the package
catalog/       the data that drives it: sources, mappings, settings
tests/         the tests and their recorded answers
docs/guide/    the guide, from which the website is made
site/          the website's own code
openspec/      requirements in force, and changes under way
```

Some packages of `src/minetl/` (`jobs`, `requests`, `facets`, `checks`, `policy`, `publish`, `cards`, `usage`) belong to an earlier
pipeline that takes fixes only. New work goes to `contracts`, `store`, `landing`, `engine`, `connectors` and `runner`.

## Working

1. `uv sync` sets up the environment, and `npm ci` the OpenSpec tool, on the Node of `.node-version`.
2. Branch from `main`: one piece of work, one branch, one pull request.
3. Run the checks below and write the results in the pull request.
4. Rebase on `main` and run `scripts/premerge.sh` right before merging, so that the checks pass on the exact merge.

| Check | Command |
|---|---|
| The tests of the parts you changed, while working | `uv run pytest -q tests/minetl/rebuild/unify` (for example) |
| Fast tests, the default tier, once before merging | `uv run pytest -q` |
| Slow tests, once for a pull request that changes shared code | `uv run pytest -q -m slow` |
| Live probes of publishers' services, only when needed | `uv run pytest -q -m live` |
| Lint and format | `uv run ruff check . && uv run ruff format --check .` |
| Types | `uv run pyright` |
| Specs and changes | `npm ci && npx --no -- openspec validate --all --strict` |

Commits have a short subject and a body that says why.

## Licence

Code is contributed under the MIT licence, and schemas, mappings and documentation under CC BY 4.0 ([NOTICE](NOTICE)).
