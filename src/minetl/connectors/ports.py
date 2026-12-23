from __future__ import annotations

import csv
import re
import threading
from collections.abc import Container, Iterable, Iterator, Mapping
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from pathlib import Path
from typing import Any, Protocol

import certifi
import pyarrow as pa
from pydantic import BaseModel, ConfigDict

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


class Page(BaseModel):
    """One response body exactly as served. Raw is kept byte for byte and addressed by its hash. A connector told to
    spool (`spool_into`) gives a `path` that holds the body, and leaves `body` empty."""

    model_config = ConfigDict(frozen=True)

    index: int
    body: bytes = b""
    path: Path | None = None
    media_type: str
    table: str = "data"  # which of the source's tables the page belongs to
    part: str = "rows"  # `rows`, or `geometry` for a window of geometry that completes pages already given


def spool_into(connector: object, folder: Path) -> bool:
    """Tell a connector that can to download into `folder` and read pages from files; False for one that cannot."""
    take = getattr(connector, "spool_into", None)
    return bool(take and take(folder))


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


class Storage(StrEnum):
    """Whether a source's bytes are kept, only pointed to, or never stored. The values are
    `contracts.types.Storage`'s, which live code may not import (a change there starts no edition);
    `test_connector_contract.py` holds the two equal."""

    KEEP = "keep"
    REFERENCE = "reference"
    NEVER = "never"


@dataclass(frozen=True)
class Backoff:
    """How hard to try a publisher. The defaults suit a public government server; `backoff` of a catalogue entry
    overrides single values. A refusal or a changed shape is never retried."""

    __pydantic_config__ = ConfigDict(extra="forbid")

    attempts: int = 5
    first_delay_s: float = 2.0
    max_delay_s: float = 120.0
    retry_after_cap_s: float = 600.0  # a server's Retry-After is honoured up to this
    timeout_s: float = 120.0
    pause_s: float = 0.5  # between two requests to one host
    breaker_after: int = 3  # failed runs in a row before a source is tried less often (S7)
    breaker_max_wait_s: float = 86_400.0

    @staticmethod
    def of(overrides: Mapping[str, Any] | None) -> Backoff:
        return Backoff(**dict(overrides or {}))

    def client_arguments(self) -> dict[str, Any]:
        """The keyword arguments of `services.http.Client` that say the same thing."""
        return {
            "retries": self.attempts,
            "backoff": self.first_delay_s,
            "max_backoff": self.max_delay_s,
            "retry_after_cap": self.retry_after_cap_s,
            "timeout": self.timeout_s,
            "pause": self.pause_s,
            # some publishers chain to roots a machine's own store lacks (D173); added to it, never in its place
            "ca_files": (certifi.where(),),
        }


@dataclass(frozen=True)
class Limits:
    """How much of a publisher and of this machine a source may use at once. `None` means automatic: the base starts
    from the server's stated limit and a polite default and, from S7, tunes within the ceilings from the run rows.
    A value set in the catalogue (`limits`) turns tuning off for that key only. No connector sets its own.
    """

    __pydantic_config__ = ConfigDict(extra="forbid")

    requests_per_host: int | None = None  # concurrent requests; automatic starts at DEFAULT_REQUESTS_PER_HOST
    page_rows: int | None = None  # rows a request; a unit may take several requests, so this never moves a boundary
    buffer_units: int = 2  # units waiting between fetch and store: the bound on bodies held in memory
    max_scratch_bytes: int = 2 * 1024**3  # on disk for what waits to be stored; past it, error class `resource`
    cpu_workers: int | None = None

    @staticmethod
    def of(overrides: Mapping[str, Any] | None) -> Limits:
        return Limits(**dict(overrides or {}))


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
    """How often the publisher changes it, in its words; one with no known period is asked weekly."""
    crs: str | None = None
    """"EPSG:4283": the CRS geometry is asked for and kept in."""
    backoff: Backoff = Backoff()
    """How hard to try the publisher."""
    limits: Limits = Limits()
    """How much of the publisher and of this machine the source may use at once."""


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


class PageCache(Protocol):
    """Pages already received, kept so an interrupted fetch resumes. A cache, not a target state:
    losing it costs only requests."""

    def get(self, key: str) -> bytes | None: ...

    def put(self, key: str, body: bytes) -> None: ...

    def clear(self) -> None: ...
