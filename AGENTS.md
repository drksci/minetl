# Working in this repository

minetl: open government mine-site data, kept as published and expressed through one ontology,
published on Hugging Face by a CocoIndex pipeline run as scheduled Jobs. AMA (Abandoned Mines
Atlas) is the deprecated predecessor in this repository: no further development; its last state is
the tag `ama-final`, and its code is removed step by step as minetl replaces it (`docs/BACKLOG.md` RM1).

1. Read `docs/minetl/ARCHITECTURE.md` before changing anything. It is authoritative for minetl
   (`src/minetl/`, `catalog/minetl/`, `apps/minetl/`). `docs/SPEC.md` remains authoritative only
   for the deprecated AMA code, which is changed only to remove it.
2. Your task brief is in `docs/BACKLOG.md` and `docs/DELEGATION.md`. Touch only the files it names.
3. Run the tests you touched while working. GitHub Actions does not run on pull requests or pushes (its minutes
   are metered; owner, 2026-12-13): the fast tier runs while working; the full suite (`uv run pytest -q`) is run locally,
   once per pull request that changes shared code, by its author or the lead, and the result is written in the
   pull request. Push once per piece of work, not per step.
4. Acceptance tests are never edited to pass: minetl's contract tests and fixtures (ARCHITECTURE.md), and
   for AMA `tests/test_data_contract.py`, which is deleted with AMA's code, never weakened.
5. If the spec is silent or looks wrong, stop and say so in the pull request; do not guess.
6. Upstream servers are slow and sometimes down. Retry later. A source that refuses a plain request is
   worked through the access ladder of `docs/DECISIONS.md` D83 (plain request, another official
   distribution, a real headless browser, a named browser tool, an owner-supplied pinned copy); it is
   never called blocked without trying. Never solve a CAPTCHA, log in, or take credentials from a
   site's code, and never relax TLS except for the one host of D70. Print aggregates, not rows.
7. Anything expensive or metered is optimised and cached aggressively (`docs/DECISIONS.md` D79).
   Read `docs/COSTS.md` before touching a metered service, and update its table in the same
   pull request.
