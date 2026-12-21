from __future__ import annotations

from typing import Protocol

from minetl.core.ids import Urn


class Source(Protocol):
    """A catalogue entry: who publishes the data, under what licence, how often, and how to read it.

    Contract: an entry names its publisher, licence, cadence, connector kind and mapping, and has a
    stable machine id (`urn` is derived from it). Invariants: every row traces to exactly one source
    and one retrieval. Errors: a source fails alone; the last good data of the others is untouched.
    Versioning: `content_hash()` is recorded in each edition, so a changed entry is a visible change.
    """

    @property
    def urn(self) -> Urn: ...

    @property
    def publisher(self) -> str: ...

    @property
    def licence(self) -> str | None: ...

    @property
    def cadence(self) -> str: ...

    @property
    def connector_kind(self) -> str: ...

    def content_hash(self) -> str: ...
