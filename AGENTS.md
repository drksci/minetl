# Working in this repository

minetl: open government mine-site data, kept as published and expressed through one ontology,
published on Hugging Face by a CocoIndex pipeline run as scheduled Jobs. This repository holds only
minetl. Its predecessor AMA (Abandoned Mines Atlas) was removed; its last state is the tag `ama-final`.

1. Read `docs/minetl/PLATFORM.md` (the extension points and the only ways to add a source, connector, mapping, facet, check, request handler, converter, store, endpoint or page type) and `docs/minetl/ARCHITECTURE.md` before changing anything. It is authoritative (`src/minetl/`,
   `catalog/`, `apps/minetl/`); `docs/minetl/PIPELINE.md` is the detailed reference it points to.
2. Your task brief is in `docs/BACKLOG.md` and `docs/DELEGATION.md`. Touch only the files it names.
3. Run the tests you touched while working. GitHub Actions does not run on pull requests or pushes (its minutes
   are metered; owner, 2026-12-13): the fast tier runs while working; the full suite (`uv run pytest -q`) is run locally,
   once per pull request that changes shared code, by its author or the lead, and the result is written in the
   pull request. Push once per piece of work, not per step.
4. Acceptance tests are never edited to pass: minetl's contract tests and fixtures (ARCHITECTURE.md).
5. If the spec is silent or looks wrong, stop and say so in the pull request; do not guess.
6. Upstream servers are slow and sometimes down. Retry later. A source that refuses a plain request is
   worked through the access ladder of `docs/DECISIONS.md` D83 (plain request, another official
   distribution, a real headless browser, a named browser tool, an owner-supplied pinned copy); it is
   never called blocked without trying. Never solve a CAPTCHA, log in, or take credentials from a
   site's code, and never relax TLS except for the one host of D70. Print aggregates, not rows.
7. Anything expensive or metered is optimised and cached aggressively (`docs/DECISIONS.md` D79).
   Read `docs/COSTS.md` before touching a metered service, and update its table in the same
   pull request.
8. Paths named in old decisions and briefs that no longer exist are history: `git show ama-final:<path>`.
9. **Rebase right before merging.** Run `scripts/premerge.sh` on the branch immediately before merging any pull
   request. It fails if the branch is behind origin/main, prints the files the branch changes (only the ones its work
   names) and, for each, the commits main gained on it since the branch was cut: check the branch still holds those
   changes. A squash merge of a stale tree puts back old versions of other people's files (#155 reverted #154).
10. **Cloudflare only through wrangler on the iMac, account drksci.** Every Cloudflare change (deploy,
   purge, route, setting) runs `wrangler` on `home-imac-01` over `ssh -o BatchMode=yes`, after `wrangler whoami`
   there shows the account drksci (c6e610a42f1f261bb8e487c8ff6036e4); build and deploy from a clean origin/main
   checkout on the iMac. Never the claude.ai Cloudflare connector or the ghostech tenancy. If Node's fetch times
   out to api.cloudflare.com, set `NODE_OPTIONS=--network-family-autoselection-attempt-timeout=2000`.
11. **Existing pipeline frozen** (owner, 2026-12-23; `docs/DECISIONS.md` D172). minetl's current dossier, atlas
   and edition pipeline, and prospect's app, accept only fixes for live breakage or security. All new data-layer work
   goes to the minetl rebuild (`docs/minetl/rebuild`, OpenSpec).
