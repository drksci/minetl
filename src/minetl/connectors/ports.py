from __future__ import annotations

from collections.abc import Iterator
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Protocol

from pydantic import BaseModel, ConfigDict

if TYPE_CHECKING:
    from minetl.connectors.arcgis import LayerInfo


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


class Connector(Protocol):
    """Reads one protocol for one source.

    Contract: `probe()` is cheap and says whether the data changed; `count()` is the number of records
    upstream when the protocol can say; `pages()` yields the response bodies in a stable order.
    Invariants: read-only; never writes outside its own raw path; all traffic goes through the shared
    polite HTTP client. Errors: `TransientError` is retried, `RefusedError` goes up the access ladder
    (D83), `ChangedShapeError` quarantines the source and keeps its last good data. Versioning: per
    connector kind; the source entry's hash is what an edition records.
    """

    def probe(self) -> Probe: ...

    def count(self) -> int | None: ...

    def pages(self) -> Iterator[Page]: ...


class PageCache(Protocol):
    """Pages already received, kept so an interrupted fetch resumes. A cache, not a target state:
    losing it costs only requests."""

    def get(self, key: str) -> bytes | None: ...

    def put(self, key: str, body: bytes) -> None: ...

    def clear(self) -> None: ...


class LayerReader(Connector, Protocol):
    """A connector whose rows are one feature layer: what extraction needs to build a `source/` table from it.

    `layer()` is the layer's own metadata (its field list gives the table's schema); `pages()` gives the rows with
    their attributes; `geometry_pages()` gives geometry for rows whose pages came without it (empty unless the layer
    is gappy). `digest` and `etag` are what the memo state keeps between runs, `cache` is set by the extractor.
    """

    cache: PageCache | None

    @property
    def digest(self) -> str | None: ...

    @property
    def etag(self) -> str | None: ...

    def layer(self) -> LayerInfo: ...

    def geometry_pages(self) -> Iterator[Page]: ...


class BucketReader(Protocol):
    """A bucket that can hand over a file by its path (`services/hf.py` adapts a Hugging Face bucket)."""

    def download(self, path: str, dest: Path) -> None:
        """Write the file at `path` to `dest`. A missing file raises `UpstreamError`."""
        ...
