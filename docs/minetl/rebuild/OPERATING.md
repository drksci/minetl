# Operating the rebuild

How the work is run, where it stands, and how a new session picks it up. The lead keeps the state table below true
in the same pull request as any merge that changes it. The design is [PLAN.md](PLAN.md); the tasks are
`openspec/changes/`; the order of work is [SPRINTS.md](SPRINTS.md); this page is the method and the state.

## Starting a session, or taking one over

1. Read `AGENTS.md`, `openspec/config.yaml`, [PLAN.md](PLAN.md) sections 1 to 6 and 17, [NAMING.md](NAMING.md),
   [SPRINTS.md](SPRINTS.md) and this page. Not a summary of them.
2. Read the state table below and `openspec list`. Do not rely on what a previous session remembered.
3. Continue the lowest rung that is not closed. Start nothing above it.

## Roles

| Who | Does | Never |
|---|---|---|
| Owner | decides scope, anything in `AGENTS.md` "Live systems", a conflict with a recorded decision, the cutover | |
| Architect (Fable, one at a time) | the design and specs, each sprint's tasks, the review that closes a rung, rulings | builds, or watches a run |
| Lead (Opus) | starts workers, reviews and merges each pull request against its spec, runs the checks on the real store, keeps this page true | ticks a task from a claim |
| Worker (Sonnet) | one task: the files of its row, its tests, its spec text | touches another file without asking |

## The ladder: stabilised from the ground up

Each rung rests on the ones under it. A rung is **closed** when every task of its change is ticked by a check that
was run (not by a pull request's claim), its commands have been run on the real store with what they printed in
[MEASUREMENTS.md](MEASUREMENTS.md), the architect has reviewed it against its spec and PLAN.md, and the change is
archived. An open task is finished, or moved out by a written ruling; it is never left behind. Nothing of a higher
rung is merged while a lower one is open.

| Rung | Change | Proves | State, 2026-12-24 |
|---|---|---|---|
| 1 | S1 first table | contracts, the adapter seam and its contract suite, `statement` and `site` equal to the old edition | built; 2 tasks unticked; not closed |
| 2 | S7 live and self-healing | one `run`, holds, `status`, recovery from a kill | built; 1 task unticked; not closed |
| 3 | S2 first publish | both datasets, cards, catalogue tables, `docs.json`, the guardrails | built but for tasks 2.1 to 2.3 (scratch cap, memory, deletable work folder); not closed |
| 4 | S4 document text | `document`, `chunk` | built; 3 tasks unticked; not closed |
| 5 | S5 group A, S8 group A | links from what publishers state; `add` | built; the demonstration of `add` (A.6) is left |
| 6 | Sprint 3's milestone | the rebuild is live: a run by itself, a no-change run, `verify`, `docs.json` | not run |
| 7 | S9 the app's tables | every table the app reads, equal to the old edition | `site_profile` built, comparison found the registry differs in 11 ids (CUTOVER.md); the rest on hold |
| after the cutover | S3, S5 group B, S6, S8 group B | text mentions, PDFs, layout | specified only |

**Whether a kind of source works is said by the tests.** Every connector kind passes the adapter contract suite on a
recorded body (`tests/minetl/rebuild/test_adapter_*.py`, `test_landing.py`), and task 3.8 adds the test that fails
when a kind has none. `status` says why a single source cannot work. How much has been fetched is the run's
business and is not a measure of anything here.

## Held, and waiting for the owner

| What | Why | Asked |
|---|---|---|
| The `places` table (sprint 4, task 4.2) | its old rule reads Wikidata; PLAN.md section 9 records "places from OpenStreetMap only" | 2026-12-24 |
| S9 itself | PLAN.md section 1 lists the app cutover as a non-goal; the review of sprint 2 added the app's tables to make a cutover possible | 2026-12-24 |
| A scheduled `run` | `AGENTS.md` and PLAN.md section 2: no schedule without the owner's decision | when rung 6 passes |
| 11 site ids that differ from the old edition | regroupings of single `au_nat_eno` records; matters only if the app links one | being checked against the 28 dossiers |
| `mx_sgm_geoinfomex` and the other refused sources | a block stands unless the owner decides (D175) | at the cutover |

## A pull request, from task to merge

1. The task is a row of SPRINTS.md and a task of an OpenSpec change, with the files it owns and the check that proves it.
2. One worker, one branch, one worktree on the iMac. It changes code, tests, the spec text and these documents together.
3. The lead reads the diff against the spec, then runs the whole fast tier on the merged tree (`gate`, below). A test
   is changed only when the design changed, and the pull request says so.
4. Merge. If it changes a state above, this page changes in the same merge.
5. At the end of a sprint the lead runs the milestone on the real store and the architect reviews; then the rung closes.

## What every worker is told

- Read `AGENTS.md`, `openspec/config.yaml`, the row and the tasks, their design and spec, then the code. Follow the
  repository's instructions only.
- The simplest thing that works; delete what is replaced; no aliases, no migration. Source data is never altered.
  No Hugging Face call. Other repositories are frozen: do not read or change them. No secrets; counts, not rows.
- Stay in the files of the row. If another is needed, say so and stop on that point.
- Never change a test to make it pass; list each test whose promise a ruling changed. Ruff and pyright clean on the
  files changed; `openspec validate --all --strict` clean. Tick only what a test proves.
- If a ruling is wrong or cannot be built as written, stop on that point, go on with the rest, and report at once.
- End with a short report: pull request, each task with the test that proves it, counts, and anything that failed
  or took too long with its cause and smallest fix ([NOTES.md](NOTES.md)).

## The iMac (`ssh home-imac-01`)

| For | Command or place |
|---|---|
| One heavy command at a time | `~/bin/imac-build <command>` for every pytest, pyright and store build; a network wait never holds it |
| The shared environment | `~/minetl-runs/rebuild/.venv` with `PYTHONPATH=src`; not changed by a worker |
| A worker's checkout | a git worktree `~/minetl-runs/w-<task>` from `origin/main`; `TMPDIR` under `/Volumes/minetl-test` |
| The gate | `~/bin/imac-build bash ~/minetl-runs/tools/gate-apfs.sh <pr>…`: the fast tier on `main` merged with those pull requests, in four parts, about 2 minutes |
| OpenSpec | `PATH=$HOME/.local/node/bin:$HOME/minetl-runs/tools/openspec-cli/node_modules/.bin:$PATH openspec validate --all --strict` |
| The real store | `~/minetl-runs/source` (`code` a checkout of `main`, `store`, `work`, `logs`); `bash ~/minetl-runs/source/run.sh <command>` runs `python -m minetl.runner` on it and reads the token itself |
| The frozen edition | `~/minetl-runs/rebuild-baseline/` (edition 13 and 12), for the comparisons of CUTOVER.md |
| Not to be touched | `~/minetl-runs/{home,home-edition,edition-state,minetl}` and `~/prospect-atlas`: the old pipeline |

A `run` on the real store is started by hand, detached, and left: nobody watches it, and a kill is safe.
