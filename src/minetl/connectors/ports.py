from __future__ import annotations

from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Protocol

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
    """One response body exactly as served. Raw is kept byte for byte and addressed by its hash."""

    model_config = ConfigDict(frozen=True)

    index: int
    body: bytes
    media_type: str
    table: str = "data"  # which of the source's tables the page belongs to
    part: str = "rows"  # `rows`, or `geometry` for a window of geometry that completes pages already given


class ConnectorSpec(BaseModel):
    """What a connector kind is built from: the part of a catalogue entry that says how to read the source."""

    model_config = ConfigDict(frozen=True)

    source_id: str
    kind: str
    url: str
    crs: str | None = None  # "EPSG:4283": the CRS geometry is asked for and kept in
    options: Mapping[str, Any] = {}  # the kind's own keys, validated by its `Options` model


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
