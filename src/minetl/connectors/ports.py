from __future__ import annotations

import csv
import re
import threading
from collections.abc import Container, Iterable, Iterator, Mapping
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import StrEnum
from pathlib import Path
from typing import Annotated, Any, Protocol

import certifi
import numpy as np
import pyarrow as pa
import shapely
from pydantic import BaseModel, ConfigDict, Field
from pyproj import CRS
from pyproj.exceptions import CRSError

from minetl.connectors.mirrored import Part, Storage
from minetl.core.errors import ChangedShapeError
from minetl.core.http import HttpClient
from minetl.core.objects import ObjectStore


class Probe(BaseModel):
    """What a cheap request says about the upstream, to decide whether to fetch at all (D141).

    `strong` is true when the fingerprint changes whenever the data does (an edit date); a weak
    fingerprint (a count, a metadata etag) can stay equal while rows change, so a weak source is
    still fetched once per cadence period (PIPELINE 4.2).
    """

    model_config = ConfigDict(frozen=True)

    fingerprint: str | None = None  # an etag, a hash or an edit date; equal fingerprints mean unchanged
    modified_at: datetime | None = None
    strong: bool = False


DATA = "data"  # the one table of a source whose publisher names none
JSON = "application/json"
GEOJSON = "application/geo+json"
# What the publisher says of a column, as metadata of the Arrow field.
FIELD_ALIAS = "alias"
FIELD_DESCRIPTION = "description"
FIELD_CODES = "codes"  # a JSON list of `{code, name}`
WGS84 = "EPSG:4326"  # of what a protocol fixes to longitude and latitude


# beside `FormatOptions`, not in `file.py`: the readers that `file.py` imports name them too
class Format(StrEnum):
    """What the `file` kind reads: the values of its `options.format`."""

    CSV = "csv"
    GEOJSON = "geojson"
    XML = "xml"
    SPARQL_JSON = "sparql_json"
    OSM_PBF = "osm_pbf"
    MDB = "mdb"
    GPKG = "gpkg"
    KML = "kml"
    SHAPEFILE = "shapefile"
    GDB = "gdb"
    PARQUET = "parquet"


class Page(BaseModel):
    """One response body exactly as served. Raw is kept byte for byte and addressed by its hash. A connector told to
    spool (`Kind.spools`) gives a `path` that holds the body, and leaves `body` empty."""

    model_config = ConfigDict(frozen=True)

    index: int
    body: bytes = b""
    path: Path | None = None
    media_type: str
    table: str = DATA  # which of the source's tables the page belongs to
    part: str = Part.ROWS  # or `GEOMETRY`, for a window of geometry that completes pages already given


def own_name(name: str, taken: Container[str]) -> str:
    """The name a column of ours is written under: `name`, or `minetl_<name>` while the publisher has a column of that
    name (`taken`). The publisher's column keeps its name and values."""
    while name in taken:
        name = f"minetl_{name}"
    return name


def geometry_column(schema: pa.Schema) -> str | None:
    """The geometry column a reader added (see `own_name`): the binary `geometry_wkb` with the most prefixes."""
    ours = (f.name for f in schema if re.fullmatch("(minetl_)*geometry_wkb", f.name) and pa.types.is_binary(f.type))
    return max(ours, key=len, default=None)


def require_crs(stored: object, crs: str, what: str) -> None:
    """Refuse `what` when the CRS it states is not the entry's, or it states none: nothing is reprojected."""
    if not stored:
        raise ChangedShapeError(f"{what} has no stated CRS, not the entry's {crs}")
    try:
        found = CRS.from_user_input(stored)
    except CRSError:
        raise ChangedShapeError(f"{what} is in {str(stored)[:80]!r}, a CRS that is not known") from None
    if not found.equals(CRS.from_user_input(crs), ignore_axis_order=True):
        raise ChangedShapeError(f"{what} is in {found.name}, not the entry's {crs}")


def require_shapes_in(shapes: pa.ChunkedArray[Any], crs: str, what: str) -> None:
    """Refuse `what` when not one of its shapes can lie in the CRS: every coordinate of a projected one is a number of
    degrees, or none of a geographic one is. A shape at 0, 0 says nothing. It stops at the first shape that can."""
    found = CRS.from_user_input(crs)
    if not (found.is_projected or found.is_geographic):
        return
    east, is_told = 360 if found.is_geographic else 180, False
    for start in range(0, len(shapes), 10_000):
        some = shapes.slice(start, 10_000).drop_null().to_numpy()
        bounds = shapely.bounds(shapely.from_wkb(some, on_invalid="ignore"))
        bounds = np.abs(bounds[np.isfinite(bounds).all(axis=1) & bounds.any(axis=1)])
        in_degrees = (bounds <= (east, 90, east, 90)).all(axis=1)
        if (in_degrees if found.is_geographic else ~in_degrees).any():
            return
        is_told = is_told or len(bounds) > 0
    if is_told:
        raise ChangedShapeError(f"{what} has no coordinate that can be in {crs}, the CRS it is said to be in")


_CSV_LIMIT = threading.Lock()


def allow_field_size(size: int) -> None:
    """Let `csv` read a field as long as `size`, the body's own. The limit is the process's and readers may run in
    threads, so it is only ever raised."""
    with _CSV_LIMIT:
        if size > csv.field_size_limit():
            csv.field_size_limit(size)


class Options(BaseModel):
    """What the `options:` model of every kind is built on. A key a kind does not declare is refused.

    An option that more than one kind has is declared once, on one of the groups below. A kind takes only the groups it
    honours, so no kind accepts a key that does nothing. Values are in the service's own language."""

    model_config = ConfigDict(frozen=True, extra="forbid", use_attribute_docstrings=True)


class PagedOptions(Options):
    page_size: int
    """Records a request asks for; each kind states its own default."""


class HalvingOptions(PagedOptions):
    min_page_size: int = 100
    """A failing page is halved down to this."""


class FilteredOptions(Options):
    where: str | None = None
    """The service's own filter."""


class OrderedOptions(Options):
    order_by: str | None = None
    """The field the service sorts by."""


class FormatOptions(Options):
    format: str | None
    """The format asked for, or read; each kind states its own default, or none."""


class LayeredOptions(Options):
    layers: tuple[str, ...] = ()
    """The layers the entry reads, by the service's names, a row or a table each; each kind says what none means."""


class EnvelopedOptions(Options):
    envelopes: tuple[tuple[float, float, float, float], ...] = ()
    """Lon/lat boxes: only what touches one is read."""


class ViewOptions(BaseModel):
    """Elevation views on a fixed grid of projected square tiles, for every site (`minetl capture-views`); the keys of
    `options.views` of any raster source that serves them."""

    model_config = ConfigDict(frozen=True, extra="forbid", use_attribute_docstrings=True)

    cell: float = 5.0
    """Projected units a pixel (Web Mercator: about 4.5 m of ground in Queensland)."""
    tile_px: int = 384
    """Pixels a tile side; tiles are keyed by their grid index, so a tile is fetched once."""
    window_px: int | None = None
    """Pixels of this grid a site's window spans; unset: the capture's own window."""
    native_m: float | None = None
    """Ground metres of the source's own samples, when coarser than the scene's cell."""
    beyond: str | None = None
    """Capture only for sites whose window this finer source's held tiles do not cover."""


class ViewedOptions(Options):
    views: ViewOptions | None = None
    """Set when the service also serves the per-site elevation views."""


@dataclass(frozen=True)
class Backoff:
    """How hard to try a publisher. The defaults suit a public government server; `backoff` of a catalogue entry
    overrides single values. A refusal or a changed shape is never retried."""

    __pydantic_config__ = ConfigDict(extra="forbid")

    attempts: Annotated[int, Field(ge=1)] = 5  # the most times one request is sent
    first_delay_s: float = 2.0
    max_delay_s: float = 120.0
    retry_after_cap_s: float = 600.0  # a server's Retry-After is honoured up to this
    timeout_s: float = 120.0
    breaker_after: int = 3  # failed runs in a row before a source is tried less often (S7)
    breaker_max_wait_s: float = 86_400.0

    @staticmethod
    def of(overrides: Mapping[str, Any] | None) -> Backoff:
        return Backoff(**dict(overrides or {}))

    def client_arguments(self) -> dict[str, Any]:
        """The keyword arguments of `services.http.Client` that say the same thing."""
        return {
            "retries": self.attempts - 1,
            "backoff": self.first_delay_s,
            "max_backoff": self.max_delay_s,
            "retry_after_cap": self.retry_after_cap_s,
            "timeout": self.timeout_s,
            # some publishers chain to roots a machine's own store lacks (D173); added to it, never in its place
            "ca_files": (certifi.where(),),
        }


@dataclass(frozen=True)
class Limits:
    """How much of this machine a source may use at once; `limits` of a catalogue entry overrides single values."""

    __pydantic_config__ = ConfigDict(extra="forbid")

    max_scratch_bytes: int = 2 * 1024**3  # on disk for what waits to be stored; past it, error class `resource`


ALWAYS = timedelta(0)  # due whenever a run is started, and asked once in it
ONCE = timedelta(days=36_500)  # never by the clock: when a person says so, or the entry asks for something else
CADENCE = {
    "always": ALWAYS,
    "daily": timedelta(days=1),
    "weekly": timedelta(days=7),
    "monthly": timedelta(days=30),
    "semi-annual": timedelta(days=182),
    "annual": timedelta(days=365),
    "one-off": ONCE,
    "frozen": ONCE,
}


def period_of(cadence: str) -> timedelta:
    """The time between two fetches; a cadence with no known period is asked weekly. Its first word says which it is:
    `one-off (2012)` is one-off."""
    return CADENCE.get(cadence.partition(" ")[0], CADENCE["weekly"])


class SourceSettings(BaseModel):
    """The settings every source has, whatever its kind: the one declaration of them, and their validation."""

    model_config = ConfigDict(frozen=True, extra="forbid", use_attribute_docstrings=True)

    kind: str
    """A connector kind (`connectors/registry.py`): a protocol, never a source."""
    url: str
    """The publisher's address the kind reads."""
    options: dict[str, Any] = {}
    """The kind's own keys, validated by its `Options` model."""
    storage: Storage | None = None
    """Whether the bytes are kept, only pointed to, or never stored; unset: the kind's default."""
    cadence: str = "weekly"
    """How often the publisher changes it, in its words; one with no known period is asked weekly, and `one-off` and
    `frozen` are not asked again by themselves."""
    crs: str | None = None
    """"EPSG:4283": the CRS geometry is asked for and kept in."""
    backoff: Backoff = Backoff()
    """How hard to try the publisher."""
    limits: Limits = Limits()
    """How much of this machine the source may use at once."""


class ConnectorSpec(SourceSettings):
    """What a connector kind is built from: a source's settings and its id."""

    source_id: str


@dataclass(frozen=True)
class ConnectorContext:
    """What a connector is handed: the one HTTP client and the staging store (pinned copies, D83), and what it
    remembered from the last run."""

    http: HttpClient
    staging: ObjectStore
    known: Mapping[str, Any] = field(default_factory=lambda: {})  # the connector's `state` from the last run
    sample: int | None = None  # a sample wants no more features of a layer than this
    halves_short: bool = False  # an answer with fewer rows than were asked for is asked for in halves (the rebuild)


class Connector(Protocol):
    """Reads one protocol for one source (PLATFORM 3.2).

    Contract: `probe()` is cheap and says whether the data changed; `count()` is the number of records
    upstream when the protocol can say; `pages()` yields the response bodies as served, in a stable order (this is
    raw); `decode(pages)` turns them into the source's tables (`name -> table`, geometry as the one column
    `geometry_wkb`). Invariants: read-only; never writes outside its own raw path; all traffic goes through the shared
    polite HTTP client. Errors: `TransientError` is retried, `RefusedError` goes up the access ladder
    (D83), `ChangedShapeError` quarantines the source and keeps its last good data. Versioning: per
    connector kind; the source entry's hash is what an edition records.
    `state` is what to remember between runs (etags); `row_key(table)` names the column the service guarantees
    unique, for the duplicate check; `cache` is set by the extractor so an interrupted fetch resumes.
    """

    cache: PageCache | None

    @property
    def state(self) -> Mapping[str, Any]: ...

    def row_key(self, table: str) -> str | None: ...

    def probe(self) -> Probe: ...

    def count(self) -> int | None: ...

    def pages(self) -> Iterator[Page]: ...

    def decode(self, pages: Iterable[Page]) -> Mapping[str, pa.Table]: ...


UNFINISHED_FOR_S = 12 * 3600.0  # how long an unfinished fetch goes on from what it has, when its marker proves nothing


class PageCache(Protocol):
    """Pages already received, kept so an interrupted fetch resumes. A cache, not a target state:
    losing it costs only requests."""

    def get(self, key: str) -> bytes | None: ...

    def put(self, key: str, body: bytes) -> None: ...

    def clear(self) -> None: ...
