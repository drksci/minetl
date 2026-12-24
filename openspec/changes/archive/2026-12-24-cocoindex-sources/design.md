# Design

## Context

Today `landing` lists and fetches in plain Python, and CocoIndex starts at the stored bytes. This document moves
listing and fetching into CocoIndex components and leaves the permanent store as it is.

**How claims are marked.** A claim about CocoIndex carries a reference: a page from the table, read on 2026-12-24, or
an experiment, X1 to X10 of section 11, run the same day on 1.4.0, the version locked in `uv.lock`. Where a page and an
experiment both speak, the experiment is what the design rests on. What is documented and was not run is listed there too.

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
memory limit met; no request sent twice after a kill or a time cap; no published byte changed.

**Non-Goals:** the contract itself and the storage modes, which `source-coverage` builds; the layers above the source tables; live mode (a run exits); a schedule; parallel requests to one host;
`completion`; any request to a publisher in a test.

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
| Item key | `(Unit.table, Unit.part, Unit.key)` | the same | the file's id (`Unit.key`) |
| Version | the table's change marker, see below | ETag or hash of the body | the listing's marker (size, modified time) |
| Mounted by | `use_mount`, one after another | `use_mount` | `mount_each`, a batch at a time |
| One failure | stops the source | stops the source | is that file's own |

The last row is one property of a kind, `Kind.is_whole`: a table is of use only if all its pages arrived, and a collection is
worth having in part. `use_mount` passes a child's error to the parent; `mount_each` does not [component].

```python
# engine/fetch.py: the only new file that imports cocoindex. The resumable driver: the port `Drive` of landing/ports.py
@coco.fn(memo=True, memo_key={"wanted": key}, logic_tracking="self", version=1)
async def _unit(wanted: Wanted, records: localfs.DirTarget) -> Unit | None:
    got = await coco.use_context(FETCHER).fetch(wanted.unit)   # plain Python: request, bodies to files, hashes
    records.declare_file(filename=wanted.record, content=got.record, create_parent_dirs=True)
    return got.next                                            # None: the table is done

@coco.fn
async def _source(units: Sequence[Wanted]) -> None:            # listed before; an empty listing has raised
    records = await localfs.mount_dir_target(RECORDS)
    for wanted in units:
        while wanted is not None:                              # `wanted.then(next)`: the same request and version
            wanted = wanted.then(await coco.use_mount(coco.component_subpath(*wanted.path), _unit, wanted, records))
```

A collection mounts its batch with `mount_each` in place of the loop.

**A collection goes batch by batch.** Our code picks the next files that the store does not have, up to 256 MB, updates,
commits, and picks again. The records of the batch before are no longer mounted, so CocoIndex removes them. They have
done their work: the store now says what it holds. A batch killed before its commit is picked again and its finished
files are hits. When nothing is left to pick there is no update.

**The memo key** is a unit's path, its request and its version, and the version is the publisher's change marker
(architect, 2026-12-24). It is given with `memo_key=` on `_unit` [function], so `connectors/drive.py:Unit` needs no
method of CocoIndex's. A unit whose `Unit.version` is None has the version of its table, from `Kind.mark`.

- *Strong marker* (an edit date, a content hash): the marker and the request hash of today. A layer that did not change
  is not fetched again, even when another layer of the same source did. Today the whole source is fetched.
- *Weak marker* (a row count, nothing): the version also holds the time of the last whole fetch, from the run history.
  It stays the same while a killed fetch is repeated, so pages already received are memo hits, and it changes once the
  fetch is whole, so the next due run asks again. It also changes when the first page of an unfinished fetch is older
  than 12 hours, the age at which today's page cache drops a page. The documentation says the memo is only as good as
  the version and to leave it off without one [source]; this keeps it on for resuming only.
- *Older than 30 days*: treated as weak, as today. With no whole fetch in the history there is no time to add, so the
  version is the marker alone.
- *A file of a collection*: its marker alone. The address is left out of the key, so a newly signed URL fetches nothing.
  CocoIndex's Discord source does the same [discord].

**What a unit costs.** A unit is finished when CocoIndex has committed it, 0.35 to 0.45 seconds after its function
returns, and the next page of a chain starts after that (X1). The client's pause runs from the end of the last answer,
so the two overlap and only the longer one is felt. A collection of many small files on a host with a short pause is
where it could show: task 3.4 measures it.

**A code change must not fetch from publishers again.** By default a function's source code is part of its memo, and
after an edit "the next run fetches every ticket once" [source]. With `version=` the integer replaces the source code,
and `logic_tracking="self"` ignores the functions it calls [function]. `_unit` sets both. What does change the requests
is already in the request hash (`REQUESTS` in a kind's module).

A version of our own code is CocoIndex's own `version=` and never part of the key (architect, 2026-12-24). The rule: a
code change never fetches again, unless the request itself changes. X7 saw this with both settings on a small function;
`logic_tracking="self"` without `version=` fetched again. Task 2.1 holds it on the real module.

**What growth costs.** A service that puts its total in every page changes every page when it grows, so all of them are
stored again, as served (D176): nothing is stripped or normalised to save bytes, and this is a known cost (architect,
2026-12-24).

**What becomes of today's parts:**

| Today | Becomes |
|---|---|
| `landing/ports.py:FetchUnit`, unit ids | `connectors/drive.py:Unit` to fetch, and `FetchUnit` for what `land` records of a body; the ids do not change |
| `Snapshot`, packs, `Raw.commit` | unchanged |
| the change marker | the version in the memo key; the rule "do not even list" stays, below |
| the listing thread, its queue and the hand-over in `ConnectorAdapter.units` | deleted by 5.1. The loop they run, `connectors/drive.py:walk`, stays as the plain driver (section 5) |
| `PageCache` and the `resume` folder, in the rebuild | deleted: the memo of each page. The frozen pipeline uses `DirPageCache`, `Unit.cached` and `Fetched.answer` until the cutover |
| `land` | keeps its name and stays plain Python: the ids and status of each unit, the drop hold, the snapshot. Listing and fetching are the driver's, which its caller passes |
| `land_collection` | the choice of the next batch and the commit; fetching is `_unit` |
| `Recording`, `Replay` | kept. `Recording` keeps answers only for a pin. The answers `parse` reads beside the pages are named by `Kind.aux`, asked by `aux_bodies` and held by `Getter` |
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
| **a. Declare a small record of each unit in the work folder. The body is written by the fetch function, and the permanent store by our commit after the update** | Yes, and observed: undeclared files are never touched, by a removal, a failed listing or a memo hit (X5). `localfs` files are a built-in target [localfs]. For writing data out without tracking, the page on connectors advises "a regular function with memoization instead" [connector]. On a memo hit the body of the function does not run and its declared states are carried over [function] | **Chosen** |
| b. A target connector of our own that never deletes | Yes. `reconcile()` gets `NON_EXISTENCE` for a state no longer declared, and we choose the action [connector]. "Abandon", where contents are left alone, is an existing idea for user-managed containers [target] | Works. More code of ours, and it would have to rebuild packs and snapshots |
| c. Mount the union of the stored listing and the new one | Yes, by the ordinary rules: a mounted component with an unchanged key is a hit | Not needed with a. The listing would only ever grow |
| d. A failed or partial listing does not reconcile | Yes, and observed: a listing that raises deletes nothing, before or after the folder is mounted (X5). CocoIndex's own Discord source relies on it: on lost access the run fails "and its outputs are kept" [discord] | Used with a |
| e. `component_selector`: run only named components; every other is "not treated as gone" [app] | Yes | Not needed with a. It is the documented answer to partial runs, and ADR 0001 missed it |

**With a, deletion is right instead of harmful.** The record folder is the list of units the source has now. When a layer
shrinks from ten pages to eight, CocoIndex removes two records, and the next snapshot lists eight. The two old bodies
stay in `raw/`, named by the earlier snapshot. Nothing CocoIndex tracks is in the permanent store.

**An empty listing is the hazard.** A listing that returned nothing, with no error, deleted every declared record (X5):
to CocoIndex it is a statement that nothing exists. So the engine adds one guard, and only one: a listing of no units,
where the last whole snapshot had some, raises before anything is mounted, unless the drop was accepted. A shorter
listing that is not empty is mounted, and CocoIndex removes the records of what is no longer listed. What becomes of the
snapshot is decided by the rules in force, which this change does not touch:

- a whole fetch with under half the bytes of rows of the last one is held, and the last snapshot stays current
  (`landing/land.py`: `MAX_DROP`, `SuspiciousDropError`; `test_landing.py`), until `run --accept <source>`;
- once a whole snapshot without a table is decoded, the table leaves the store and the dataset, and a held source deletes
  nothing (`runner/compact.py`, `runner/publish.py`, #348).

**Why the body is not itself a declared file.** `declare_file` takes the whole content as bytes [localfs], and CocoIndex
holds declared states until the component commits [connector]. A body can be up to 2 GB, and the landing spec requires it
to be hashed while it is streamed.

**The cost of a.** The documentation describes processing as free of side effects [component]. Ours writes a file. It is
safe because the file is named by its SHA-256, takes its name only when whole, and is in a folder that can be deleted: a
second write gives the same file.

```
work/fetch/<source>/state/     CocoIndex's state
work/fetch/<source>/files/     one record a unit: declared target states
work/fetch/<source>/bodies/           bodies waiting for the commit, by hash; emptied by it
work/fetch/<source>/bodies/passing/   a download under way and a decode's copies; emptied around each attempt
```

State, records and bodies belong to the engine and are discarded together: `land` and `fill` do not
empty the bodies around an attempt. `StoreRaw` writes them, so there is one waiting place. After a commit, and after a
fetch that is held (`SuspiciousDropError`), they are spent, as the pages kept today are.

**A record lists the hash and size of each body of its unit, none included** (`Fetched.bodies` is none, one or several).
Unit ids are given after the update, in mount order, as today, so stored ids do not change.
 **CocoIndex does not notice a file that went missing**: a declared
file removed by hand did not come back on a memo hit, and neither did a body (X5). So there are two checks:

- before an update, each body that a readable record names is waiting or in the store;
- after it and before the commit, each unit the update went through has a readable record.

If either fails the folder is discarded and the source is fetched again. A record that is missing or cannot be read
costs less: CocoIndex asks a unit's argument whether its memo still holds (`__coco_memo_state__`), and `_Wanted` says no
when the record cannot be read, so that unit alone is fetched again. A record on disk does not prove that its unit
is finished, because it is written before the memo is saved (X1); that costs a request and is never wrong.

## 3. Failure, the time cap and partial runs

| What happens | In CocoIndex | In our design |
|---|---|---|
| One page fails | `use_mount` passes the error on, later pages do not start, and `update()` raises the original exception object (X2, X4) | The source fails with that exception's class. No snapshot. The next run skips the finished pages and asks for the failed one |
| One file of a collection fails | The others finish, and **`update()` returns normally** (X2) | The environment's `exception_handler` notes the file and its class. The batch is committed without it. A later run asks again |
| A host keeps refusing | Nothing built in | The handler counts as today (3 refusals, 5 transient failures in a row). After that the stop flag is set, and `Recording.get` sends nothing more |
| The listing fails or is empty | Nothing is deleted: it raises before anything is mounted (X5) | No snapshot. The records stay |
| The process is killed | Committed units are skipped although their parent never finished (X1), for a chain and for `mount_each` | At most the units in flight are asked for again: one, with one at a time |
| Killed after the update, before the commit | Every unit is a hit | The marker and the listing are asked for, and no page or collection file. A single `file` with no validator is known only by downloading it, so a first fetch killed here downloads again; once a whole fetch is in the history its validator makes that a conditional request |

**A collection's failures must be read from the handler.** A normal return says nothing about its files. The handler
gets the exception as its first argument, and the path and the kind of mount in its context. `ctx.original_exception`
was `None` (X2), so the design does not read it.

```python
async def failed(exc: BaseException, ctx: coco.ExceptionContext) -> None:
    fetcher.note(ctx.stable_path, exc)          # classify(exc); sets the stop flag at the limit
env = coco.Environment(settings, context_provider=..., exception_handler=failed)
```

**The 45 minute cap comes from inside.** The first draft put a timeout around the update. That does not work:
cancelling the task that awaits `update()` does not stop the update. It fetched three more pages (X3). Closing the
environment lets the running function go on to its end and loses its result, and opening it again at once asked the
publisher for the same page twice at the same time (X3). So:

1. **Nothing cancels an update.** The cap and the stop flag are in one place, `Recording.get`, which every request
   passes: marker, listing, page and file. After either it raises before asking, so the unit in hand ends, no other
   starts, and the update ends by itself.
2. **`idle()` is the end of the driver's own thread.** The resumable driver runs its update on a thread and an event loop
   of its own, so cancelling the task that waits for `land` cannot reach the update. `land` returns only when that
   thread has ended. A request already sent is bounded by the client's own read timeout.
3. An environment is opened again, and a host given on, only after that. The same holds for a run that is cancelled.

**After the cap (4.1).** `fill` gives the getter its deadline and waits for the update. The client is told the time that
is left: it sends no retry after the deadline, waits before one no longer than until then, and climbs no further step of
the access ladder. So what can still be under way is one request. The client bounds each wait for the server's next
bytes, 120 seconds unless the entry says otherwise, and not the whole answer: a silent server costs up to 120 seconds
after the cap, and a large file that keeps arriving is received to its end. **A slow and steady answer has no limit on
its total time**, before the cap or after it. Its host and its slot are held until it ends. Nothing is built for that.

`coco.timeout()` is not used. It is cooperative and does not interrupt an `await` of our own [timeouts], so the timeout
inside the unit would still be needed.

**Error classes and the run history do not change.** `classify()` works on the exception that `update()` raises (X4).

## 4. Rate limits, concurrency and memory

**ADR 0001 is out of date here.** CocoIndex has a `RateLimiter`, a token bucket; one instance is one budget [rate]. One
instance for each host would be a per-host limit.

It does not replace our client's pause. The client waits from the *end* of the last answer, applies the pause to each
retry, honours `Retry-After`, and holds one request at a time to a host. `RateLimiter` spaces the *start* of calls, and a
request made on a retry has to take its own token [function]. Two limiters on one request would be two places to look.
**Ours stays**, with the pause kept for the whole run by `source-layer-defects` 2.1.

**Retry.** ADR 0001 still holds. The documented retry is `RetryWithSmallerBatch`, for batched functions [function], and
helpers inside CocoIndex's own operations [timeouts]. No general retry for a fetch function is documented.

| Limit | Expressed by |
|---|---|
| One request at a time to a host, with its pause | our client; one source at a time for each host in `fill`, as today |
| One unit at a time in a source | `max_inflight_components=1` in the source's app. A parent lends its slot to a child [concurrency]; chains ran with a limit of 1 (X1, X3) |
| Hosts asked at once | `fill`'s limit, as today: `max_inflight_components` is per app [concurrency] |
| One page in memory | below |

**One app and one environment for each source.** A source that is not due is then not opened, nothing of it can be
treated as gone, and its state can be discarded alone. Four environments updated at once on one event loop, and one that
failed did not affect the others (X3). Four apps in one environment also worked, and were somewhat faster (8 seconds in
place of 11 for 32 pages); that is not worth sharing one state between sources.

**Memory.** Four hosts at once cost about 40% more memory at ten times the sources; one at a time costs 14%
(`MEASUREMENTS.md`). Each open fetch holds page bodies, the copies `Recording` keeps, and the parsed JSON of a page. The
design:

1. A body goes to a file as it arrives (`get(..., to=path)`, which the client has).
2. Bodies are read by one source at a time in the whole process, under one lock (`landing.ports.READING`). Waiting for
   a publisher never holds it. No kind changed.

**As built (4.2).** The lock goes round two things. The first is a page, from the moment it is read from its file until
it is written or its unit asks again. It is taken in the `Get` that the engine gives a kind, not round
`Paged.answered`: ArcGIS reads some of its answers outside that method. The second is the pack of a snapshot, in
`StoreRaw`. That one was missing from this design, and it was most of the growth: each of four sources read all its
pages again and compressed them at the same time. With the lock round pages alone, ten sources peaked about 30% above
one; the numbers are in `MEASUREMENTS.md`.

**Measured (X6), for the first part only:** with bodies streamed from disk to disk, four hosts peaked at 48 MB and forty
hosts, four at a time, at 56 MB, level after the eighth. Importing CocoIndex is about 44 MB of that. So the engine and
one environment a source do not grow with the number of sources.

## 5. One source framework for all kinds

Owner: "structured and generic and standardised for all connectors other than their own datasource relative nuances".

CocoIndex gives no base for this: "There is no connector interface to implement" [source]. So the standard is ours. It
is plain Python, and **`source-coverage` builds it** (`connectors/kind.py`, its design section 1), with the names this
design proposed. As merged, without the methods that have a default and do not matter here:

```python
class Kind(ABC):                        # one subclass for each protocol
    Options: ClassVar[type[Options]]
    traits: ClassVar[Traits]            # also the storage modes it supports
    is_whole: ClassVar[bool]            # every unit, or no snapshot
    spools: ClassVar[bool]              # its bodies can be files on disk
    def units(self, get: Get) -> Iterable[Unit]: ...                        # what exists: table, key, address, version
    def parse(self, bodies: Iterable[Body]) -> Mapping[str, pa.Table]: ...  # no request
    def mark(self, get: Get) -> Mapping[str, Probe]: ...                    # change markers; default: none
    def fetch(self, unit: Unit, get: Get) -> Fetched: ...                   # the bodies as served, and the next unit
    def total(self, get: Get) -> int | None: ...                            # records of the whole source upstream
    def aux(self) -> Mapping[str, Ask]: ...                                 # what `parse` reads beside the pages

class Paged(Kind):                      # paging and halving, once
    def after(self, unit: Unit, body: bytes) -> Unit | None: ...            # checks the page, names the next
    def smaller(self, unit: Unit, error: Exception) -> Unit | None: ...     # another way to ask after a failure
```

**One rule makes a kind safe in a memoised component: it keeps nothing on itself between two calls.** On a hit `fetch`
does not run, so anything it would have remembered is lost. What the next request needs goes in the next unit.
`source-coverage` requires this ("A kind keeps nothing between calls") and tests it.

**What the base owns, once for all kinds:**

| Part | Where |
|---|---|
| options and their validation, finding a kind by name | `connectors/registry.py`, as today |
| the next page, halving | `connectors/kind.py` |
| unit ids | `landing/connector.py`, `landing/collection.py` |
| the component, memo, records | `engine/fetch.py` |
| requests, pauses, ladder, browser | `services/http.py`, `landing/transport.py` |
| storing, snapshot, drop hold, quarantine | `landing/` |
| `check` and error classes | `landing/check.py`: `mark`, the first unit, `parse`. It runs without the engine |
| state and health | `runner/status.py`, from the run history |
| storage mode | `landing/connector.py`; a kind never sees it |

**The smallest new kind.** A server that publishes a JSON index of CSV files:

```python
class IndexOptions(Options):
    list_key: str = "files"
    """The key of the index that holds the list of files."""

@connector("json_index")
class JsonIndex(Kind):
    """Files named by a JSON index."""
    Options = IndexOptions
    traits = Traits(storage=(Storage.KEEP, Storage.NEVER))

    def units(self, get: Get) -> Iterable[Unit]:
        for f in json.loads(get(Ask(self.spec.url)).body)[self.options.list_key]:
            yield Unit(table=f["name"], key="0", ask=Ask(f["url"]), media_type="text/csv", version=f["modified"])

    def parse(self, bodies: Iterable[Body]) -> Mapping[str, pa.Table]:
        return {b.table: csv_table(b.read()) for b in bodies}
```

It has resume, versions, retries, the ladder, `check`, quarantine, state and the contract suite, and wrote none of them.

**What each kind shrinks to** is settled by `source-coverage` 1.1: a kind loses its page loop, its cache calls and what it
remembers, and keeps its listing, its next page, its parsing, and what is peculiar to its protocol (the geometry windows
of `arcgis`, the capabilities of `wfs`, the conditional request of `file`). This change adds one declaration to each kind that sets
`Unit.at`: the class of it, `at_type`, None by default. The engine registers it, and the shared types once, with
CocoIndex's `serialize_by_pickle` and `unpickle_safe`, so that the next unit comes back equal on a hit (X8). A kind still
imports no CocoIndex. Task 3.1 builds it, and the contract suite then holds that every kind whose units carry `at`
declares its type and that a unit of every kind survives the round trip.

**One port, two drivers.** `Drive`, in `landing/ports.py`: given a kind and its getter, it yields what fetching each unit
gave, in order. `connectors/drive.py:walk` is the plain driver, with no engine: `check`, pins, the contract suite, and
the frozen bridge until the cutover. `engine/fetch.py` is the resumable one: `run`, `fill` and the `land` command. `land`
takes the driver as a required parameter, because `landing` may not import `engine`, and each caller names its own. A
test holds that both give the same units and bodies in the same order.

As built (2.5), `Drive` is that function and whether it resumes: `land` leaves the bodies of a driver that resumes
waiting when it fails, and waits for its thread to end. What the driver returns is already with `Raw`, so `land` neither
stores nor hashes it again. Until group 3 only a kind whose bodies are files (`Kind.spools`) and that is no collection
goes through the engine; the others are walked and resume by their page cache.

As built (3.1 to 3.4), every kind goes through the engine's driver in `run` and `land`. `Drive` has a second function,
`files`, for a collection's next batch; only a run fetches a collection, so the plain driver has none. Four things the
code asked for:

- **A place can come twice in one pass.** While a gappy ArcGIS layer's windows narrow, a probe and a window of one row
  have one key, and CocoIndex refuses a path mounted twice (X11). So a component's path ends in the turn of its place,
  0 for nearly all. Such a row's request says `hold`, so its answer is asked for once in a run, as the page cache had it.
- **`at_types` names several classes**, not one: ArcGIS's position holds an enum of its own, which the serialiser also
  has to be told of.
- **The age of a record.** A record says when it was received. Under any marker it is good for thirty days, as `land`
  believes an equal marker; otherwise a layer that never changes would escape that rule while another layer's changes
  made each run a whole fetch. A source with something stored and no run history starts afresh, as before.
- **A batch has at most 512 files**, as well as about 256 MB. After a host is given up on, the files left in the batch
  are mounted and not asked for, and each costs CocoIndex 0.13 s on the iMac's disk (X11). A file with no declared size
  counts as 1 MB; when the bytes received reach the batch's size, the rest wait for the next batch.

- **A record can be half-written.** CocoIndex creates a file and then fills it, so a kill between the two leaves an empty
  one (seen in one tight kill of six, and the likely reason why the live check of 5.3 asked for a finished page again).
  Such a record costs its own unit, whether or not CocoIndex has the unit as finished. The repeated live check left two
  whole records and no unreadable one, so the reason for the first failure is still likely and not observed.

- **No page carries the layer's id list.** CocoIndex keeps the unit that follows each page, so an ArcGIS layer read by
  object id, whose units held every id, made the state grow with the square of the layer. A chunk is now known by its
  place, the number of ids and their hash; its ids are taken from the listing's held answer when it is fetched. A gappy
  layer's window holds its own ids only. Because places in another list are other chunks, `Unit.at` is part of what
  CocoIndex compares. The chunks stay a chain and are not all named up front: a sample stops within a chain and would
  ask for more chunks otherwise, and a page size halved after a failure is kept for the chunks that follow.

A host is given up on where the failure passes, in the component, and not in the handler: the handler can hear of a
failure after the next file has begun. The handler is what names the failed files.

**The frozen pipeline** calls `pages()`, `decode()` and `cache` through a bridge that `source-coverage` puts in the base
and the cutover deletes. This change does not touch it.

## 6. Storage modes in the engine

Owner: "it's optional how we use them and configure the sources (might just be a pass-through without persistence".

`source-coverage` builds the setting: `storage: keep | reference | never` on an entry, each kind stating the modes it
supports. `never` is the owner's pass-through; the name in `contracts.Storage` stays. What each means in CocoIndex:

| | `keep` | `reference` | `never` |
|---|---|---|---|
| Units | pages or files | the publisher's listing documents; the items are not requested | none in `run` |
| Declared target state | a record for each unit, in the work folder | the same | none |
| Memoised | each unit, by version | the same | nothing in the source; the component that reads it may be |
| Environment and work folder | one | one | none |
| Permanent store | bodies, snapshot, tables | the listing's bodies, snapshot, tables | nothing |

`keep` and `reference` are the same to the engine: the driver gives it other units. `never` never opens an environment.

**What a `never` source looks like to a component downstream.** One call, whatever the mode:

```python
async def tables(source: str) -> Mapping[str, pa.Table]
#   keep, reference: the stored tables
#   never:           list, fetch into a temporary folder, parse, remove the folder

@coco.fn(memo=True, version=1)
async def consumer(ref: SourceRef, target: localfs.DirTarget) -> None:   # ref: source id and version
    found = await tables(ref.source)
    target.declare_file(filename=f"{ref.source}.json", content=summarise(found))
```

- The consumer does not know which mode it reads. The post says the same of a custom source: a transformation does not
  know where its input came from [source].
- `tables` must not be memoised. A memo entry stores the return value [component], so the publisher's data would be
  written to CocoIndex's database. That is persistence.
- The consumer may be memoised on the source's version: while it is unchanged nothing is fetched. With a weak marker it
  is not memoised, and each run fetches.
- What the consumer declares is its own output, under its own rules.

`tables` is not built here. Nothing would call it, because the layers above are not approved. The rules above are for
whoever builds the first consumer.

## 7. What is lost and gained

| Gained | Lost, or a new cost |
|---|---|
| Resume of a page or file by the framework, with no cache of our own | CocoIndex state for each source, on disk until trimmed |
| An unchanged layer of a changed source is not fetched | Fetching stops working if CocoIndex does. Kinds and `check` do not |
| A killed run that had fetched everything commits with no request | 0.35 to 0.45 seconds a unit, mostly inside the host's pause |
| One page in memory, still to be measured | An upgrade of CocoIndex can change fetching: the tests of task groups 2 and 3 hold what was observed |
| | An update cannot be cancelled, so the cap is ours |

**Tests whose promise does not change:** the contract suite and `test_adapter_kinds.py`, `test_adapter_*.py`,
`test_table_columns.py`, `test_quarantine.py`, `test_browser_step.py`, `test_large_bodies.py`, `test_unchanged.py`,
`test_landing.py`, `test_fill.py`, `test_recovery.py`, and the test of a lost work folder in `test_cycle.py`.

**Tests that change, and why:**

| Test | Change |
|---|---|
| `test_cycle.py::test_fetching_memory_does_not_grow_with_the_number_of_sources` | the expected-failure mark goes |
| `test_cycle.py`, the test of `trim` | the folder `scratch` is now `fetch` (2.5); `resume` goes with 5.1 |
| fakes that ignore `to=` | they write the body to the file they are given. Test support, no promise |

**`check`** keeps its result and its cost, and runs without the engine. **The store layout and published files** do not
change; task 4.3 proves it byte for byte. **Size:** about 10 source files (1 new), 6 test files, 6 documents. The kinds
are counted in `source-coverage`.

## 8. `source-coverage`: nothing is built twice

It owns the contract, the settings and the storage modes. Its loop is `connectors/drive.py:walk`, run in a thread by
`ConnectorAdapter.units`; this change replaces the thread and the rebuild's use of the loop. Its five properties are the
ones this design asked for (`connectors/kind.py`, first lines): a kind only lists, fetches one and parses; a unit is
plain frozen data; `fetch` returns the next unit; a kind keeps nothing between calls; a kind does not import CocoIndex,
write to the store or read `storage`.

**Compared with the merged code on 2026-12-24 (task 1.2).** The names above are corrected. Seven things differed in
substance, and the architect ruled on each that day. The principle: the engine adds resume and nothing else. It makes no
new policy about what a publisher may do, and where today's rules decide something they decide it here too.

| | What differed | Ruling | Written in | Built by |
|---|---|---|---|---|
| S1 | CocoIndex cannot serialise the merged `Unit` ("Cannot serialize Params"); with a plain dict `Unit.at` comes back as a dict (X8) | CocoIndex's `serialize_by_pickle` and `unpickle_safe`; a kind declares the class of its `at` | section 5 | 3.1 |
| S2 | `FileConnector.mark` makes the request of a `file`, because its marker is the hash of the body; `fetch` takes the held answer (X9) | accepted: the kind is shared with the frozen pipeline. The cap and the stop flag are in `Recording.get` alone | section 3 | 2.4 |
| S3 | `Kind.total` counts records of the whole source, so it confirms no listing | no comparison of listings. One guard: an empty listing raises | section 2 | 2.3 |
| S4 | a unit gives none, one or several bodies, and ids number bodies | a record lists its bodies; ids are given after the update | section 2 | 2.1, 2.5 |
| S5 | `land` and `fill` empty the scratch where bodies wait | bodies wait in the engine's folder and are discarded with its state only | section 2 | 2.2, 2.5 |
| S6 | `Paged.fetch` asks and reads in one call | the lock goes round `Paged.answered`; unproven | section 4 | 4.2 |
| S7 | `landing` may not import `engine`, and `land` has callers beside `fill` | one port, two drivers; `land` is given its driver | section 5 | 2.5 |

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

What still spoke for staying outside, and was weighed in the decision:

1. **It works.** Layer 1 is nearly closed on the present code.
2. **The gain is modest.** Resume, unchanged sources and retries exist today. The new gains are an unchanged layer in a
   changed source, and less code of our own. The memory fix (section 4) could be made in the present code as well.
3. **The store must stay the memory.** ADR 0002 and the test of a lost work folder need our own marker rule whatever
   CocoIndex remembers. Section 1 ranks the two: the store's rule is asked first.
4. **Fetching is mostly side effects,** and CocoIndex describes processing as free of them [component]. Our use is
   allowed by the advice in [connector], and it is at the edge of what the framework is for. X3 and X5 are what that
   looks like in practice: no cancelling, and no notice of a missing file.

What spoke for moving, and decided it: it is the owner's intent; one engine drives a source from its address to its
table; and the resume code goes.

## 11. What was observed, and what was not run

Run on the iMac on 2026-12-24 with cocoindex 1.4.0, fake units and no network. Scripts and logs are in
`~/minetl-runs/x-coco/` there, those of X7 to X10 in its `lead/`. Task groups 2 and 3 turn X1 to X3 and X5 into tests on the real module, so an upgrade
of CocoIndex that changes one of them fails.

| | Question | Observed | Effect on the design |
|---|---|---|---|
| X1 | After `kill -9`, are finished units skipped although their parent never finished? | Yes, for a `use_mount` chain and for `mount_each`. A unit is finished 0.35 to 0.45 s after its function returns. A kill between the two asks for it again, though its record may be on disk. With 4 in flight, 3 were asked for again | as designed. The promise is "at most the units in flight" |
| X2 | What is kept when something raises part-way? | Finished children, always. `mount` and `mount_each`: the others finish and `update()` returns normally. `use_mount`: `update()` raises and later ones do not start. The handler gets the exception as its first argument; `ctx.original_exception` was `None` | a collection's failures come from the handler |
| X3 | Several environments at once, and cancelling? | At once: works, and one failure stays its own. **Cancelling the task that awaits `update()` does not stop the update.** Closed and reopened at once, the same page ran twice together | the cap moved inside the unit; `idle()` before a reopen (section 3) |
| X4 | What does `update()` raise? | The original exception object, with its attributes, from the main function and from a `use_mount` child | `classify()` reads it directly |
| X5 | What is deleted? | Declared files only. A listing that raises: nothing. **A listing of nothing, with no error: every record.** A file removed by hand does not come back on a hit | the guard on an empty listing; the two checks of the folder (section 2) |
| X6 | Does memory grow with the number of hosts? | Not with streamed bodies: 48 MB for 4, 56 MB for 40. Pages were not read | the first half of section 4 holds; the 20% limit is still to be measured |
| X7 | Does an edit to the code run a memoised component again? (task 1.2, a small function) | Its own source: yes with the default and with `logic_tracking="self"`; no with `version=1`. A decorated function it calls: yes with `version=1` alone; no with both settings. Raising `version` runs it again | both settings are needed, as designed |
| X8 | Is the merged `Unit` the same on a hit? (task 1.2) | Not as it is. Pickled with every type registered, the class of `at` included, yes | S1 in section 8 |
| X9 | Where does `file` make its request? (task 1.2, a fake client) | In `mark`, and again after a restart when no whole fetch is in the history | S2 in section 8 |
| X10 | Does `memo_key=` replace a parameter in the key? (task 1.2) | Yes: a change outside the key function's result, or in a parameter set to None, is a hit; a new version runs it. Going back to an earlier version runs it too, since only the last one is kept | used for the key |

**Documented, not run, and not used:** `coco.timeout()` [timeouts], `component_selector` [app] and `RateLimiter` [rate].
Nothing in the design depends on them, so they have no task.

**On a small function only:** that `version=` with `logic_tracking="self"` keeps the memo through a code edit
[function] (X7). Task 2.1 tests it on the real module before a second kind is moved.

## Risks

- **The 20% limit is not met with pages read under the lock.** Then fewer hosts are asked at once (section 4).
- **An upgrade of CocoIndex changes what X1 to X5 saw.** Those tests fail; the version stays locked until then.
- **A request that outlives the cap** holds its host for up to the client's read timeout. That is wanted: the other
  choice is a second request beside it.
- **Pages from two days in one snapshot.** With a weak marker, a fetch that failed on Monday goes on from its pages on
  Thursday. The 12 hour rule of section 1 bounds this at what it is today.
- **A publisher removes a layer for good.** If it held over half the bytes the source is held until a person accepts it;
  otherwise its table leaves, as today.

**X11 (2026-12-24), a batch.** `mount_each` with a limit of 1 ran 200 components in the order given. The handler got each
failure with its path. `update()` returned the main function's value. One path mounted twice in a pass is an error. On
the iMac's disk a component took 0.42 s (`use_mount`) to 0.6 s (`mount_each`), and one that raised at once 0.13 s; on a
solid-state volume 0.002 s and 0.0007 s.
