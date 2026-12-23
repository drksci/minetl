# minetl rebuild

The rebuild of minetl's data layer, from source to facets, on CocoIndex v1. It is built beside the
current pipeline, which is frozen (D172) and deleted at cutover.

**Status, 2026-12-23:** S1 and S7 are built. Both datasets are public:
[`drksci/minetl-source`](https://huggingface.co/datasets/drksci/minetl-source) (95 sources are live) and
[`drksci/minetl-facets`](https://huggingface.co/datasets/drksci/minetl-facets) (`statement` for 22 sources, and the
sites built from them). `run` published its first source on 2026-12-23 ([MEASUREMENTS.md](MEASUREMENTS.md), S7).
Nothing in the live app has changed.

The documentation of the datasets, as data, is generated with each publish of the facets and read with no token at
<https://huggingface.co/datasets/drksci/minetl-facets/resolve/main/docs.json>.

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
| [SPRINTS.md](SPRINTS.md) | The remaining work as four sprints, with the review of each: goal, milestone, tasks, who owns which files, the owner's decisions. Sprint 3 ends with the rebuild live, sprint 4 with it ready to cut over; the mentions, the layout parser and the PDFs (S3, S5 group B, S6, S8 group B) come after the cutover. |
| [MEASUREMENTS.md](MEASUREMENTS.md) | Every measured number, with the machine and the command. |

## Steps

| Step | Change | State |
|---|---|---|
| S1 first table | `openspec/changes/s1-first-table` | built; record schemas moved to S2 |
| S2 first publish | `openspec/changes/s2-first-publish` | specified; both publishers came ahead of it, and both datasets are public |
| S3 reader proof | `openspec/changes/s3-reader-proof` | specified |
| S4 document text | `openspec/changes/s4-document-text` | built (`document`, `chunk`); the real-store run is left |
| S5 links | `openspec/changes/s5-links` | specified |
| S6 document layout | `openspec/changes/s6-document-layout` | specified; depends on S3's decision |
| S7 live and self-healing | `openspec/changes/s7-live-self-healing` | built (`run`, holds, `status`, kill tests); run, killed and run again on the real store |
| S8 `add` | `openspec/changes/s8-add-source` | group A (`add`) built; the demonstration (task A.6) is still to do; group B is after the cutover |
| S9 the app's tables | `openspec/changes/s9-app-tables` | `site_profile` built by `run`, comparison with the frozen edition not yet run; the rest in sprint 4 |
| Later | `openspec/changes/later-shared-work` | outline |

S1 stays under `openspec/changes/` until its last task, one run of the full suite, is done. Then `openspec archive s1-first-table` moves it.

## Running it

The rebuild runs **by hand**. Nothing fetches or publishes on a schedule, and none is added without the owner.

| Command (`python -m minetl.runner …`) | Does |
|---|---|
| `check <source>` | one cheap pass that says whether the source still works |
| `run [source...]` | the whole cycle: fetches what is due, decodes, builds the facets, publishes both datasets and says what needs a person; a source that is many files is fetched a time slice at a time, once its listing source is stored; one run at a time; the next run repairs a killed one |
| `run --dry-run`, `run --offline` | what a run would do; decode and build from what is landed, with no fetch and no publish |
| `land <source> --units N` | fetches N pages or files into the store: a test pin, never published |
| `run --accept <source>` | releases the hold on a source (`site`: publishes though many site ids are gone) |
| `run --rehearse [--keep]` | publishes the store into a temporary folder, reads it back and removes it; no token; the store is not changed |
| `status [source...]` | counts by state and a line for each thing that needs a person; `--all` for every source |
| `add <url> --licence <id>` | drafts one source's entry and mapping under `out/work/add/<id>/` and runs `check` on it; for a server, lists its layers until `--layer` names one; kinds: ArcGIS, WFS, OGC API, a CKAN dataset page, a GeoJSON, CSV, GeoPackage, KML, shapefile or geodatabase file. A person reads the suggestions and moves both files into `catalog/` |
| `verify [source]` | reads a published source, or without one the facets, back without a token and checks its bytes |

A rehearsal copies at most 2 GB (cloned files take no disk and do not count); one that a killed run left is removed by the next rehearsal.

By default everything is written under `out/` in the current folder.

The store (`--store`, `MINETL_STORE`: a folder or a `file://` URL) holds the run history (`runs.jsonl`) and the lock
that lets one run at a time work it, so `status` needs only the store, typed from any folder. The work folder
(`--work`, `out/work` under the current folder) holds only what a run can make again: a `run` without `--work` costs a
rebuild of engine state and nothing else.
The public dataset is filled from one store, on the owner's iMac, where the commands are:

```sh
export PATH=$HOME/.local/bin:$HOME/.local/mdbtools-env/bin:$PATH      # mdbtools, for Access databases
base=$HOME/minetl-runs/source
export MINETL_STORE=file://$base/store MINETL_STAGING=$base/staging PYTHONPATH=$base/code/src
export MINETL_RUNTIME=home-imac-01                                    # the report files' host answers only here
cd "$base/code"                                                       # a checkout of main
python=$HOME/minetl-runs/rebuild/.venv/bin/python

HF_TOKEN=$(cat ~/.config/minetl/hf_token) HF_HUB_DISABLE_XET=1 "$python" -m minetl.runner run --work "$base/work"
"$python" -m minetl.runner status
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
