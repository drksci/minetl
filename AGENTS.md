# Working in this repository

AMA (Abandoned Mines Atlas): open government mine-site data, harmonised into Parquet
committed to this repository, by a CocoIndex pipeline run from GitHub Actions.

1. Read `docs/SPEC.md` before changing anything. It is authoritative. Section 13 lists
   what you must and must not do; section 2 has the file tree and commands.
2. Your task brief is in `docs/DELEGATION.md`. Touch only the files it names.
3. Before every commit: `uv run pytest -q` and `uv run python -m ama.checks`.
4. `tests/test_data_contract.py` is the acceptance test for data. Never edit it to pass.
5. If the spec is silent or looks wrong, stop and say so in the pull request; do not guess.
6. Upstream servers are slow and sometimes down. Retry later; never bypass TLS or bot
   protection. The one exception, approved by the owner on 2026-12-13, is in
   `docs/DECISIONS.md` D70 (one named host, narrowest method first); it never widens. Print aggregates, not rows.
7. Anything expensive or metered is optimised and cached aggressively (`docs/DECISIONS.md` D79).
   Read `docs/COSTS.md` before touching a metered service, and update its table in the same
   pull request.
