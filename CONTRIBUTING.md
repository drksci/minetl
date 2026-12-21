# Contributing

minetl is built from a backlog of small slices; read [AGENTS.md](AGENTS.md) and
[docs/minetl/ARCHITECTURE.md](docs/minetl/ARCHITECTURE.md) first.

1. **Pick work from [docs/BACKLOG.md](docs/BACKLOG.md).** A new source, connector or facet is a catalogue file and one module;
   if it needs a change to `core/` or to another plug-in, say so in the pull request.
2. **Set up:** `uv sync`. Python 3.12 or later.
3. **Branch** from `main`, one piece of work per branch, one pull request per piece.
4. **Check before pushing:** `uv run pytest -q`, `uv run ruff check . && uv run ruff format --check .`, `uv run pyright`.
   Tests are in tiers (`fast` default, `slow`, `live`); see the README. CI does not run on pull requests; the author runs the
   suite and writes the result in the pull request.
5. **Acceptance tests are not edited to pass.** Contract tests and fixtures under `tests/minetl` change only with the design.
6. **Sources:** record the licence and the evidence for it in the catalogue entry before `redistribute: true`. Upstream
   servers are slow; follow the access ladder (D83); never solve a CAPTCHA, log in, or relax TLS (D70 excepted).
7. **Metered services:** read and update [docs/COSTS.md](docs/COSTS.md) in the same pull request.
8. **Decisions:** a choice the design does not settle goes in [docs/DECISIONS.md](docs/DECISIONS.md) with how to reverse it.
9. **Commits:** a short subject in the imperative; a body that says why.

Licences: code is MIT, our data contribution is CC BY 4.0 (see [NOTICE](NOTICE)); by contributing you agree your work is
licensed the same way.
