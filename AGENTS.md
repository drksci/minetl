# Working in this repository

AMA (Abandoned Mines Atlas): open government mine-site data, harmonised into Parquet
committed to this repository, by a CocoIndex pipeline run from GitHub Actions.

1. Read `docs/SPEC.md` before changing anything. It is authoritative. Section 13 lists
   what you must and must not do; section 2 has the file tree and commands.
2. Your task brief is in `docs/DELEGATION.md`. Touch only the files it names.
3. While working, run the tests you touched. Run the full `uv run pytest -q` and `uv run python -m ama.checks` once,
   before a pull request is opened or marked ready (owner, 2026-12-13: no excessive test or CI overhead).
4. `tests/test_data_contract.py` is the acceptance test for data. Never edit it to pass.
5. If the spec is silent or looks wrong, stop and say so in the pull request; do not guess.
6. Upstream servers are slow and sometimes down. Retry later. A source that refuses a plain request is
   worked through the access ladder of `docs/DECISIONS.md` D83 (plain request, another official
   distribution, a real headless browser, a named browser tool, an owner-supplied pinned copy); it is
   never called blocked without trying. Never solve a CAPTCHA, log in, or take credentials from a
   site's code, and never relax TLS except for the one host of D70. Print aggregates, not rows.
7. Anything expensive or metered is optimised and cached aggressively (`docs/DECISIONS.md` D79).
   Read `docs/COSTS.md` before touching a metered service, and update its table in the same
   pull request.
