# Proposal: pinned-tools

**Status: approved by the architect, 2026-12-30**, under the owner's request that a dependency is never a manual, fragile step. Implementer: Sonnet;
reviewer: the lead. Milestone: none (tooling). Time target: under an hour.

## Why

Every change needs the OpenSpec CLI, and it was installed by hand in a home folder on one machine, from a version range
that the repository did not hold. Nothing checked the specs on a pull request.

## What Changes

- `package.json` and `package-lock.json` pin OpenSpec 2.4.2, the version in use; `.node-version` states the Node.
- `npm ci && npx --no -- openspec validate --all --strict` replaces the `PATH` into a home folder.
- A workflow runs that command on every pull request.
- `AGENTS.md` gains the rule that nothing is installed by hand.

No capability changes, so there is no spec delta. No owner decision of `openspec/config.yaml` is touched.

## Files

`package.json`, `package-lock.json`, `.node-version`, `.gitignore`, `.github/workflows/openspec.yml`, `AGENTS.md`,
`CONTRIBUTING.md`, `docs/minetl/rebuild/OPERATING.md`, `docs/minetl/rebuild/README.md`.

## Success

In a clean checkout with Node 22.23.5, `npm ci && npx --no -- openspec validate --all --strict` exits 0 within a minute.

## Left out

Node itself is still put on a machine by hand; only its version is stated. The scripts under `~/minetl-runs/tools` on the
iMac are not moved.
