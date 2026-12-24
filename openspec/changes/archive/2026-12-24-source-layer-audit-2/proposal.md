# Proposal

## Why

An independent audit of the source layer on 2026-12-24 read its code and records beside its specs. Most holds. This change
is what does not: one command that fails for a whole kind of source, one promise the code breaks, facts that entries should
give and do not, behaviour no test holds, repeated code, and things kept for the frozen pipeline that no table admits.

**Milestone:** M1, M5, M6 and M10 of [OPERATING.md](../../../../docs/minetl/rebuild/OPERATING.md), before the architect's drift
check. **It demonstrates** that `land`, `probe --compare` and the catalogue do what their specs say. **Time target:** half a
day of agent time. **Implementer:** Sonnet. **Reviewer:** Opus.

## What Changes

- `land <source> --units N` works on a collection: it fetches files as `run` does.
- `probe --compare` waits a host's pause between its two requests, and says that its control site passed. A blocked entry
  says so too.
- `covered_by` may name an entry that waits, and never one that is not filled.
- File formats are one enumeration; resource names in `runner` are the constants that exist.
- The git blob hash and the reading of a study area are each in one place.
- Tests for what `add` and `discover` do with a resting host and a refusal, for a machine out of memory or disk, and for the
  fixture that forbids the network. `add` asks nothing of a resting host, and remembers a download that failed.
- "Held, and waiting" names four more things that wait for the cutover, and two records that were wrong are put right.

**Out of scope:**

- What `cocoindex-sources` builds: `src/minetl/engine/`, `landing/{land,connector,ports,transport,raw}.py`,
  `runner/{fill,cycle,run}.py`, `connectors/{kind,drive}.py`. The version of a reader and the last place that hashes its own
  JSON are settled there or after it.
- The race over the `.part` name in `publish/stores.py`, which is frozen (D172).
- Settings no entry uses (`backoff`, `limits`, `storage: never`, `columns`, `quoting`): the owner asked for them.

**Success criteria** (iMac, on fakes and recorded answers):

| Command | Expected | Limit |
|---|---|---|
| `pytest -q tests/minetl/rebuild` | all pass, the tests named in `tasks.md` among them | 5 minutes |
| `openspec validate --all --strict` | no failure | 30 s |

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `landing`: landing a collection by hand, the pause inside a comparison, what a blocked and a covered entry say.
- `harness`: a kind whose listing is another source's tables has no pin.
- `naming-and-contracts`: `runner` names resources and file formats by their constants in arguments and dictionaries too.

## Impact

- **Files this change may touch:** `src/minetl/runner/{__main__,probe,add,selection,card,publish,publish_facets,catalogue}.py`,
  `src/minetl/runner/derived/{text,links}.py`, `src/minetl/connectors/file.py`, `src/minetl/core/remote.py`,
  `src/minetl/store/publisher.py`, `src/minetl/landing/pins.py`, `src/minetl/connectors/{ports,ogr,ckan}.py`,
  `src/minetl/contracts/paths.py`, `src/minetl/runner/report_files.py`, `src/minetl/services/http.py` (one method made
  public), `catalog/sources/*.yaml` (the 13 blocked entries),
  `tests/minetl/rebuild/**`, `docs/minetl/rebuild/{OPERATING,README}.md`, this change.
- **The frozen pipeline (D172):** no line of `src/minetl/{jobs,facets,sources}` changes, and no hash in `live_entries.json`.
- **Owner decisions touched, none contradicted:** a block stands (D175); no compatibility layers (D174); nothing twice (D79);
  the live pipeline is frozen (D172). No row of PLAN.md section 17 changes.

## Approval

Approved by the architect, 2026-12-24, with the rulings below.

1. The entry that covers another is read or waiting, never `not_filled`; `xx_osm_planet` may name `xx_osm_geofabrik`.
2. Each blocked entry records that the control site passed, from the log of the probes. An entry with no logged control may be
   compared once more; if it is no longer refused to both, its state is not changed and the architect is told.
3. `au_sa_mindep` is marked as other unverified entries are, unless that changes the hash of a live entry.
4. The repeated study-area reading uses the shared one if no frozen line changes.
5. If a live `wfs` source could serve features with no id or hits with no count, the work stops there and is reported.
6. `ckan_files` gets a pin only if `pins.py` can express it without a new mechanism; otherwise the requirement says why not.
7. The archive is not edited. What it says wrongly is corrected in OPERATING.md.
