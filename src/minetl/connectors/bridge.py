"""The one bridge to the frozen pipeline, which calls `pages`, `decode`, `probe`, `count`, `row_key`, `state` and
`cache` on a connector. It answers them over `units`, `fetch` and `parse`, and holds what has to last between those
calls (the client with its held answers, the resume cache, a sample's cap), so that no kind holds it. It is deleted at
the cutover.
"""

from __future__ import annotations

import itertools
from collections.abc import Iterable, Iterator, Mapping
from pathlib import Path
from typing import TYPE_CHECKING, Any, ClassVar, cast

import pyarrow as pa

from minetl.connectors.drive import AUX, Body, Getter, request_key, walk
from minetl.connectors.ports import Page, PageCache, Probe
from minetl.core.errors import ChangedShapeError
from minetl.core.http import HttpClient

if TYPE_CHECKING:
    from minetl.connectors.kind import Kind


class Bridged:
    """Implements `connectors.ports.Connector` over a `Kind`, which is the only class that inherits it."""

    cache: PageCache | None = None
    max_pages: int | None = None  # a sample's cap, set by `registry.Sampled`, never by a catalogue

    spools: ClassVar[bool] = False  # its bodies can be files on disk
    stops_a_sample: ClassVar[bool] = True

    get: Getter

    def _bridge(self, http: HttpClient) -> None:
        self.get = Getter(http)
        self._parsed: Mapping[str, pa.Table] = {}

    @property
    def kind(self) -> Kind:
        return cast("Kind", self)

    def spool_into(self, folder: Path) -> bool:
        if not self.spools:
            return False
        self.get.folder = folder
        return True

    @property
    def state(self) -> Mapping[str, Any]:
        return self.kind.remember(self.get)

    def probe(self) -> Probe:
        return combined(self.kind.mark(self.get))

    def count(self) -> int | None:
        return self.kind.total(self.get)

    def row_key(self, table: str) -> str | None:
        return self.kind.key_column(table, self._parsed.get(table), list(self._aux()))

    def pages(self) -> Iterator[Page]:
        if not self.kind.is_whole:
            raise ChangedShapeError(f"{self.kind.spec.source_id}: a collection is fetched file by file, not as pages")
        yield from walk(self.kind, self.get, cache=self.cache, cap=self.max_pages)

    def decode(self, pages: Iterable[Page]) -> Mapping[str, pa.Table]:
        if not self.kind.is_whole:
            raise ChangedShapeError(f"{self.kind.spec.source_id}: a collection is decoded from its files")
        bodies = (
            Body(table=p.table, data=p.path or p.body, part=p.part, media_type=p.media_type) for p in pages
        )  # one at a time: the pages are consumed as the kind reads them, and only then what goes beside them
        self._parsed = self.kind.parse(itertools.chain(bodies, self._aux()))
        return self._parsed

    def _aux(self) -> Iterator[Body]:
        for ask in self.kind.aux():
            yield Body(table=request_key(ask.url, ask.params), data=self.get(ask).body, part=AUX)


def combined(marks: Mapping[str, Probe]) -> Probe:
    """The one change marker of a source, from the marker of each of its tables."""
    if not marks:
        return Probe()
    if len(marks) == 1:
        return next(iter(marks.values()))
    modified = [p.modified_at for p in marks.values() if p.modified_at is not None]
    return Probe(
        fingerprint=";".join(f"{n}={p.fingerprint}" for n, p in sorted(marks.items())),
        modified_at=max(modified) if modified else None,
        strong=all(p.strong for p in marks.values()),
    )
