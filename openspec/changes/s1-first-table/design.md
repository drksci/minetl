# Design

## Context

PLAN.md fixes the shape. This document fixes what S1 builds, at the level an implementer needs. The
existing code that S1 calls and does not change: `minetl.connectors` (the `Connector` protocol with
`probe`, `pages`, `decode`), `minetl.services.http` (politeness and the D83 ladder), and
`minetl.sources.harmonise` (the mapping interpreter).

## Goals / Non-Goals

**Goals:**
- Freeze the contracts of NAMING.md with vectors.
- One source, `au_qld_minocc`, from a pin to the `site` base facet, compared with today's output.
- A replay of the pin in under 10 seconds with no network.
- A second run that does nothing.

**Non-Goals:**
- Publishing, cards, the scratch cap (S2). Documents (S3 to S6).
- Watermarks and deltas against a live publisher, `setup`, `status` (S7). `add <url>` (S8). Leases (later).
- Any change to the current pipeline.

## Decisions

### Package layout and ranks (needs the lead's decision, ADR 0008)

| Package | Rank | May import |
|---|---|---|
| `contracts` | 0 | standard library only |
| `landing` | 2 | `contracts`, `core`, `services`, `connectors` |
| `producers` | 3 | `contracts`, `core`, `sources` |
| `store` | 1 | `contracts`, `fsspec` |
| `engine` | 4 | `contracts`, `producers`, `store`, `cocoindex` |
| `harness` | 4 | `contracts`, `landing`, `engine` |
| `runner` | 5 | all of the above, `duckdb` |

### `contracts` (pure)

```python
# contracts/paths.py
def raw_path(source: str, blob: str, ext: str) -> str          # "raw/<source>/<aa>/<sha>.<ext>"
def table_path(source: str, table: str, part: int) -> str
def facet_path(facet: str, partition: str, part: int) -> str
def staging_path(facet: str, partition: str, key: str) -> str    # local only
def snapshot_path(source: str, snapshot_id: str) -> str

# contracts/keys.py
def jcs(value: JSON) -> bytes                                      # RFC 8785
def sha256_hex(data: bytes) -> str
def base32(data: bytes) -> str                                     # RFC 4648, lower case, unpadded
def unit_id(source: str, table: str, kind: str, ident: str) -> str
def row_hash(row: Mapping[str, JSON]) -> str
def cell_id(facet: str, id: str, property: str) -> str
def input_hash(inputs: Mapping[str, str], params: JSON) -> str   # name -> content hash
def params_hash(params: JSON) -> str
def snapshot_id(source: str, units: Iterable[tuple[str, str]], params: JSON, parent: str | None) -> str
```

- Every function validates its arguments against the grammar of NAMING.md and raises `ContractError`.
- `jcs` is our own 60 lines unless a maintained RFC 8785 library with no dependencies is found; the
  vectors of the RFC's appendix are included either way. *Unconfirmed: library choice; settled in task 1.2.*
- Schemas live in `contracts/schemas/*.schema.json`; vectors in `contracts/vectors/*.json`.
- A test greps `src/minetl/{landing,producers,engine,runner,harness}` for string literals that look like dataset
  paths (`"raw/`, `"facets/`, `"state/`) and fails if any exist outside `contracts`.

### `landing`

There is no source state beside the data (NAMING.md section 2): the latest snapshot is the memory, and
`land` is idempotent, so a failed run is repeated, not resumed.

`Adapter`, `Raw` and `land` are as in PLAN.md section 7. S1 specifics:

```python
class ConnectorAdapter:                        # one class adapts every existing Connector
    def __init__(self, connector: Connector): ...
    def probe(self, source) -> Watermark:   return watermark_of(self.connector.probe())
    def units(self, source, params, since):        # one FetchUnit per Page the connector would request
    def fetch(self, unit, http) -> Iterator[bytes] # the page body as served
    def parse(self, unit, body) -> Mapping[str, pa.Table]:  return self.connector.decode([page_of(unit, body)])

class LocalRaw:                            # root is a directory; layout from contracts.paths
    def put(...):       # write to <root>/tmp/<uuid>, fsync, rename to raw_path; idempotent by sha256
    def write(snapshot): # write the snapshot json by rename; the only record of what was fetched
    def snapshot(source): # the latest snapshot, or None
```

- The existing connector pages by offset for some kinds. `units` gives each page a stable key from the
  key range it covers where the connector exposes one (`arcgis` by object id), which S1's source does.
- Retry is `stamina.retry` on transient HTTP errors; per-host rate is one `aiolimiter.AsyncLimiter` per
  host from the catalogue's `rate` values. Both sit inside the `Http` passed to `fetch`, which wraps
  the existing `services/http` client so the D83 ladder is unchanged. *Verified: both libraries' current
  releases and licences (PLAN.md section 10, L2).*
- A unit whose body fails `parse` is recorded with status `quarantined` and the previous body for that key
  stays current.

### Async and streaming (PLAN.md section 2b)

- `Adapter.probe`, `Raw.*`, `Files.*`, `Published.rows` are `async`; `units` and `fetch` return async
  iterators; `parse` is a sync generator of `(resource, RecordBatch)`. No port has a sync twin.
- `ConnectorAdapter` runs the existing sync connector in `asyncio.to_thread` and passes pages through an
  `asyncio.Queue(maxsize=2)`; the connector is not modified.
- Bodies under 8 MB stay in memory; larger ones go through a temporary file that is deleted when the unit is done. The hard scratch cap arrives in S2.
- CPU producers run in a `ProcessPoolExecutor(workers)` through `loop.run_in_executor`; DuckDB compaction
  runs in a thread with `memory_limit` and `temp_directory` inside scratch.
- In S1 the store is `file://` through the `Files` port (fsspec), so the same async code path is what S2
  points at Hugging Face.
- Compaction merges the previous compacted file (read by range) with new staging rows; it does not need
  all staging files of a partition to exist, and they are deleted after the write succeeds.

### `producers` and `engine`

```python
@producer(ProducerSpec(id="decode_unit", version=1, reads=("unit",), writes=("table:data",), cost="free"))
def decode_unit(inp): return adapter.parse(inp.unit, inp.body)

@producer(ProducerSpec(id="map_site", version=1, reads=("table:data",), writes=("site",), cost="free"))
def map_site(inp):   return {"site": harmonise_table(inp.table("data"), mapping_for(inp.source), kind="site")}
```

- `engine` is as sketched in PLAN.md section 7: `partition_main` mounts one `step` component per unit and
  producer; a staging file is declared with `localfs.declare_file`. *Verified against CocoIndex v1 docs:
  `mount_each`, `@coco.fn(memo=True)`, `localfs.declare_file`, deletion of target states of unmounted
  components.*
- The engine counts producer calls itself (`engine.calls`), because whether CocoIndex's `num_unchanged`
  counts memo hits is unconfirmed. Tests assert on our counter.
- Reuse is a lookup behind the `Published` protocol: rows of the partition's last compacted file with the
  same `producer`, `producer_version` and `input_hash`. In S1 the published file is the local compacted
  output. `cost="free"` producers skip the lookup; a test producer marked `cpu` proves it.
- Columns stamped on every facet row by the engine: NAMING.md section 4.

### Compaction

`runner/compact.py`: DuckDB reads `staging files/<facet>/<partition>/*.parquet`, orders by `(h3_fine, id)`, and
writes `part-<n>.parquet` through pyarrow with content-defined chunking, a `bbox` struct column, and
file key-value metadata `minetl.licence`, `minetl.source`, `minetl.facet_version`. Output bytes depend
only on the staging file set. *Unconfirmed: that pyarrow's writer output is byte-stable across runs on one
version; task 4.3 tests it and, if it is not, the second-run criterion compares row hashes instead.*

### Harness

```python
def replay(pin: Path, tmp: Path) -> Replay:     # land with NoNetwork http, run engine, compact
def expect(replay: Replay, pin: Path) -> None:  # compare with pin/expect/<facet>.json
```

`expect/<facet>.json` holds row count, the sorted list of ids, and a SHA-256 over the sorted `row_hash`
column. `minetl add <source> --units N` is `land` with a unit budget against the real
publisher; it prints counts only.

### Side-by-side comparison

`test_side_by_side.py` feeds the same pinned page bodies to the current path (`Connector.decode` then
`jobs.harmonise` for the mapping) and to the new path, and compares the `site` rows on every column the
two share, by id. Any difference fails; an intended difference is listed in the test with its reason.

## Risks / Trade-offs

- **The existing interpreter may not be callable as a pure function** (it may read catalogue state from
  module globals). Mitigation: task 3.1 is a spike of one hour; if it needs a refactor larger than a thin
  wrapper, stop and report, per AGENTS.md.
- **`uv sync` on the iMac's disk is slow.** It is machine time, not agent time; run it through `~/bin/imac-build`.
- **Six new packages.** Fewer would blur the boundaries that make the exit plan cheap. The decision is the lead's.

## As built (2026-12-23)

What S1 delivered differs from the text above in these ways. Where they differ, this section is the spec.

- **The table the app reads is the registry, so S1 compares that.** Today's per-source output is `statements`; `site`
  is the cross-source registry. The producers are `statement` (the existing `sources.harmonise`, unchanged, one
  partition per source) and `site` (the existing `registry.sites.build_registry`, unchanged, partition `all`, writing
  `site`, `site_member`, `site_conflict`, `site_alias`). There is no `map_site`.
- **The previous edition is the registry's memory.** `site` reads the earlier `site` and `site_alias` rows to keep ids
  stable, and their content hashes are in the input hash. While the statements stay the same, the earlier rows are the
  ones the published sites were built from (`minetl.previous`), so an unchanged run calls nothing; rows changed by
  another hand are a changed input, so the step runs.
- **Three stages, each reading only published files:** `tables` (`decode`), `base` (`statement`), `derived` (`site`).
  Each is an `Engine` with its own staging folder and CocoIndex state. A stage's input hashes come from the published
  files' `minetl.content_hash` metadata.
- **A table's content hash is of its values, not its bytes** (`engine/stamp.table_hash`), and a partition whose
  content is already published is not written again. A publisher that stamps every response therefore causes one
  decode and no further work, and the first fetch time stands (found by the WFS worker on a live GeoServer).
- **`id` is the one name for a facet's own identity**; a single id column is renamed in place, and `unstamp` restores
  the producer's names for a producer that reads a facet.
- **Every existing connector is an adapter through one wrapper** (`landing/connector.ConnectorAdapter`). A unit is a
  page as served, named `<source>/<resource>/page:<part>-<index>`; requests a decode reads beyond its pages (ArcGIS
  layer metadata) are kept as `aux` units and replayed, so `parse` never uses the network. Key-range units arrive with
  native adapters; the contract already tests that growth changes at most the last two units.
- **`check`, `Backoff`, `Limits`, error classes and the run row's shape** are in the adapter seam (`landing/check.py`,
  `landing/transport.py`, `contracts/records.py`). Retry, backoff and the pause per host stay with the existing HTTP
  client; `stamina` and `aiolimiter` are not used.
- **Compaction is a copy in S1:** one step per partition and output gives one staging file, published as it is. DuckDB,
  the `(h3_fine, id)` sort, the `bbox` column and content-defined chunking arrive with the first partition that has
  several staging files or passes `contracts/sizes.TARGET_FILE_BYTES` (S2).
- **Moved to S2:** JSON Schemas for the records, the scratch cap.
- **The commands** are `python -m minetl.runner check|land|run`, beside the frozen `minetl` CLI until cutover. `land
  <source> --units N` is the pin.
- **The comparison** is `tests/minetl/rebuild/test_side_by_side.py` against the frozen inputs of edition 2026-12-22.13
  (`docs/minetl/rebuild/CUTOVER.md`): zero differences on 22 sources and the four registry tables.
- **Ranks:** `contracts` 0, `store` 1, `landing` 3, `producers` 4, `engine` 5, `runner` 6, `harness` 7 (it reads the
  frozen jobs to compare with them).
- **Quarantine happens after a failed decode, not while fetching** (`landing/quarantine.py`), so a source that reads
  is parsed once. It commits a child snapshot: a quarantined unit has two records, the body served and after it the
  last readable one. Each body of rows is parsed alone with its `aux` requests; other parts with the readable rows;
  `aux` itself is never quarantined. Unit keys are still page positions, so a kept page covers what it covered when it
  was fetched. A collection needs none of this: `decode_files` records an unreadable file as a row that says so.
