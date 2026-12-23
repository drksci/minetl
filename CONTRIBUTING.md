# Contributing

Read the [README](README.md) for the two pipelines, then [AGENTS.md](AGENTS.md) for the rules of the repository.
They apply to people and to coding agents.

## Where a change goes

- **New data-layer work** goes to the rebuild: a change under `openspec/changes/`, following
  [docs/minetl/rebuild/README.md](docs/minetl/rebuild/README.md).
- **The current pipeline is frozen** (D172). It takes fixes for live breakage or security. How it is extended is in
  [docs/minetl/PLATFORM.md](docs/minetl/PLATFORM.md). A merge that touches `src/minetl/`, `catalog/`, `pyproject.toml` or
  `uv.lock` starts an edition on the live system
  ([ARCHITECTURE.md](docs/minetl/ARCHITECTURE.md) section 6.1).
- **A new source** is an entry in `catalog/sources/`. Record its licence, and the evidence for it, before setting
  `redistribute: true`.

## Working

1. `uv sync` sets up the environment (Python 3.12 or later).
2. Branch from `main`: one piece of work, one branch, one pull request.
3. Run the checks below. CI does not run on pull requests, so write the results in the pull request.
4. Run `scripts/premerge.sh` right before merging.

| Check | Command |
|---|---|
| Fast tests, the default tier: contract tests on small fixtures | `uv run pytest -q` |
| Slow tests, once for a pull request that changes shared code | `uv run pytest -q -m slow` |
| Live probes of upstream services, only when needed | `uv run pytest -q -m live` |
| Lint and format | `uv run ruff check . && uv run ruff format --check .` |
| Types | `uv run pyright` |

## Rules worth knowing first

- **Acceptance tests are not edited to pass.** Contract tests and fixtures change only when the design does.
- **Upstream servers are slow and shared.** Retry later, and follow the access ladder (D83). Never solve a CAPTCHA,
  log in, or relax TLS (D70 is the one exception).
- **Metered services:** read [docs/COSTS.md](docs/COSTS.md), and update it in the same pull request.
- **Decisions** the design does not settle go in [docs/DECISIONS.md](docs/DECISIONS.md) with how to reverse them. The
  lead assigns the number at merge.
- **Commits** have a short subject in the imperative and a body that says why.

Code is contributed under the MIT licence, and schemas, mappings and documentation under CC BY 4.0
([NOTICE](NOTICE)).
