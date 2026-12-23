# minetl rebuild

The rebuild of minetl's data layer, from source to facets, on CocoIndex v1. It is built beside the
current pipeline, which is frozen (D172) and deleted at cutover.

**Status, 2026-12-23:** S1 is built and merged. The source fill and its publisher are built too, and
[`drksci/minetl-source`](https://huggingface.co/datasets/drksci/minetl-source) holds 52 sources with data.
`drksci/minetl-facets` does not exist yet, and nothing in the live app has changed.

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
| [MEASUREMENTS.md](MEASUREMENTS.md) | Every measured number, with the machine and the command. |

## Steps

| Step | Change | State |
|---|---|---|
| S1 first table | `openspec/changes/s1-first-table` | built; record schemas moved to S2 |
| S2 first publish | `openspec/changes/s2-first-publish` | specified; the publisher of the source dataset came ahead of it, facets are not published |
| S3 reader proof | `openspec/changes/s3-reader-proof` | specified |
| S4 document text | `openspec/changes/s4-document-text` | specified |
| S5 links | `openspec/changes/s5-links` | specified |
| S6 document layout | `openspec/changes/s6-document-layout` | specified; depends on S3's decision |
| S7 live and self-healing | `openspec/changes/s7-live-self-healing` | specified; the folder backend and `--rehearse` are built |
| S8 `add` | `openspec/changes/s8-add-source` | outline |
| Later | `openspec/changes/later-shared-work` | outline |

S1 stays under `openspec/changes/` until its last task, one run of the full suite, is done. Then `openspec archive s1-first-table` moves it.

## Running it

The rebuild runs **by hand**. Nothing fetches or publishes on a schedule, and none is added without the owner.

| Command (`python -m minetl.runner …`) | Does |
|---|---|
| `check <source>` | one cheap pass that says whether the source still works |
| `fill [source...]` | fetches every due source, or those named, and decodes their tables; one run at a time |
| `status [source...]` | one line a source from the run history |
| `run <source>...` | brings tables, statements and sites up to date from what is landed |
| `publish [source...]` | sends what is new to `drksci/minetl-source`; `--dry-run` says what it would send |
| `publish [source...] --rehearse`, `publish-facets --rehearse` | publishes into a temporary folder instead, reads it back and removes it; no token; `--keep` leaves it |
| `reports [--near <sites> --within-km <n> --limit <n>]` | lands the report files not yet held, as served, and decodes each batch; `--dry-run` counts them |
| `verify <source>` | reads a published source back without a token and checks its bytes |

A rehearsal copies at most 2 GB (cloned files take no disk and do not count); one that a killed run left is removed by the next rehearsal.

`land` fetches a small sample for a test pin. By default everything is written under `out/` in the current folder.
The public dataset is filled from one store, on the owner's iMac, where the commands are:

```sh
export PATH=$HOME/.local/bin:$HOME/.local/mdbtools-env/bin:$PATH      # mdbtools, for Access databases
base=$HOME/minetl-runs/source
export MINETL_STORE=file://$base/store MINETL_STAGING=$base/staging PYTHONPATH=$base/code/src
cd "$base/code"                                                       # a checkout of main
python=$HOME/minetl-runs/rebuild/.venv/bin/python

"$python" -m minetl.runner fill --work "$base/work"
HF_TOKEN=$(cat ~/.config/minetl/hf_token) HF_HUB_DISABLE_XET=1 "$python" -m minetl.runner publish
```

`HF_HUB_DISABLE_XET=1` works around a hang described in [NOTES.md](NOTES.md).

## Rules for anyone working here

- Every implementing pull request updates the spec it implements and these documents, in the same pull
  request (`openspec/config.yaml`).
- `openspec validate --all --strict` passes before a pull request is opened. The CLI is installed on the
  iMac under `~/minetl-runs/tools`; nothing is installed on the laptop.
- A claim about a library is either verified against its documentation or marked unconfirmed with the test
  that settles it (PLAN.md section 10).
- Names follow GLOSSARY.md and NAMING.md. A new word needs a reason and an entry.
