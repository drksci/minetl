from __future__ import annotations

from collections.abc import Iterator
from datetime import datetime
from typing import Protocol

from pydantic import BaseModel, ConfigDict


class Probe(BaseModel):
    """What a cheap request says about the upstream, to decide whether to fetch at all (D141).

    `strong` is true when the fingerprint changes whenever the data does (an edit date); a weak
    fingerprint (a count, a metadata etag) can stay equal while rows change, so a weak source is
    still fetched once per cadence period (SPEC-PIPELINE 4.2).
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
