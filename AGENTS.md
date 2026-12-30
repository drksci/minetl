# Working in this repository

minetl collects open government data about mine sites, keeps it as each publisher served it, and publishes it on
Hugging Face as tables that share one ontology. Applications that use the data live in their own repositories.

Two pipelines share this repository ([CONTRIBUTING.md](CONTRIBUTING.md)):

- **The rebuild** is where new data-layer work goes. Start at `docs/minetl/rebuild/README.md`. To lead or review it, read
  `docs/minetl/rebuild/OPERATING.md` first: the method, the state of each step and what is held for the owner.
- **The current pipeline** feeds the live site and is frozen (D172): fixes for live breakage or security only. Read
  `docs/minetl/ARCHITECTURE.md` and `docs/minetl/PLATFORM.md` before changing it.

`D` numbers are rows of `docs/DECISIONS.md`. Setup, checks and pull requests are in [CONTRIBUTING.md](CONTRIBUTING.md).

## Where to find things

Read these when the task needs them, not before.

| Need | Where |
|---|---|
| What the rebuild must do, as requirements and scenarios | `openspec/specs/<capability>/spec.md`: the specs in force, each checked against the code before it was archived |
| How each part works, with drawings: source layer, connectors, sources, runs, data model | `docs/guide/README.md` |
| Work proposed or under way | `openspec/changes/<change>/`: `proposal.md` (why and what), `design.md` (how), `tasks.md` (the checklist), `specs/` (the requirements it adds or changes) |
| Finished changes | `openspec/changes/archive/` |
| The standing brief and the owner's decisions | `openspec/config.yaml` |
| Which layer the owner has approved, and the state of each | `docs/minetl/rebuild/OPERATING.md` |
| The design behind the specs | the guide for what is built, `docs/minetl/rebuild/NAMING.md` for names, paths and ids, `adr/` for why; `openspec/changes/later-shared-work/design.md` for what is not built |
| What the rebuild must match before cutover | `docs/minetl/rebuild/PARITY.md` |
| How a framework does something | its skill, loaded before designing with it: `cocoindex` (`.claude/skills/cocoindex`), `hf-cli`, `wrangler`; then its current documentation |

OpenSpec is the one place for requirements and tasks. A requirement is written as a spec in a change, approved by the
owner, built, and archived into `openspec/specs/`; nothing is built from a plan or a sprint table alone. The CLI is
pinned in `package.json`: `npm ci && npx --no -- openspec validate --all --strict`, with the Node of `.node-version`;
then `npx --no -- openspec list` or `show <change>`. On a machine without it, run it on the iMac.

Every piece of work is its own change, made with `openspec new change <name>`: proposal, tasks and spec deltas. The architect approves a change and records it in its
`proposal.md`; a change that contradicts a decision the owner recorded, and anything under "Live systems", go to the
owner. An approved change is built, it passes `openspec validate --all --strict`, and it is archived when its tasks are done.
Never add tasks to another change. Use the skills in `.claude/skills/`: `openspec-propose`, `openspec-update-change`,
`openspec-apply-change`, `openspec-sync-specs`, `openspec-archive-change`; `openspec` says which one fits.

## How we build

- **Choose the simplest thing that works.** Prefer what a library, Hugging Face or the file system already does. Add
  an abstraction when a second case needs it.
- **Nothing bespoke unless the owner agreed to it.** Before designing or building anything, find out how the
  framework in use (CocoIndex, Hugging Face, Cloudflare) already does it: load its skill and read its current
  documentation, not memory. If it has a way, use it. Building our own in its place needs the owner's agreement first,
  with the reason, and is recorded as an ADR.
- **A value with a meaning has one name.** States, statuses, kinds, stages, error classes, option keys, column and
  table names are an enum or a constant in `contracts` (or beside the one module that owns them), and code refers to
  the name. No bare string is compared, matched or written for one, so a rename is one edit and the type checker finds
  the rest.
- **The published data can change at any time.** When a schema, id or layout changes, rebuild from the stored
  originals and replace it. No migrations, aliases, deprecated fields or compatibility layers (D174).
- **Stay within the task.** If the design is silent or looks wrong, say so in the pull request instead of guessing.
  Report unrelated problems; don't fix them in passing.
- **A part and its page change together.** A pull request that changes how a part works updates its page in `docs/guide`.
  How to write and check a page is in the `minetl-docs` skill. After changing a connector or the catalogue, run
  `python -m minetl.runner.guide`; a test fails when a page is behind.
- **Check what you changed, once.** While working and before a pull request, run the tests of the parts you changed,
  and `ruff` and `pyright` on the files you touched; a few test files need no `heavy.sh`. The whole fast tier runs once,
  on the exact merge, at the merge gate. Do not run it again for a tree that has passed, and do not ask a worker or a
  reviewer to. A large part, such as `unify`, runs twice as fast with `pytest -n 4`; the whole tier that way is more
  memory than `heavy.sh` allows.
- **Tests state what the design promises.** Never change one to make it pass. Change it only when the design changes,
  and say so in the pull request.
- **Done means it is proven to work, not how much data has landed.** Build what makes a source work unattended, prove it
  with a test and one live check, and leave the loading to the run. Never watch a load or report its volume.
- **Nothing is installed by hand.** Every tool, library or model file the work needs is declared in the repository at
  an exact version (a file with its checksum or revision) and is fetched by a command.
- **Do nothing twice.** Work whose inputs haven't changed is not fetched, computed or uploaded again (D79). Read
  `docs/COSTS.md` before using a metered service, and update it in the same pull request.

## Publishers' servers

They are slow, shared, and not ours.

- Make requests through the project's HTTP client, not `curl` or a script of your own: it holds the pauses and limits.
  When a host starts refusing or dropping connections, stop and try another day.
- If a plain request is refused, try another official distribution, then an ordinary headless browser, then a copy the
  owner supplies (D83).
- Before calling a source blocked, test it: one request from our client and one from an ordinary headless Chrome, side by
  side, with a control site that must pass. Both fail with a server error or silence: retry another day. Only ours fails:
  fix our client or use the browser. Both are refused: it is blocked.
- A block stands by default. The owner can decide otherwise for one source, given the test result, licence, terms and
  options such as asking the publisher (D175). Record the answer in the source's catalogue entry.
- Never solve a CAPTCHA, log in, or use credentials found in a site's code. Never turn off TLS
  verification. D179 allows a public intermediate certificate for the hosts it lists; another host is a question for the
  owner.

## What may be published

- **Open by default.** Government data offered to the public is published, with credit, unless the publisher's own terms
  rule out passing it on (D177). An unstated licence is not a reason to hold a source: record it as not stated, never as
  an open licence. If a publisher objects, take the source down and tell the owner.
- **Source data is never altered.** Store and publish it exactly as the publisher served it: no redaction, anonymising,
  filtering or corrections (D176). Anything we add or infer goes in separate tables that point back to the source.
- **Safety:** in our own words, never say or imply that a mine is open, safe or accessible. Judgements about access stay private.
- **Secrets:** never in code, logs, output or commits.
- When checking data, print counts rather than rows.

## Live systems

The lead decides and does everything else, layers and scheduled jobs included, and reports it (owner, 2026-12-24).
Two things need the owner's approval first:

- **deploying or switching an application.** No deploy and no cutover until the rebuild supports everything the
  current pipeline and site do, in the same detail, so that nothing is lost; then the owner starts the cutover.
- **anything that costs money.**

Deleting a published dataset or its history cannot be undone: say what will go and get the owner's yes each time.

The job that starts a live edition of the current pipeline after a merge is not loaded on the iMac, so a merge starts
nothing until the owner loads it again. Heavy work runs on the iMac, and waits while an edition or atlas build is
running.

**This repository is public, so no self-hosted runner is ever registered on it**: a pull request from anyone could run code on
the machine (owner, 2026-12-28). GitHub runs the documentation workflow on its own machines and holds no publishing
token. Work on a schedule is our command line started by launchd on the iMac, from merged `main` only, with the token in a
file there that only its user can read.

Cloudflare changes run only through `wrangler` on the iMac (`ssh home-imac-01`), from a clean checkout of `main`, after
`wrangler whoami` shows the account `drksci` (`c6e610a42f1f261bb8e487c8ff6036e4`). Never use another account or a
Cloudflare connector.
