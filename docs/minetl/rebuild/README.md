# minetl rebuild

The rebuild of minetl's data layer, from source to facets, on CocoIndex v1. It is built beside the
current pipeline, which is frozen (AGENTS.md rule 11, D172) and deleted at cutover.

**Status, 2026-12-23:** S1 is built on branch `rebuild-s1`: the new path gives the rows of edition
2026-12-22.13 for all 22 harmonised sources and the registry (CUTOVER.md). Nothing is published and nothing live has changed.

| Read | For |
|---|---|
| [PLAN.md](PLAN.md) | The design: goals, components, steps, and every table the owner asked for. Start at sections 1 to 6. |
| [EXAMPLE.md](EXAMPLE.md) | One record and one report followed from source to published facet: YAML, paths, SQL, commands, cards. |
| [GLOSSARY.md](GLOSSARY.md) | The vocabulary. Twenty words. |
| [NAMING.md](NAMING.md) | Rules for names, the layout of both datasets, ids and hashes, records, conformance vectors. |
| [adr/](adr/) | One record per significant choice. All eight are accepted (D173). |
| [CUTOVER.md](CUTOVER.md) | One page: what the app reads, what replaces each table, the proof, the switch, the way back. |
| [NOTES.md](NOTES.md) | Friction notes from the build: one line each, deleted when resolved. |
| `openspec/` (repository root) | The work, as OpenSpec changes: `s1-first-table` to `s8-add-source`, and `later-shared-work`. |
| MEASUREMENTS.md | Created by S2 and S3: every measured number, with the machine and the command. |

## Steps

| Step | Change | State |
|---|---|---|
| S1 first table | `openspec/changes/s1-first-table` | built; history files and record schemas moved to S2 |
| S2 first publish | `openspec/changes/s2-first-publish` | specified |
| S3 reader proof | `openspec/changes/s3-reader-proof` | specified |
| S4 document text | `openspec/changes/s4-document-text` | specified |
| S5 links | `openspec/changes/s5-links` | specified |
| S6 document layout | `openspec/changes/s6-document-layout` | specified; depends on S3's decision |
| S7 live and self-healing | `openspec/changes/s7-live-self-healing` | outline |
| S8 `add` | `openspec/changes/s8-add-source` | outline |
| Later | `openspec/changes/later-shared-work` | outline |

## Rules for anyone working here

- Every implementing pull request updates the spec it implements and these documents, in the same pull
  request (`openspec/config.yaml`).
- `openspec validate --all --strict` passes before a pull request is opened. The CLI is installed on the
  iMac under `~/minetl-runs/tools`; nothing is installed on the laptop.
- A claim about a library is either verified against its documentation or marked unconfirmed with the test
  that settles it (PLAN.md section 10).
- Names follow GLOSSARY.md and NAMING.md. A new word needs a reason and an entry.
