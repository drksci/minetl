# Design

## Context

Today `landing` lists and fetches in plain Python, and CocoIndex starts at the stored bytes. This document moves
listing and fetching into CocoIndex components and leaves the permanent store as it is.

**How claims are marked.** A claim about CocoIndex carries a reference from the table. "Not documented" means neither
the skill nor the pages say it; each has an experiment in section 11. Pages were read on 2026-12-24. The names used here
(`component_selector`, `RateLimiter`, `timeout`, `use_mount`, `exception_handler`, `declare_file`) were also found in the
source of 1.4.0, the version locked in `uv.lock`. Nothing was run.

| Ref | Page |
|---|---|
| [skill] | `.claude/skills/cocoindex/SKILL.md` |
| [api] | `.claude/skills/cocoindex/references/api_reference.md` |
| [source] | <https://cocoindex.io/blogs/custom-source/> |
| [component] | <https://cocoindex.io/docs/programming_guide/processing_component/> |
| [target] | <https://cocoindex.io/docs/programming_guide/target_state/> |
| [function] | <https://cocoindex.io/docs/programming_guide/function/> |
| [app] | <https://cocoindex.io/docs/programming_guide/app/> |
| [memo] | <https://cocoindex.io/docs/advanced_topics/memoization_keys/> |
| [errors] | <https://cocoindex.io/docs/advanced_topics/exception_handlers/> |
| [concurrency] | <https://cocoindex.io/docs/advanced_topics/concurrency_control/> |
| [timeouts] | <https://cocoindex.io/docs/advanced_topics/timeouts/> |
| [rate] | <https://cocoindex.io/docs/common_resources/rate_limiting/> |
| [connector] | <https://cocoindex.io/docs/advanced_topics/custom_target_connector/> |
| [live] | <https://cocoindex.io/docs/advanced_topics/live_component/> |
| [envs] | <https://cocoindex.io/docs/advanced_topics/multiple_environments/> |
| [localfs] | <https://cocoindex.io/docs/connectors/localfs/> |
| [discord] | <https://cocoindex.io/docs/connectors/discord/> |

## Goals / Non-Goals

**Goals:** one contract for every kind; fetching in memoised components; no stored body ever deleted by the engine; the
memory limit met; a storage setting for each entry; no published byte changed for existing entries.

**Non-Goals:** the layers above the source tables; live mode (a run exits); a schedule; parallel requests to one host;
rasters (`arcgis_image`, `cog_grid`), which have windows and no rows; `completion`; any request to a publisher in a test.

## 1. The shape

A v1 custom source is a listing function, a fetch function, and one component per item. The version is an ordinary
argument of the memoised component [source].

**Our data does not all fit "list, then fetch each".** The next page of a paged service is known only from the page
before it. ArcGIS moves on by the number of features returned, WFS the same, CKAN by the last id, and OGC API by a link
in the body. A list of pages made up front would be a guess.

CocoIndex has a call for this. `use_mount()` runs a child component and returns its value once the child has committed
its target states [component]. So a page is a memoised component that **returns the next page**, and the parent loops.
Files of a collection are independent, so they use `mount_each()`.

| | Paged service (`arcgis`, `wfs`, `ogc_api`, `ckan`) | Single file (`file`) | Many files (`ckan_files`) |
|---|---|---|---|
| Listing | the first page of each table | one unit | the files, from the stored tables of the listing source |
| Item | a page | the file | a file |
| Item key | `(table, part, position)`, as in today's unit id | the same | the file's id |
| Version | the table's change marker, see below | ETag or hash of the body | the listing's marker (size, modified time) |
| Mounted by | `use_mount`, one after another | `use_mount` | `mount_each`, a batch at a time |
| One failure | stops the source | stops the source | is that file's own |

The last row is one property of a kind, `is_whole`: a table is of use only if all its pages arrived, and a collection is
worth having in part. `use_mount` passes a child's error to the parent; `mount_each` does not [component].

```python
# engine/fetch.py: the only new file that imports cocoindex
KIND = coco.ContextKey[Fetcher]("minetl_fetcher")        # kind, HTTP client, body folder; no change detection
RECORDS = coco.ContextKey[Path]("minetl_fetch_records")

@coco.fn(memo=True, logic_tracking="self", version=1)
async def _unit(unit: Unit, records: localfs.DirTarget) -> Unit | None:
    got = await coco.use_context(KIND).fetch(unit)        # plain Python: request, body to a file, hash
    records.declare_file(filename=record_name(unit), content=got.record_json(), create_parent_dirs=True)
    return got.next                                       # None: the table is done

@coco.fn
async def _source() -> None:
    fetcher = coco.use_context(KIND)
    records = await localfs.mount_dir_target(RECORDS)
    units = await fetcher.units()                         # raises: nothing below is reconciled
    if not fetcher.is_whole:                              # a collection: `units` is this batch of files
        await coco.mount_each(_unit, ((u.path, u) for u in units), records)
        return
    for unit in units:
        while unit is not None:
            unit = await coco.use_mount(coco.component_subpath(*unit.path), _unit, unit, records)
```

**A collection goes batch by batch.** Our code picks the next files that the store does not have, up to 256 MB, updates,
commits, and picks again. The records of the batch before are no longer mounted, so CocoIndex removes them. They have
done their work: the store now says what it holds. A batch killed before its commit is picked again and its finished
files are hits.

**The version.** `Unit` defines `__coco_memo_key__` [memo] as its path, its request and its version.

- *Strong marker* (an edit date, a content hash): the marker and the request hash of today. A layer that did not change
  is not fetched again, even when another layer of the same source did. Today the whole source is fetched.
- *Weak marker* (a row count, nothing): the version also holds the time of the last whole fetch, from the run history.
  It stays the same while a killed fetch is repeated, so pages already received are memo hits, and it changes once the
  fetch is whole, so the next due run asks again. It also changes when the first page of an unfinished
  fetch is older than 12 hours, the age at which today's page cache drops a page. The documentation says the memo is only as good as the version and to
  leave it off without one [source]; this keeps it on for resuming only.
- *Older than 30 days*: treated as weak, as today.
- *A file of a collection*: its marker alone. The address is left out of the key, so a newly signed URL fetches nothing.
  CocoIndex's Discord source does the same [discord].

**A code change must not fetch from publishers again.** By default a function's source code is part of its memo, and
after an edit "the next run fetches every ticket once" [source]. With `version=` the integer replaces the source code,
and `logic_tracking="self"` ignores the functions it calls [function]. `_unit` sets both. What does change the requests
is already in the request hash (`REQUESTS` in a kind's module).

**What becomes of today's parts:**

| Today | Becomes |
|---|---|
| `FetchUnit`, unit ids | `Unit`; the ids do not change |
| `Snapshot`, packs, `Raw.commit` | unchanged |
| the change marker | the version in the memo key; the rule "do not even list" stays, below |
| the listing thread, its queue and the hand-over in `ConnectorAdapter.units` | deleted: the loop above |
| `PageCache` and the `resume` folder, in the rebuild | deleted: the memo of each page. The frozen pipeline uses `DirPageCache` until the cutover |
| page halving, in each paged kind | the shared base |
| `land` | split: listing and fetching are components; what comes after (status of each unit, the drop hold, the snapshot) stays plain Python and keeps its name |
| `land_collection` | the choice of the next batch and the commit; fetching is `_unit` |
| `Recording`, `Needed`, `Replay` | kept, for the requests a decode needs again (`aux`). They no longer hold page bodies |
| HTTP client, pauses, back-off, access ladder, browser session | unchanged, called inside `_unit` |

**The store stays the memory (ADR 0002).** Before the update, the rule of today is asked first: if the last whole fetch
saw the same strong marker and asked for the same thing, nothing is listed or fetched. That rule reads the store and the
run history, so deleting the work folder still costs no fetch. The memo is an addition to it: it resumes a fetch, and it
skips the unchanged layers of a changed source. It is never the only evidence that something is stored.

## 2. Deletion

CocoIndex removes the target states of a component that is no longer mounted [component], and only target states: things
the program declared. The question is what we declare.

| Way | Supported as documented? | Verdict |
|---|---|---|
| **a. Declare a small record of each unit in the work folder. The body is written by the fetch function, and the permanent store by our commit after the update** | Yes. `localfs` files are a built-in target [localfs]. For writing data out without tracking, the page on connectors advises "a regular function with memoization instead" [connector]. On a memo hit the body of the function does not run and its declared states are carried over [function] | **Recommended** |
| b. A target connector of our own that never deletes | Yes. `reconcile()` gets `NON_EXISTENCE` for a state no longer declared, and we choose the action [connector]. "Abandon", where contents are left alone, is an existing idea for user-managed containers [target] | Works. More code of ours, and it would have to rebuild packs and snapshots |
| c. Mount the union of the stored listing and the new one | Yes, by the ordinary rules: a mounted component with an unchanged key is a hit | Not needed with a. The listing would only ever grow |
| d. A failed or partial listing does not reconcile | Yes for an error: target states are written, and sub-paths cleaned up, only after processing completes [component] [errors]. CocoIndex's own Discord source relies on it: on lost access the run fails "and its outputs are kept" [discord] | Used with a. A listing that knows it is partial must raise |
| e. `component_selector`: run only named components; every other is "not treated as gone" [app] | Yes | Not needed with a. It is the documented answer to partial runs, and ADR 0001 missed it |

**With a, deletion is right instead of harmful.** The record folder is the list of units the source has now. When a layer
shrinks from ten pages to eight, CocoIndex removes two records, and the next snapshot lists eight. The two old bodies
stay in `raw/`, named by the earlier snapshot. Nothing CocoIndex tracks is in the permanent store.

**Why the body is not itself a declared file.** `declare_file` takes the whole content as bytes [localfs], and CocoIndex
holds declared states until the component commits [connector]. A body can be up to 2 GB, and the landing spec requires it
to be hashed while it is streamed.

**The cost of a.** The documentation describes processing as free of side effects [component]. Ours writes a file. It is
safe because the file is named by its SHA-256, takes its name only when whole, and is in a folder that can be deleted: a
second write gives the same file.

```
work/fetch/<source>/state/     CocoIndex's state
work/fetch/<source>/files/     one record a unit: declared target states
work/fetch/<source>/bodies/    bodies waiting for the commit, by hash; emptied by it
```

The three are discarded together, never one alone. Before an update one check runs: each record names a body that is
waiting or in the store. If not, the folder is discarded and the source is fetched. Without it, a memo hit could stand
for a body that no longer exists.

## 3. Failure and partial runs

| What happens | In CocoIndex | In our design |
|---|---|---|
| One page fails | `use_mount` passes the error to the parent [component]. No memo entry is written for a call that raised [function] | The source fails. No snapshot. The next run repeats the loop: pages already received are hits, and the failed one is asked for again |
| One file of a collection fails | Logged, and the others go on [component]. A handler gets the original exception [errors] | The handler records the file and its class. The batch is committed without it. A later run asks again |
| A host keeps refusing | Nothing built in | The handler counts as today (3 refusals, 5 transient failures in a row). After that `_unit` raises before any request |
| The listing fails | Processing failed, so nothing is written or cleaned up [errors] | No snapshot. The records stay |
| The process is killed | State is transactional and recovery is automatic at the next update [errors]. After a stop, "the next update resumes where this one left off" [timeouts] | As for a failed page. That a finished child is a hit when its parent never finished is implied and not stated: experiment X1 |
| The 45 minute cap | `coco.timeout()` is cooperative: an `await` of our own is not interrupted, and finished components stay finished [timeouts] | `coco.timeout()` around the update, and `asyncio.timeout()` around the wait for a request inside `_unit`, so a hanging server is left at the cap |
| Killed after the update, before the commit | Every page is a hit | The commit is made with no request |

**Error classes and the run history do not change.** `_unit` notes the exception in the context and raises it again, as
the engine's decode step does today. `classify()` gives the class and `fill` writes the run row. What `app.update()`
itself raises when the main function fails is not documented (X4), so nothing depends on it.

## 4. Rate limits, concurrency and memory

**ADR 0001 is out of date here.** CocoIndex has a `RateLimiter`, a token bucket; one instance is one budget [rate]. One
instance for each host would be a per-host limit.

It does not replace our client's pause. The client waits from the *end* of the last answer, applies the pause to each
retry, honours `Retry-After`, and holds one request at a time to a host. `RateLimiter` spaces the *start* of calls, and a
request made on a retry has to take its own token [function]. Two limiters on one request would be two places to look.
**Ours stays**, and this is a named exception for the owner to agree to.

**Retry.** ADR 0001 still holds. The documented retry is `RetryWithSmallerBatch`, for batched functions [function], and
helpers inside CocoIndex's own operations [timeouts]. No general retry for a fetch function is documented.

| Limit | Expressed by |
|---|---|
| One request at a time to a host, with its pause | our client; one source at a time for each host in `fill`, as today |
| One unit at a time in a source | `max_inflight_components=1` in the source's app. A parent lends its slot to a child, so a limit of 1 does not lock up [concurrency] |
| Hosts asked at once | `fill`'s limit, as today: `max_inflight_components` is per app [concurrency] |
| One body in memory | below |

**One app and one environment for each source.** A source that is not due is then not opened, and nothing of it can be
treated as gone. Separate databases are the documented way to isolate tenants [envs]. That several environments may
update at the same time in one process is not stated: X3. One app for all sources with `component_selector` was
considered. It would make the publishing of each source as soon as it is ready, and the cap for each source, harder, for
no gain today.

**Memory.** Four hosts at once cost about 40% more memory at ten times the sources; one at a time costs 14%
(`MEASUREMENTS.md`). Each open fetch holds page bodies, the copies `Recording` keeps, and the parsed JSON of a page. The
design:

1. A body goes to a file as it arrives (`get(..., to=path)`, which the client has).
2. Reading a page, to check it and find the next one, is done by one source at a time in the whole process, under one
   lock. Waiting for a publisher never holds the lock.

So four hosts are still asked at once, and one page is in memory. **This is expected to meet the limit and has not been
measured.** X5 measures it before anything is built on it. If it fails, `PARALLEL` becomes the largest number that
passes, and one is already known to.

## 5. One source framework for all kinds

Owner: "structured and generic and standardised for all connectors other than their own datasource relative nuances".

CocoIndex gives no base for this: "There is no connector interface to implement" [source]. So the standard is ours, and
it imports no CocoIndex.

**What a kind writes** (`connectors/kind.py`):

```python
@dataclass(frozen=True)
class Unit:
    table: str                          # the publisher's name for the table
    key: str                            # what it is within the table; a page: its position
    ask: Ask                            # address, parameters, other official addresses
    media_type: str
    part: str = Part.ROWS
    version: str | None = None          # of this unit; None: the table's
    size_bytes: int | None = None       # as the listing declares it

@dataclass(frozen=True)
class Fetched:
    bodies: tuple[Path, ...]            # as served; none: the server has nothing here
    next: Unit | None = None

class Kind(ABC):                        # one subclass for each protocol
    Options: ClassVar[type[Options]]
    traits: ClassVar[Traits] = Traits()
    is_whole: ClassVar[bool] = True     # all units or no snapshot

    def __init__(self, spec: ConnectorSpec, options: Any) -> None: ...

    @abstractmethod
    def units(self, get: Get) -> Iterable[Unit]: ...
    @abstractmethod
    def parse(self, bodies: Iterable[Body]) -> Mapping[str, pa.Table]: ...

    # has a default; override only for a nuance of the protocol
    def mark(self, get: Get) -> Mapping[str, Probe]: ...       # table -> change marker; default: none, so weak
    def fetch(self, unit: Unit, get: Get) -> Fetched: ...      # default: one GET of `unit.ask`, kept as served

class Paged(Kind):                      # paging and halving, once
    @abstractmethod
    def after(self, unit: Unit, body: Path) -> Unit | None: ...  # checks the page, names the next
    def smaller(self, unit: Unit) -> Unit | None: ...            # after a transient failure; None: give up
```

`Get` is the shared client behind one call: `get(ask, to=None)`.

**One rule makes a kind safe in a memoised component: it keeps nothing on itself between two calls.** On a hit `fetch`
does not run, so anything it would have remembered is lost. What the next request needs goes in `next`. Today
`arcgis` and `wfs` remember a halved page size and a replaced sort order on the object. Both become parameters of the
next `Ask`.

**What the base owns, once for all kinds:**

| Part | Where |
|---|---|
| options and their validation, finding a kind by name | `connectors/registry.py`, as today |
| versions, unit ids, the next page, halving | `connectors/kind.py` |
| the component, memo, records | `engine/fetch.py` |
| requests, pauses, ladder, browser | `services/http.py`, `landing/transport.py` |
| storing, snapshot, drop hold, quarantine | `landing/` |
| `check` and error classes | `landing/check.py`: `mark`, the first unit, `parse`. It runs without the engine |
| state and health | `runner/status.py`, from the run history |
| storage mode | the base; a kind never sees it |

**The smallest new kind.** A server that publishes a JSON index of CSV files:

```python
class IndexOptions(Options):
    list_key: str = "files"

@connector("json_index")
class JsonIndex(Kind):
    Options = IndexOptions

    def units(self, get: Get) -> Iterable[Unit]:
        for f in json.loads(get(Ask(self.spec.url)).body)[self.options.list_key]:
            yield Unit(table=f["name"], key="0", ask=Ask(f["url"]), media_type="text/csv", version=f["modified"])

    def parse(self, bodies: Iterable[Body]) -> Mapping[str, pa.Table]:
        return {b.unit.table: csv_table(b) for b in bodies}
```

It has resume, versions, retries, the ladder, `check`, quarantine, storage modes, state and the contract suite, and wrote
none of them.

**What each kind shrinks to:**

| Kind | Lines today | It keeps | It loses to the base |
|---|---|---|---|
| `file` | 279 | reading each format; `mark` by conditional request | the held document, spooling, state |
| `ogc_api` | 160 | `units`, `after` (the next link), `parse` | the page loop, cache calls |
| `ckan` | 336 | `units`, `after` (last id), `mark`, the field mapping | the page loop, cache calls |
| `wfs` | 335 | capabilities, `after`, `smaller` (its rule for a 500 on the first page), `parse` | the page loop, halving, cache calls, remembered size |
| `arcgis` | 486 | the four ways to page, `mark`, and its own `fetch` for geometry windows, which are split when they fail | halving, the prefixed cache, remembered size and order |
| `ckan_files` | in `runner/report_files.py` | `units` from the stored tables, `parse`; `is_whole = False` | seven stub methods of a page protocol it does not have |
| `arcgis_image`, `cog_grid` | 251, 230 | unchanged | out of scope |

The size after is not estimated.

**The frozen pipeline** calls `pages()`, `decode()` and `cache` on these classes. The base answers the first two with a
loop over `units` and `fetch`, and takes a `cache`, until the cutover. Its tests must pass unchanged. That is a second
way in, kept only because the live site reads through it, and it is deleted at the cutover.

## 6. Storage is a setting of the entry

Owner: "it's optional how we use them and configure the sources (might just be a pass-through without persistence".

```yaml
au_qld_minocc:
  url: https://...
  storage: keep          # keep (the default) | reference | pass_through
```

`contracts.Storage` has `keep`, `reference` and `never`, and nothing reads it. Two changes to the first design:

- PLAN.md section 1b makes the mode a property of each resource. The owner makes it a property of the entry.
- `never` ("nothing", for licence or privacy) becomes `pass_through`. Both store nothing; the owner's word also says what
  the source is for. No file was ever written with the old value, so there is no alias (D174). `vectors/enums.json`
  changes with it, because the design changed.

| | `keep` | `reference` | `pass_through` |
|---|---|---|---|
| Fetched by `run` | listing and units | listing only | nothing |
| Declared target state | a record for each unit, in the work folder | the same, with address, marker and declared size, and no hash | none |
| Memoised | each unit, by version | nothing: a record costs no request | nothing in the source; the component that reads it may be |
| Permanent store | bodies, snapshot, tables | snapshot, and one table `listing` | nothing |
| Published | as today | the listing | no data. Its catalogue entry is still described |
| `check` | yes | yes | yes |

**`reference`.** The units are named by address and never fetched. A snapshot unit has the new status `listed`, its
address and marker, and no hash; its snapshot id is made from the markers. For a paged service the listing is the
address of each layer. PLAN.md also kept extracted rows in this mode. The owner's wording does not, so this does not.

**`pass_through`.** Downstream code calls one function whatever the mode:

```python
async def tables(source: str) -> Mapping[str, pa.Table]
#   keep:         the stored tables
#   reference:    the listing, as one table
#   pass_through: list, fetch into a temporary folder, parse, remove the folder

@coco.fn(memo=True, version=1)
async def consumer(ref: SourceRef, target: localfs.DirTarget) -> None:   # ref: source id and version
    found = await tables(ref.source)
    target.declare_file(filename=f"{ref.source}.json", content=summarise(found))
```

- The consumer does not know which mode it reads. The post says the same of a custom source: a transformation does not
  know where its input came from [source].
- `tables` is not memoised, on purpose. A memo entry stores the return value [component], so a memo here would write the
  publisher's data to CocoIndex's database. That is persistence.
- The consumer may be memoised on the source's version. While it is unchanged the body does not run and nothing is
  fetched [source]. With a weak marker the consumer is not memoised, and each run fetches.
- What the consumer declares is its own output, kept under its own rules. Whether that may be published when the source
  may not is a question for the owner in each case.
- A source too large for memory cannot be read this way: `tables` returns whole tables.

No consumer is built here, because the layers above are not approved. A test has a fake one.

A change of mode never deletes what is published (PLAN.md section 1b).

## 7. What is lost and gained

| Gained | Lost, or a new cost |
|---|---|
| Resume of a page or file by the framework, with no cache of our own | CocoIndex state for each source, on disk until trimmed |
| An unchanged layer of a changed source is not fetched | Fetching stops working if CocoIndex does. Kinds and `check` do not |
| A killed run that had fetched everything commits with no request | Four behaviours rest on experiments |
| One page in memory, expected | An upgrade of CocoIndex can change fetching |
| One way to write a kind | Every paged kind is edited, and the live pipeline shares them |

**Tests whose promise does not change** (only the calls that build them may):

- `harness/adapter_contract.py`, all six promises, and `test_adapter_kinds.py`
- `test_adapter_*.py`, `test_table_columns.py`, `test_quarantine.py`, `test_browser_step.py`, `test_large_bodies.py`
- `test_unchanged.py`: the marker rule still comes first
- `test_landing.py`: packs, drop hold, error classes
- `test_fill.py`: order, back-off, the cap, a killed batch asks for that batch only
- `test_cycle.py::test_a_lost_work_folder_costs_no_fetch_and_no_commit`

**Tests that change, and why:**

| Test | Change |
|---|---|
| `test_cycle.py::test_fetching_memory_does_not_grow_with_the_number_of_sources` | the expected-failure mark goes |
| `test_cycle.py`, the test of `trim` | the folder `resume` is now `fetch` |
| `test_adapter_kinds.py`, the reason for `ckan_files` | it is run by the suite, with a collection's rules |
| `test_contracts.py` with `enums.json` | `never` becomes `pass_through`; `listed` is added |
| fakes that ignore `to=` | they write the body to the file they are given. Test support, no promise |

**`check`** keeps its result and its cost. **The store layout and published files** do not change for `keep`; task 5.4
proves it byte for byte. **Size:** about 20 source files (2 new), about 12 test files, 6 documents.

## 8. `source-coverage`: nothing is built twice

`source-coverage` builds new kinds and a standard contract in today's plain landing. On 2026-12-24 its branch held no
commit, so what follows is what it must meet, not a comparison.

Its kinds carry over **unchanged** if the contract has these five properties:

1. A kind gives three things: list, fetch one, parse. `mark` is optional.
2. A unit is plain, frozen data, with a stable key and a version.
3. `fetch` returns the bodies *and* the next unit. A kind has no page loop.
4. A kind keeps nothing on itself between calls.
5. A kind does not import CocoIndex, does not write to the store, and does not read `storage`.

The driver is what differs. In the plain landing it is a `for` loop over the units. Here it is the loop of section 1.
Both call the same `Kind`, and the contract suite tests the kind through either. **So the contract has one owner:**
whichever change merges first adds `connectors/kind.py`, and the other uses it. If `source-coverage` has settled on other
names, this design takes them; the five properties are what matters.

## 9. Alternatives considered

- **The whole source as one component.** The least change: today's generator, inside one memoised function. A killed
  fetch would start again, or our page cache would stay. Rejected.
- **Pages listed up front from the row count.** Lets `mount_each` be used for pages. Wrong for OGC API, and for a server
  that returns fewer rows than asked, and it changes the stored bodies. Rejected.
- **Freshness by memo state** (`__coco_memo_state__`), which can ask a server whether an item changed [memo]. That is a
  request for each unit. Our markers are for each table. Rejected.
- **Live components and `auto_refresh`** [live]. For an app that stays running. A run exits. Not used.

## 10. Reasons to keep fetching outside CocoIndex

For the owner, what is left of ADR 0001 after reading the documentation.

| ADR 0001 says | Now |
|---|---|
| No retry API | **Holds** for a fetch function. It is not a reason by itself: our client retries inside the function |
| No per-host rate limit | **Does not hold.** `RateLimiter`, one instance for each host [rate]. We would keep our own pause anyway |
| Deletes the target states of components no longer mounted | **True, and avoidable.** It deletes only what was declared. A failed run deletes nothing, and a partial run has `component_selector` [app] |
| A custom source needs a memo-state protocol for each kind of marker | **Does not hold.** The version is an argument [source] |
| Retry, politeness and the ladder in one place | **Holds either way** |
| Leaving CocoIndex later does not touch fetching | **Holds in part.** The kinds and the client stay plain Python; the driver would be written again, about the size of today's loop |

What still speaks for staying outside:

1. **It works.** Layer 1 is nearly closed on the present code, and its tests pass.
2. **The gain is modest.** Resume, unchanged tables and retries exist today. The new gains are an unchanged layer in a
   changed source, and less code of our own. The memory fix (section 4) could be made in the present code as well.
3. **The store must stay the memory.** ADR 0002 and the test of a lost work folder need our own marker rule whatever
   CocoIndex remembers. There are then two answers to "is this unchanged", and section 1 has to rank them.
4. **Fetching is mostly side effects,** and CocoIndex describes processing as free of them [component]. Our use is
   allowed by the advice in [connector], and it is at the edge of what the framework is for.
5. **Risk for the live site.** The paged kinds are shared with the frozen pipeline.

What speaks for moving: it is the owner's intent; one engine drives a source from its address to its table; the resume
code goes; and a new kind is the same few lines either way.

## 11. Not documented: experiments

Each is a test of a few lines with a fake kind, in a temporary folder, with no network. Group 1 of the tasks runs them
before anything is built.

| | Question | What the pages say | Experiment | If it fails |
|---|---|---|---|---|
| X1 | After `kill -9` in page 4, are pages 1 to 3 memo hits, although their parent never finished? | implied by [timeouts] and [component]; not stated for a parent that never completed | a child process of 5 chained pages kills itself in page 4; run again and count fetches. Expect 2 | keep our page cache inside `_unit` |
| X2 | A main function that raises after mounting 2 of last run's 5 children: are the records of the other 3 kept? | implied by [errors] and [discord]; not stated for sub-paths | run with 5, then raise after 2; list the record folder. Expect 5 | list before `app.update()`, and do not call it when the listing fails |
| X3 | May two environments update at the same time on one event loop, and what happens when the task that awaits an update is cancelled during a request? | [envs] shows separate environments, not simultaneous updates. Cancelling the awaiting task is not covered | two apps whose fetches wait for each other; then cancel one, reopen its environment and update again. Expect both to finish, and the second to resume | one app for all sources; `coco.timeout()` only, with no cancelling |
| X4 | What does `app.update()` raise when the main function fails? | [errors] gives the original exception for `use_mount` and handlers, not for the app | raise our `RefusedError` in the main function and catch it outside | nothing: the class is noted in the context |
| X5 | Is the memory limit met with bodies on disk and one page read at a time? | not a question for the documentation | the existing slow test, on a prototype of `_unit`; also the resident size of ten open environments | lower `PARALLEL` until it passes |

## Risks

- **X1 fails.** The main gain goes. Then option C is the honest choice, and the lead says so to the owner.
- **A kind that remembers something between calls** passes a first fetch and fails on resume. The contract suite gets a
  seventh check: a new object for each unit gives the same bodies.
- **Pages from two days in one snapshot.** With a weak marker, a fetch that failed on Monday goes on from its pages on
  Thursday. The 12 hour rule of section 1 bounds this at what it is today.
- **Two changes edit `connectors/` at once.** Section 8 names one owner for the contract file.
