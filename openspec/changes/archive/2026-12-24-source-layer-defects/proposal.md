# Proposal

## Why

On 2026-12-24 every requirement and ticked task of the source layer was checked against the code. Most of it holds. This
change is what does not: settings that are accepted and do nothing, two published counts that are always 0, a pause that
is not kept between two sources of one host, and behaviour that no test holds.

**Milestone M1** ([OPERATING.md](../../../docs/minetl/rebuild/OPERATING.md)), what is left of it: a source is fetched,
stored as served and decoded, and everything its specs say is held by a test. **Time target:** half a day of agent
time. **Implementer:** Sonnet. **Reviewer:** Opus. **Needs the owner's approval before it is built.**

## What Changes

- The run history counts the requests and retries of each attempt, instead of publishing 0.
- **BREAKING:** settings nothing reads are deleted: `backoff.pause_s`, and `limits.requests_per_host`, `page_rows` and
  `cpu_workers`. No catalogue entry sets any of them. A host's pause is said in `fetch.yaml`, and nowhere else.
- `backoff.attempts` is the number of times a request is sent, not one less.
- `check` and `land --units` follow an entry's `limits`, as `run` does.
- A host's pause is kept across the sources of one run.
- Tests for: identical bytes in two units, a refused table source in a run, growth of a source of each paged kind,
  CocoIndex imported by a producer, the staging file of a unit that left, the cases of RFC 8785, and `plain`.
- NAMING.md loses the rows of things that have no function.
- What the audit of `source-coverage` found, 2026-12-24 (tasks 5 to 7): a check costs its sample for every kind, a source
  without a change marker can pass, a fault of an entry is a verdict and not a traceback, `check` remembers a failing host,
  a listing stays on its host, a pin is compared whole, and logic that connectors repeat lives once.
- `catalog_connector` loses `has_contract_test`, which said the same of every kind, and `docs.json` gains the storage modes.
- `discover` names no kind.

**Out of scope, because another change has it:**

- An enumeration of the `not_filled` reasons: `source-coverage` 4.1 (`NotFilled`).
- The tests of the browser session (two hosts, a killed command) and of a blocked entry's note: `browser-access` 2.1 to
  2.3, the change whose requirements they hold.
- A committed pin and its replay: `source-coverage` 1.5 and 1.6. Anything of layer 2: `mapping-as-built`.

**Success criteria** (iMac):

| Command | Expected | Limit |
|---|---|---|
| `uv run pytest -q tests/minetl/rebuild tests/minetl/test_minetl_http.py tests/minetl/test_minetl_architecture.py` | all pass, the new tests among them | 5 minutes |
| `python -m minetl.runner check <source>` with an entry that sets `backoff.pause_s` (a test's catalogue) | refused, naming the key | 5 s |

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `landing`: how bodies are stored, what a refusal does to a run, the pause of a host, the counts of an attempt, and
  that a setting does what it says.
- `naming-and-contracts`: the vectors of canonical JSON and of a cell; named values in `connectors` too.

## Impact

- **Files this change may touch, beside those below:** `src/minetl/connectors/**` (`Backoff` and `Limits` are in
  `connectors/ports.py` since `source-coverage`), `src/minetl/landing/**`, `src/minetl/harness/adapter_contract.py`,
  `src/minetl/runner/{catalogue,holds,discover,add,catalog_tables,docs_json,report_files}.py`, `tests/pins/**`,
  `catalog/minetl/rebuild/facets.yaml`, `docs/minetl/rebuild/OPERATING.md`.
- **Named first:** `src/minetl/services/http.py`, `src/minetl/landing/transport.py`,
  `src/minetl/runner/{fill,__main__}.py`, `src/minetl/contracts/vectors/keys.json`, `src/minetl/contracts/keys.py` (only if a
  vector shows it wrong), `catalog/sources/*.yaml` (four entries), `docs/minetl/rebuild/NAMING.md`, and under
  `tests/minetl/`: `test_minetl_http.py`, `test_minetl_architecture.py`, `rebuild/test_{contracts,cycle,fill,landing,run}.py`,
  `rebuild/test_adapter_*.py`.
- `services/http.py` is shared with the frozen pipeline (D172): the new argument is optional, and the pipeline does not
  pass it.
- `source-coverage` has merged (`b94114a3`); it is archived with this change, when what the audit found in it is mended.
- **Owner decisions touched, none contradicted:** no compatibility layers (D174); the ladder of D83 and the block that
  stands (D175); nothing twice (D79).

## Approval

Approved by the architect, 2026-12-24, inside the source layer the owner approved. Built after `source-coverage` merges, since both change the same files.
