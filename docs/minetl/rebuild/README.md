# minetl rebuild

The rebuild of minetl's data layer, from source to facets, on CocoIndex v1. It is built beside the
current pipeline, which is frozen (D172) and deleted at cutover.

**Status, 2026-12-24:** the source layer is built and being closed; what it does is specified in
`openspec/specs/`, and what is left is in [OPERATING.md](OPERATING.md), "Milestones of layer 1". S7 is built. Both datasets are public:
[`drksci/minetl-source`](https://huggingface.co/datasets/drksci/minetl-source) (95 sources are live) and
[`drksci/minetl-facets`](https://huggingface.co/datasets/drksci/minetl-facets) (`statement` for 22 sources, and the
sites built from them). `run` published its first source on 2026-12-23 ([MEASUREMENTS.md](MEASUREMENTS.md), S7).
Nothing in the live app has changed.

The documentation of the datasets, as data, is generated with each publish of the facets and read with no token at
<https://huggingface.co/datasets/drksci/minetl-facets/resolve/main/docs.json>.

| Read | For |
|---|---|
| [OPERATING.md](OPERATING.md) | **Start here to work on it:** how the work is run, the state of each step, what is held for the owner, the iMac. |
| [PLAN.md](PLAN.md) | The design: goals, components, steps, and every table the owner asked for. Start at sections 1 to 6. |
| [EXAMPLE.md](EXAMPLE.md) | One record and one report followed from source to published facet: YAML, paths, SQL, commands, cards. |
| [GLOSSARY.md](GLOSSARY.md) | The vocabulary. |
| [NAMING.md](NAMING.md) | Rules for names, the layout of both datasets, ids and hashes, records, conformance vectors. |
| [adr/](adr/) | One record per significant choice. 0001 to 0008 are accepted as D173; 0009 (which supersedes 0001) and 0010 by the architect. |
| [CUTOVER.md](CUTOVER.md) | One page: what the app reads, what replaces each table, the proof, the switch, the way back. |
| [PARITY.md](PARITY.md) | What the rebuild must match before cutover: everything the current pipeline does, where the rebuild stands on each, and the gaps in build order. |
| [NOTES.md](NOTES.md) | Friction notes from the build: one line each, deleted when resolved. |
| `openspec/` (repository root) | The work, as OpenSpec changes, one for each piece of work: `openspec list` names them. |
| [SPRINTS.md](SPRINTS.md) | The earlier sprint plan. On hold: see its first lines. |
| [MEASUREMENTS.md](MEASUREMENTS.md) | Every measured number, with the machine and the command. |

## Steps

The state of each step is the ladder in [OPERATING.md](OPERATING.md), and nowhere else.

## Kinds of source

Whether a kind of source works is said by `tests/minetl/rebuild/test_adapter_kinds.py`, which fails when a registered
kind is neither run by the adapter contract suite nor listed with a reason, or when this table differs from its data.

<!-- kinds: from test_adapter_kinds.py -->
| Kind | Run by the adapter contract suite |
|---|---|
| `arcgis` | yes, on a pin of `au_qld_gauges_closed` |
| `arcgis_image` | yes, on a pin of `au_qld_dem_latest` |
| `arcgis_image_windows` | yes, on a GeoTIFF drawn by the test for an item of a stored listing it writes; no pin: its listing is another source's stored tables, which a pin does not hold |
| `ckan` | yes, on a pin of `au_qld_data_portal_mines` |
| `ckan_files` | yes, on a Word file named by a stored listing the test writes; no pin: its listing is another source's stored tables, which a pin does not hold |
| `cog_grid` | yes, on a list of cells written by the test; no pin: the list of the one grid catalogued makes a pin over 1 MB, and its entry waits for `tile_list` |
| `cog_grid_files` | yes, on a GeoTIFF named by a stored listing the test writes; no pin: its listing is another source's stored tables, which a pin does not hold |
| `file` | yes, on a pin of `ca_qc_orphaned_mines` |
| `kml_link_files` | yes, on a KMZ named by a stored listing the test writes; no pin: its listing is another source's stored tables, which a pin does not hold |
| `kml_links` | yes, on a document written by the test; no pin: the documents of the one source of this kind make a pin of about 1 MB |
| `ogc_api` | yes, on a pin of `se_sgu_oppnadata` |
| `stac` | yes, on a pin of `xx_overture_places` |
| `wfs` | yes, on a pin of `lv_lvgmc_website` |
| `wms` | yes, on a pin of `ca_bc_mineral_tenures_wms` |
| `wmts` | yes, on a pin of `gb_mra_coal_mine_entry` |
<!-- /kinds -->

## Running it

The rebuild runs **by hand**. Nothing fetches or publishes on a schedule, and none is added without the owner.

| Command (`python -m minetl.runner …`) | Does |
|---|---|
| `check <source>` | one cheap pass that says whether the source still works; `--record <folder>` also writes its answers as the pin the kind is tested on |
| `run [source...]` | the whole cycle: fetches what is due, decodes, builds the facets, publishes both datasets and says what needs a person; a source that is many files is fetched a time slice at a time, once its listing source is stored; one run at a time; the next run repairs a killed one |
| `run --dry-run`, `run --offline` | what a run would do; decode and build from what is landed, with no fetch and no publish |
| `run --no-publish` | fetches what is due, stores and decodes it, and stops: no facet is built, neither dataset is read or changed, and no token is needed. The next `run` builds and publishes what is stored. A collection that is ordered by a facet uses the last one built, or waits when there is none |
| `land <source> --units N` | fetches N pages into the store as a sample that is never published; of a collection, the first N files listed, less those held, which the next `run` publishes |
| `run --accept <source>` | releases the hold on a source (`site`: publishes though many site ids are gone) |
| `run --rehearse [--keep]` | publishes the store into a temporary folder, reads it back and removes it; no token; the store is not changed |
| `status [source...]` | counts by state and a line for each thing that needs a person; `--all` for every source |
| `errata [--file <csv>]` | what would become of each erratum of the list in use, or of a local copy; writes nothing |
| `errata draft <source> <table> <key column> <key> <column> --reason … --author …` | prints a row for that cell with the publisher's value filled in |
| `add <url> --licence <id>` | drafts one source's entry and mapping under `out/work/add/<id>/` and runs `check` on it; for a server, lists its layers until `--layer` names one; kinds: ArcGIS, WFS, OGC API, a CKAN dataset page, a GeoJSON, CSV, GeoPackage, KML, shapefile or geodatabase file. A person reads the suggestions and moves both files into `catalog/` |
| `verify [source]` | reads a published source, or without one the facets, back without a token and checks its bytes |

A rehearsal copies at most 2 GB (cloned files take no disk and do not count); one that a killed run left is removed by the next rehearsal.

By default everything is written under `out/` in the current folder.

The store (`--store`, `MINETL_STORE`: a folder or a `file://` URL) holds the run history (`runs.jsonl`) and the lock
that lets one run at a time work it, so `status` needs only the store, typed from any folder. The work folder
(`--work`, `out/work` under the current folder) holds only what a run can make again. A fetch that was stopped or killed
goes on from `fetch/<source>` in it, asking only for the pages and files that it had not finished. Without that folder a
run rebuilds engine state and asks for an unfinished fetch again from its start.

Three limits of fetching, with their reasons in [ADR 0009](adr/0009-fetching-inside-cocoindex.md): a table that took
several runs to fetch can mix two versions of the publisher's data until its next fetch; an engine state damaged on disk
between two runs ends one run, at most two, before it is discarded; and an unfinished fetch that is killed twice in a row
with nothing finished in between starts again. A stored body that is damaged fails the run that reads it, by name, and
the next fetch puts it back.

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

## Writing an erratum

An erratum says what is wrong with one record of a publisher. The list is `errata/errata.csv` in `drksci/minetl-facets`; its
columns and operations are in [NAMING.md](NAMING.md) sections 6 and 7. Nothing in this repository changes, and the next
`run` reads it.

The steps are run on the iMac, where the stored tables are, after the `export` lines and `cd` of
"[Running it](#running-it)":

```sh
mkdir -p ~/errata && list=~/errata/errata/errata.csv
export HF_TOKEN=$(cat ~/.config/minetl/hf_token) HF_HUB_DISABLE_XET=1
hf=$HOME/minetl-runs/rebuild/.venv/bin/hf
"$hf" download drksci/minetl-facets errata/errata.csv --repo-type dataset --local-dir ~/errata      # 1. get the list

"$python" -m minetl.runner errata draft au_x_mines data site_no 12 depth \
  --reason "…" --author "…" --value 20.15 > ~/errata/new.csv                                     # 2. draft a row
tail -n +2 ~/errata/new.csv >> "$list"                                                           #    without its header
"$python" -m minetl.runner errata --file "$list"                                                 # 3. exits 0 when all is well
"$hf" upload drksci/minetl-facets "$list" errata/errata.csv --repo-type dataset \
  --commit-message "errata: depth of au_x_mines 12"                                              # 4. commit it
```

- With `--value` the row is a `replace`: use it only when the evidence gives the right value. Without it the row is a
  `note`, which changes nothing. For another operation, change `op` by hand ([NAMING.md](NAMING.md) section 7).
- Step 3 says `applied` or `recorded` for each good row and exits 1 for any other state.
- An upload replaces the whole file, so get the list again if someone else may have changed it. `--create-pr` on step 4
  opens a pull request instead.
- The list is public. Write the reason in your own words, and never say or imply that a site is open, safe or accessible.
- To withdraw an erratum, delete its row; its id is not used again.

A list with one bad row is refused whole: `run` and `status` say why, and the last good list stays in use. After three
failed runs the next ones wait before they ask again, and a list less than half the size of the last is held. Once the list
is right, `run --accept xx_minetl_errata` asks for it at once and takes it.

## Rules for anyone working here

- Every implementing pull request updates the spec it implements and these documents, in the same pull
  request (`openspec/config.yaml`).
- `openspec validate --all --strict` passes before a pull request is opened. The CLI is installed on the
  iMac under `~/minetl-runs/tools`; nothing is installed on the laptop.
- A claim about a library is either verified against its documentation or marked unconfirmed with the test
  that settles it (PLAN.md section 10).
- Names follow GLOSSARY.md and NAMING.md. A new word needs a reason and an entry.
