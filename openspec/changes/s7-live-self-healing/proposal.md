# Proposal

## Why

Until here everything ran from pins. This step points the same code at live publishers and makes it look
after itself on one machine: it fetches only what changed, a rerun does nothing, any interruption is
repaired by the next run, and one view says what is live and what needs a person. Outline only; it is
specified in full when S6 is done. Design: `docs/minetl/rebuild/PLAN.md` sections 1a and 2.

**Step S7, live and self-healing.** Estimate: agent time about 3 hours. Gating machine time: one polite
full fetch of `au_qld_minocc`, 20 to 40 minutes (unmeasured).
**Implementer:** Sonnet. **Reviewer:** Opus, for the hold rules and the kill tests.

## What Changes

- Watermarks and deltas on a live source; unit hash then row hash stop cascades.
- Hold rules, recomputed each run: a sharp drop in rows, a change of columns, a change of licence text.
  `accept: <snapshot_id>` in the source YAML releases a hold.
- `minetl setup`: detect cores, memory, disk, container runtime, credential; derive limits; install the
  launchd schedule (every 15 minutes) that runs `minetl run`.
- `minetl run` with no flags does the right next thing; `minetl plan` prints it with its cost.
- `minetl status`: what is live, what is held or failing, and the next command for each. One alert per
  problem.
- Cleanup at the end of every run, to the scratch and state budgets.

**Demonstration:** a second run fetches one watermark request per source and nothing else; one changed
upstream row reprocesses only its dependants; the run is killed mid-fetch, mid-produce, mid-compact,
mid-upload and after the commit, and each time the next run finishes correctly with no manual step; a
malformed unit is quarantined and a column change holds the source while the last good edition stays live.

## Capabilities

### New Capabilities

None in this outline. The full change adds `operations` (setup, schedule, status, recovery, holds).

### Modified Capabilities

None in this outline.

## Impact

- Installs a launchd job on the iMac. First step that talks to publishers on a schedule: D83 applies.
- Reserved, not built: `--where`, `--until`, `--max-usd`, `--part` are parsed and applied to the plan.
