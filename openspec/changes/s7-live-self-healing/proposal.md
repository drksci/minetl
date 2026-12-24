# Proposal

**On hold.** This change belongs to a layer that is not approved ([OPERATING.md](../../../docs/minetl/rebuild/OPERATING.md),
"Scope, and the circuit breaker"). No task of it is to be started, built on or archived until the architect approves the
layer and writes the approval and its date here. Its fetch half is
layer 1 and is built; what is on hold is the facets stage.

## Why

The pieces exist: sources are fetched in a fair order, decoded, turned into facets and published. But each piece is a
separate command that someone has to start, in the right order, and watch. On 2026-12-23 that someone was a set of
agents, which is the opposite of the design (`docs/minetl/rebuild/PLAN.md` section 1a, "It should just work"). This
step makes the runner look after itself: one command brings everything up to date and exits, any interruption is
repaired by the next start, and one view says what is live and what needs a person.

**Step S7, live and self-healing.** Brought forward ahead of S3 to S6 by the owner's direction, 2026-12-23.
**Demonstrates:** `run`, started once on the real store, killed part-way and started again, carries on with nobody
touching it. How much data has landed by then is not a measure of this step.
**Time target:** agent time about 4 hours across three implementers. No gating machine time.
**Implementer:** Sonnet. **Reviewer:** Opus, for the kill tests and the hold rules. Architect: Fable.

## What Changes

- **`run` with no arguments is the whole cycle:** fetch what is due, decode, build facets, publish both datasets, clean
  up, print what needs a person. It repeats until nothing is due, then exits. `run <source>...` narrows it;
  `--dry-run` prints the plan and fetches nothing; `--offline` neither fetches nor publishes.
- **Collections are sources like any other.** A source that is many files is fetched by the same cycle, a time slice
  at a time, after the source it is listed from. Its selection is in its catalogue entry.
- **Publishing is a stage of `run`,** a source at a time as each lands, and the facets once a pass.
- **Deleted, each replaced by a stage of `run`:** the commands `fill`, `reports`, `publish`, `publish-facets`. `verify`
  with no argument takes over `verify-facets`.
- **A folder backend for publishing** (`FilePublisher`, specified in S2 task 1.1, built here), so the whole cycle runs
  and is killed in tests with no network, and `run --rehearse` tries a real store against a temporary folder.
- **Holds, recomputed each run:** a fetch under half the bytes of the last one (built); a column a facet reads that
  is gone or has changed type; more than a set share of site ids lost. The last good data stays live. `run --accept
  <source>` releases one.
- **`status` explains itself:** for every source, whether it is live, due, waiting, failing or held, why, and the
  exact command where a person is needed. Read from the run history, the store and the catalogue; nothing is
  written by hand to make it true.
- **The catalogue keeps only judgement.** One field, `not_filled`, with `no dataset`, `terms` or `blocked`. That a
  host is down or that a kind has no reader is observed by the runner, never typed into an entry.

**Not in this step** (each stays where the outline had it, in `later-shared-work`): `setup` and a limits file;
alerts; automatic tuning of limits; splitting a fetch unit that times out; a hold on a change of licence text;
`--where`, `--until`, `--max-usd`, `--part`. No schedule is installed: the owner has runs started by hand.

## May touch

`src/minetl/runner/`, `src/minetl/landing/`, `src/minetl/store/`, `src/minetl/contracts/records.py`,
`tests/minetl/rebuild/`, `catalog/sources/*.yaml` (the `not_filled` field and the collection's selection only),
`docs/minetl/rebuild/`, this change. Nothing under `src/minetl/connectors/`, `core/`, `services/` or `jobs/`.

## Success criteria

On pinned data, with the folder backend, in the fast tier (each under 10 s):

- `run` on a clean store publishes the pinned source's tables and the facets; a second `run` makes no request beyond
  one watermark request a source and no commit.
- Killed at each of six points (mid-fetch, mid-decode, mid-compact, mid-upload, after a source commit, inside a
  collection batch), the next `run` ends with the same published tree, byte for byte, as a run that was never killed.
- `status` after each of those says nothing needs a person.

Once, by hand, on the iMac: `run --rehearse` on the real store ends cleanly and leaves no folder behind; then `run`
is started, killed after ten minutes, started again and left alone.

## Capabilities

### New Capabilities

- `operations`: the cycle, recovery, holds and `status`.

### Modified Capabilities

- `landing`: a collection is fetched by the cycle, with its selection in the catalogue (amends S4).
- `publish`: the folder backend; publishing as a stage (amends S2).

## Impact

- Installs nothing that runs by itself.
- The scripts under `~/minetl-runs/tools/settle/` and `~/minetl-runs/source/work-reports/` on the iMac are
  superseded and removed when this step is merged.
- Conditional requests and the per-source circuit breaker, listed here on 2026-12-23, are built (#260, `fill`).
