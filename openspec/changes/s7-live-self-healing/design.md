# Design

Words are those of `docs/minetl/rebuild/GLOSSARY.md`. Everything here composes functions that exist; the new code is
one module for the cycle, one publisher backend, and `status`.

## 1. The cycle

```python
# runner/cycle.py
@dataclass(frozen=True)
class Options:
    sources: tuple[str, ...] = ()        # empty: every source in the catalogue
    is_dry_run: bool = False             # print the plan; no request, no write
    is_offline: bool = False             # no fetch and no publish: replay what is landed
    accept: frozenset[str] = frozenset() # sources whose hold a person has released

async def cycle(store: Files, raw: Raw, work: Path, catalog: Path, source_repo: Publisher,
                facets_repo: Publisher, options: Options, *, now, log) -> Report: ...
```

```text
with the work folder's lock (one run at a time; a second start says so and exits 0):
  check free disk against the floor; trim transient files, oldest first; stop cleanly if still under
  repeat:
    due = order(sources due now)                       # fill.order, unchanged
    if nothing is due: break
    for each due source, PARALLEL hosts at once:       # fill.attempt, extended
      fetch   whole listing: land();  collection: land_collection() for one time slice
      decode  its tables (one source at a time)
      publish that source to the source dataset        # one commit a source, or a batch of a collection
      record one run row
    if any source that feeds a facet changed:
      build   statement, site and the facets that read them (engine skips what is unchanged)
      hold?   recompute the holds of section 4
      publish the facets, one commit
    if every source attempted in this pass failed or was held: break    # nothing more this run can do
  print status: counts, and one line for each thing that needs a person
exit 0 when nothing needs a person, 1 when something does, 2 when the run itself could not work
```

A pass in which a collection used its whole time slice leaves it due, so the loop carries on with it; other sources
are not due again until their cadence, so the loop ends when the collections are complete. The run is still a program
started by hand that exits when its work is done.

As built (`runner/cycle.py`):

- A run starts by finishing what an earlier one stored: decode, publish and build the facets for every stored source,
  then the passes. This is what repairs a kill after a fetch was recorded and before it was published.
- A source that failed or was held, and a collection slice that fetched no file, are not tried again in the same
  run, so every run ends. A whole listing cut by the
  time cap is tried again while its resume folder still grows.
- The dataset card and the clearing of published raw files happen once, at the end of the run.
- `--dry-run` is a plan read from the history and the store (no request, no write): each source's state and, where
  known, `watermark first`, `whole fetch`, or a collection's files left and their declared bytes.
- `--offline` still takes the floor, decodes, builds and exits by the same codes.
- `run --pin` is deleted (review of sprint 1, ruling 7): no test and no command used it, and on a real store it
  built facets from a sample. A pin is replayed by the harness.

Changed by the review of sprint 1 (`docs/minetl/rebuild/SPRINTS.md`; tasks E):

- **The store holds the run history and the lock** (`runs.jsonl` and the lock file, in the store's root; neither is
  published). The history is the one file a run cannot make again: without it every stored source is fetched whole.
  The work folder holds only what can be made again and may be deleted at any time. One store has one lock, whatever
  folder a run is typed in. No code looks for a history in a work folder; the lead moves the iMac's file once.
- **The dataset is read once a run.** At the start, `publish` is called once for every stored source. It keeps the
  head and the file list and reads them again only after a commit of its own or a `Stale`. The cycle loads the source
  infos once and hands them to `publish`, `publish_facets` and `card_and_clear`.
- **`land` takes `--units` always.** A whole fetch is `run <source>`, which records it.

**Commands after this step:** `run`, `status`, `check`, `verify`, `probe`, `land` (a test pin), and S8's `add`.
`fill`, `reports`, `publish` and `publish-facets` are deleted as commands; their modules stay as the stages.

## 2. Collections in the cycle

- `attempt` builds a `CollectionAdapter` when the entry's kind is a collection (`landing.collection.collection_of`)
  and calls `land_collection` with a deadline of `SOURCE_CAP`. A slice that ends at the deadline commits what it has
  and records `status="ok"`, `message=CAPPED`, so `next_try` is now.
- A collection is due only when the source named in `options.from` has a complete snapshot; until then `status`
  says `waiting on <source>`. `order` puts a collection after its `from` source in the same pass.
- A collection also waits while its `near` facet is not in the store. On a clean store the cycle therefore builds the
  facets and comes back to the collection in a later pass of the same run; `status` shows `waiting on the facet site`.
- A collection is published after each slice; `publish` splits it into commits by size.
- The entry's selection is `select: {near, has, within_km}`:

  ```yaml
  au_qld_gsq_report_files:
    kind: ckan_files
    options:
      from: au_qld_gsq_reports
      select: {near: site, has: depth_m, within_km: 5}   # absent: every file, in id order
  ```

  `near` names a facet in the store whose points order and bound the selection; `has` names a column a row needs a
  value above zero in.
- Per-file failure counts are kept (`RunRow.failed_units`): a file that failed is asked for after the others. A slice
  that fetched nothing and met a refusal or a timeout is a failed attempt and backs off.

## 3. Publishing

```python
# store/ports.py
class Stale(Exception): ...            # the parent named is no longer the head

class Publisher(Protocol):              # reads are of the commit last returned by head or commit
    repo_id: str                        # the dataset's name, for its card
    def ensure(self) -> None: ...       # create the dataset if absent
    def head(self) -> str | None: ...
    def tree(self) -> Mapping[str, RemoteFile]: ...
    def read(self, path: str) -> bytes: ...
    def open(self, path: str) -> BinaryIO: ...              # by range: a table's footer alone
    def fetch(self, path: str, folder: Path) -> Path: ...   # a copy on disk, never held in memory
    def commit(self, parent: str | None, add: Mapping[str, Path], delete: Sequence[str], message: str) -> str: ...
```

- `HubPublisher` (`runner/hub.py`; `store` may not import `services`) wraps today's `services.hf.HfRepo` without
  changing it (that file is shared with the frozen pipeline). `FilePublisher(folder)` keeps a `HEAD` file that lists
  the tree, and each file's bytes under `objects/<sha256>`; a commit writes objects by temporary name and rename,
  then replaces `HEAD`, so a killed commit shows nothing; a commit whose `parent` is not `HEAD` raises `Stale` and
  changes nothing. Because bytes are stored by hash, a kept folder is not browsable by path.
- The port's `repo_id`, `ensure`, `open` and `fetch` are needed: the card names the dataset, a table is compared by
  its footer alone, and `verify` reads files without holding them in memory.
- `HubPublisher` raises a 401 or 403 as it is: an expired credential is reported as that, not re-planned.
  Unconfirmed: the exception the Hub raises for a stale `parent_commit`; S2 task 1.3 settles it with the owner's OK,
  and until then `HubPublisher` maps any refused commit to `Stale` and re-plans once.
- `publish.publish` and `publish_facets.publish_facets` take a `Publisher`. The two in-memory hubs in
  `test_publish.py` and `test_run.py` are replaced by `FilePublisher` on `tmp_path`.
- `--rehearse` and `--keep` are options of `run`, under the run's lock. A rehearsal publishes what is in the store: it
  fetches, decodes and builds nothing and writes no run history, so no file of the store changes.
- `run --rehearse`: both publishers are `FilePublisher` on a fresh folder under the system temporary directory,
  marked by a file `.minetl-rehearsal`; the run verifies by reading back, prints the result and removes the folder,
  also on failure. A start removes every folder that carries the marker and nothing else, which is safe once
  `--rehearse` is on `run`, under its lock. A cap of 2 GB on the bytes really copied, with a free-disk check before
  each copy; a clone takes no disk and does not count; files are cloned where the file system allows and copied otherwise, never hard-linked, so a
  store file cannot be written through. `--keep` leaves the folder. A rehearsal never clears the store's raw files:
  its copy of them does not last.
- A client built for the Hub refuses to commit when `PYTEST_CURRENT_TEST` is set.

## 4. Holds

A hold is a row of the run history with `status="held"` and a `message` naming the rule; it is recomputed each run,
never stored as state. The last good snapshot, tables and facets stay published.

| Rule | Detected | Released by |
|---|---|---|
| fetch under half the bytes of the last one (built) | `land` | `run --accept <source>` |
| a column a facet mapping reads is missing or has another type | after decode, against the mapping | a catalogue change, or `--accept` once the mapping is fixed |
| more site ids lost than `MAX_GONE` of the published ones (built as `accept_gone`) | before the facets commit | `run --accept site` |

`--accept-drop` and `accept_gone` become the one option `--accept`; `--accept <source>` also makes that source due.

The column hold compares with what the statements in the store were read from: each `statement` file records, in its
metadata (`minetl.columns`), the columns its mapping read and their types. A column the mapping no longer reads holds
nothing. Statements built before this record existed cannot be checked, so the statement step's parameters changed
once: every mapped source's statements are rebuilt, and are protected from then on. A held source is not published to
the source dataset (the card shows its row count as not measured) and keeps its statements; the facets are built and
published from those.

A hold or a failure found after the fetch is a run row of `kind: check` (the fetch keeps its own row, so a held source
is not fetched again before its cadence). It is written when it differs from the last one. The facets stage writes
under the name `site`.

## 5. `status`

```text
$ python -m minetl.runner status
live 131   due 4   waiting 3   failing 9   held 1   not filled 167   no reader 47

held     au_x_example      fetch 41% of the last one's bytes      run --accept au_x_example
failing  pt_lneg_geoportal down since 2026-12-23 (3 tries)         next try 2026-12-24T03:10Z
```

A facet that could not be built is said with the key or column that is wrong and the mapping file to edit; a later stage
that failed, with `check <source>`. One mapping that cannot be read stops only its own source: the others and the
facets are built and published, and the run exits 1 until it is mended.

From the review of sprint 1: a source that is stored and has no run row is `due`, with the reason `stored <date>, no
fetch recorded: fetched whole by the next run`, not `never fetched`. A column hold names the mapping file to edit
before `run --accept`. `check <source>` is offered for a decode failure only; a publish that failed says why and
nothing else. When the store's lock is held, the first line says `a run is working`. A `site` build refused for
memory says how much it needs and how much the machine allows.

One line for each source is printed with `status --all` or `status <source>...`. A held source always has a line; a
failing one has a line after three tries or a day. A person is needed (exit 1) for a hold, for a publisher failing for
a day, and at once for a decode, publish or facets failure that is not the network's. `status` asks the source dataset
for its file list, anonymously; `--offline` does not, and then shows `stored` where it cannot say `live`. The state of a source, first match:

| State | When |
|---|---|
| `not filled` | the entry has `not_filled` (`no dataset`, `terms`, `blocked`) |
| `no reader` | no connector is registered for its kind |
| `held` | its latest run row is a hold |
| `failing` | its latest run rows failed; shows the error class, since when, and the next try |
| `waiting` | a collection whose `from` source is not stored |
| `due` | never fetched, or older than its cadence |
| `live` | stored and published: its snapshot is in the source dataset's tree (read once, cached for the run) |
| `stored` | stored and `redistribute: no`: kept here, only the record of the fetch is public |

`blocked` is typed into an entry only after `probe --compare` showed both clients refused (D175). An entry of kind
`html` or `other` that has no `not_filled` is `no reader`, which is true: nobody has said what is behind the page.

**Catalogue change, mechanical, one script run once and deleted:** every `note` that starts with `no dataset:`,
`terms:` or `blocked:` gains `not_filled: <word>`; the word is removed from the note. Notes that start with `down:`
or `needs a reader:` lose the word and gain nothing. Entries whose dataset is a format with no reader get the real
kind (`geojson`, `kml`, `shp_zip`) in place of `other`, so `status` can say which reader is missing.

## 6. Kill tests

`tests/minetl/rebuild/test_recovery.py`: the cycle runs in a child process on the pinned source and a three-file
collection, with a file transport and `FilePublisher`. The child is sent SIGKILL when a marker file for the named
point appears (the fakes write the marker; no production code knows about the test). The first six points: mid-fetch,
mid-decode, mid-compact, mid-upload, after a source commit, inside a collection batch. After each, a second child
runs to the end; the published tree's file hashes equal those of an unkilled run, and `status` exits 0.
Two more points were added at the close: before the facets commit, and in the run that is repairing a kill. The
engine's state survived SIGKILL at every point. State that cannot be opened is discarded by
the engine, which then reuses published rows by input hash; a test overwrites it.

## 7. What is deliberately left out

No `setup`, no limits file, no alerts, no tuning, no schedule, no memory governor. Decoding and statements are one
source at a time, which bounds their memory to one source. `site` reads every statement (4.20 GB at 2.48 million,
`MEASUREMENTS.md`). One check stands in for a governor: before the `site` step loads anything, the statements' rows
(from the footers) times the measured bytes a row is compared with half the machine's memory; over it, the step
fails as `resource` and the last good facets stay (review of sprint 1, ruling 1). The machine being short of memory
because the frozen pipeline is running beside it ends at the cutover and is not worth more.
