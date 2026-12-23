# Design

## Context

A connector is a class with an `Options` model, found by kind (`connectors/registry.py`), and wrapped by one adapter
(`landing/connector.py`) that gives it `check`, snapshots and quarantine. The contract is a `Protocol`: each class
writes out the same members by hand, and nothing holds a kind to it but the type checker. Two raster kinds refuse
`pages` and `decode`; one kind, a collection, has another lifecycle.

## Goals and non-goals

One contract, small enough that a new kind is its `Options`, `units` and `parse`. Not a framework: no
registry of steps, no plug-in points, no second client, no state kept beside the snapshot.

## Decisions

### 1. The base class

The contract is the one the draft change `cocoindex-sources` designed (its section 5), in `connectors/kind.py` with
its names, so that kinds carry over to it unchanged. It imports no CocoIndex: CocoIndex has no interface for a source
to implement, so this part is ours.

```python
# connectors/kind.py
class Kind(ABC):
    Options: ClassVar[type[Options]]
    traits: ClassVar[Traits]
    def __init__(self, spec: ConnectorSpec, options: Any, context: ConnectorContext) -> None: ...
    @abstractmethod
    def units(self, get: Get) -> Iterable[Unit]: ...                        # what exists: table, key, address, version
    @abstractmethod
    def parse(self, bodies: Iterable[Body]) -> Mapping[str, pa.Table]: ...  # no request
    def mark(self, get: Get) -> Mapping[str, Probe]: ...                    # change markers; default: none
    def fetch(self, unit: Unit, get: Get) -> Fetched: ...                   # the bodies as served, and the next unit

class Paged(Kind):
    @abstractmethod
    def after(self, unit: Unit, body: bytes) -> Unit | None: ...            # checks the page, names the next
    def smaller(self, unit: Unit, error: Exception) -> Unit | None: ...     # after a transient failure
```

Five properties hold, each with a test: list, fetch one and parse are all a kind gives; a unit is plain frozen data;
`fetch` returns the next unit, so no kind has a page loop; a kind keeps nothing on itself between calls; a kind does
not import CocoIndex, write to the store or read `storage`. The driver is one loop, `walk` in
`connectors/drive.py`, which `landing` and the frozen pipeline's bridge both run.

`@connector(kind)` refuses a class that is not one, that leaves an abstract member open, that has no first docstring
line, or that states no storage mode. The frozen pipeline calls `pages`, `decode` and `cache`: one bridge in the base
answers them until the cutover and is then deleted. It sends the same requests in the same order, and its tests pass
unchanged.

A collection lists from stored tables and is not taken whole or not at all (`is_whole = False`); `check` and the
contract suite run it like any kind.

**Settings.** `SourceSettings` (in `connectors/ports.py`, the lowest package that needs it) declares `kind`, `url`,
`options`, `storage`, `cadence`, `crs`, `backoff` and `limits`; `SourceEntry` extends it and `ConnectorSpec` is it plus
the source's id. `backoff` and `limits` move out of `options`, where `fill` reads them today and every kind's
model refuses them; no entry sets either, so nothing is rewritten. `cadence` keeps the publisher's words: a value with
no period (`irregular`, `unknown`) is asked weekly, as today. What is said for a host and not a source stays in
`catalog/minetl/fetch.yaml`, the one place for it.

**Names repeated until the cutover.** `connectors` cannot import `contracts` yet. Two tests of the frozen pipeline
forbid it and stay as they are: `test_the_rebuilds_own_packages_start_nothing_and_no_live_code_names_them`
(`test_edition_schedule.py`), because a change to `contracts` must not start a live edition, and
`test_packages_import_only_downwards` (`test_minetl_architecture.py`), which also keeps `contracts` from importing a
shared package that both could read. So `connectors/mirrored.py` repeats the few enums `connectors` itself reads,
`Storage` first, and a test holds each equal to the one in `contracts`, every name and value, both ways. The rest of
the rebuild imports `contracts`. The module is deleted at the cutover.

**Descriptions** are docstrings under each field (`ConfigDict(use_attribute_docstrings=True)`), which pydantic puts in
the JSON Schema that `catalog_connector` already publishes.

### 2. Storage

`contracts.Storage` stays as it is: `keep`, `reference`, `never`. `never` is the owner's pass-through; the enum's words
are "never stored", which is that. `Traits.storage` is the modes a kind supports, the first its default.

| Kind | Modes | Why |
|---|---|---|
| `arcgis`, `wfs`, `ogc_api`, `ckan` | `keep`, `never` | their items are rows, with no address of their own |
| `file` | `keep`, `reference`, `never` | one item, one address |
| `ckan_files` | `keep` | by reference is what its listing source, a `ckan` entry, already stores |
| `arcgis_image`, `cog_grid`, `wms`, `wmts`, `stac` | `reference`, `never` | what they list is by address: pixels, tiles, large files; the listing is what is stored |

The mode is applied by the driver, and no kind sees it. A `file` by reference is listed and not fetched: where the
listing states no size or version, one request for its first byte gives both from the headers. The kinds of the last
row list documents that are themselves the publisher's listing (capabilities, items, a list of files), so those are
stored and parsed as served; a trait says so. `never` is one condition in `fill` (not due), `status` (a state, `on
demand`), the cards and publishing (nothing added); `check` already fetches and decodes without a store. No entry is
switched to `never` or `reference` here but the raster and tile services. The mode enters the request hash only when it is not the default, so no source is
fetched again because this was built.

The four existing raster entries state no mode and get `reference` from their kind, because the frozen pipeline
records those entries' hashes.

### 3. Pins

The code is `landing/pins.py`: `harness` ranks above `runner`, so `check` could not import it from there.
`check --record <folder>` puts `Recording` around the client and, when the check is ok, writes each answer as a file
named by its request key, and `pin.json`: the settings, the sample's limit, each request's status and the headers a
connector reads, and the expected tables. A paged source is recorded with a small `page_size`. The suite answers from
it with `Replay`, extended to give the recorded status and headers and to write a body to a file when a connector
downloads one. `test_adapter_kinds.py` runs `assert_adapter_contract` on every pin; the hand-written fakes stay
where they test one behaviour (a halved page, a cut-off body), and leave the contract test. A pin is of a source whose
terms let it be passed on.

What S1 promised and this replaces: `minetl add --units` as the recorder, a pin that is a landing root, and
expectations for each facet (facets are layer 2).

### 4. New readers

| Reader | By | Claim, and where it was verified |
|---|---|---|
| `wms`, `wmts` | OWSLib 0.36 | takes a stored document: `WebMapService(url, version, xml=...)`, `WebMapTileService(url, xml=...)`; read in its source, 2026-12-24. That it then makes no request is held by the replay |
| `stac` | `pystac-core` 1.x | reads through a `StacIO` the caller supplies (`read_text`); read in its source. `pystac-client` is for STAC APIs and brings its own HTTP client, so it is not used; `pystac` adds twenty extension packages nothing here reads. On PyPI, 2026-12-24: 1.16.1 is released by the workflow of `stac-utils/pystac` (attested), `pystac` requires it, 7 releases since 2026-05-13, Apache-2.0. OWSLib 0.36.0: the geopython organisation, 73 releases since 2006, BSD-3-Clause |
| Parquet | `pyarrow` | here already |
| Nested XML | `xml.etree`, extending `file_tables.xml_table` | here already |

`arcgis_image` lists items with the service's own `query`, paged by object id as the `arcgis` kind pages. `cog_grid`
reads the publisher's file list, named by an option, and works out each footprint from the `tile` pattern.

### 5. Each kind against the contract, as found

| Kind | Deviation today | Settled by |
|---|---|---|
| all eight | members of the protocol written out in each class; options described in comments that no table shows; `backoff` and `limits` refused by the model that should take them | task 1.1, 1.2 |
| `arcgis` | none further. Nuances: object-id ranges, staged copies, a change marker made weak by an ETag that moves on every request, a study area resolved by the catalogue | stated |
| `wfs` | needs an id on every feature; three options with other names than the shared ones | task 3.3; held for the cutover |
| `ogc_api` | none further. Nuance: geometry is always CRS84 | stated |
| `ckan` | none further. Nuance: `fields` says which of the portal's keys are columns | stated |
| `file` | none further. Nuances: not paged; its validators are kept between runs; a sample reads the whole document | stated |
| `ckan_files` | another lifecycle; `check` cannot run it; left out of the contract suite | task 1.4 |
| `arcgis_image`, `cog_grid` | refuse `pages` and `decode`; left out of `fill`, `check` and the suite | task 2.3 |

### 6. The catalogue pass

One worker takes a set of country files; no two share a host. Each address is asked through `probe`, `discover`, `add`
and `check` only, and the counters of failing hosts are kept in one work folder. A publisher's own data portal
is searched once by its public search address. What was looked at is written in the note with the date.

## Risks

- The frozen pipeline shares `connectors`. Its tests run in the gate, and `test_live_entries.py` holds the entry
  hash and the request hash of each source it reads.
- A pin ages: the publisher changes and the pin does not. That is what `check` against the live service is for.
- `cocoindex-sources` would move listing and fetching into the engine. It is a draft for the owner. It gets its listing,
  fetch and parse from this contract; nothing here caches, schedules or remembers beyond what landing does today.
