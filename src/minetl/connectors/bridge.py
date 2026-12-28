"""The one bridge to the frozen pipeline, which calls `pages`, `decode`, `probe`, `count`, `row_key`, `state` and
`cache` on what `registry.build` gives it. `Bridged` answers them over `units`, `fetch` and `parse`, and holds what
has to last between those calls (the client with its held answers, the resume cache, a sample's cap), so that no kind
holds it. `Kind` inherits it because the frozen pipeline also builds kind classes itself. The rebuild calls none of
it. At the cutover this module is deleted, with the base class of `Kind` and the `limit` of `registry.build`.
"""

from __future__ import annotations

import itertools
from collections.abc import Iterable, Iterator, Mapping
from functools import cached_property
from typing import TYPE_CHECKING, Any, cast

import pyarrow as pa

from minetl.connectors.drive import Body, Getter, Want, aux_bodies, combined, cut, sample_cap, walk
from minetl.connectors.ports import Page, PageCache, Probe
from minetl.core.arrow import without_marks
from minetl.core.errors import ChangedShapeError

if TYPE_CHECKING:
    from minetl.connectors.kind import Kind


class Bridged:
    """Implements `connectors.ports.Connector` over a `Kind`, which is the only class that inherits it."""

    cache: PageCache | None = None
    row_limit: int | None = None  # of a sample, with `max_pages`; set by `limit_rows`, never by a catalogue
    max_pages: int | None = None
    _parsed: Mapping[str, pa.Table] | None = None

    @property
    def kind(self) -> Kind:
        return cast("Kind", self)

    @cached_property
    def get(self) -> Getter:
        return Getter(self.kind.context.http)

    def limit_rows(self, limit: int) -> None:
        """Read only the first `limit` rows of each table: for a local check of a source, never for data that is kept
        (a run that samples says so in its run record and publishes nothing)."""
        self.row_limit, self.max_pages = limit, sample_cap(self.kind, limit)  # the loop stops fetching

    @property
    def state(self) -> Mapping[str, Any]:
        return self.kind.remember(self.get)

    def probe(self) -> Probe:
        return combined(self.kind.mark(self.get))

    def count(self) -> int | None:
        return None if self.row_limit else self.kind.total(self.get)  # the upstream counts the whole

    def row_key(self, table: str) -> str | None:
        parsed = (self._parsed or {}).get(table)
        return self.kind.key_column(table, parsed, list(aux_bodies(self.kind, self.get)))

    def pages(self) -> Iterator[Page]:
        if not self.kind.is_whole:
            raise ChangedShapeError(f"{self.kind.spec.source_id}: a collection is fetched file by file, not as pages")
        yield from walk(self.kind, self.get, Want(cache=self.cache, cap=self.max_pages))

    def decode(self, pages: Iterable[Page]) -> Mapping[str, pa.Table]:
        if not self.kind.is_whole:
            raise ChangedShapeError(f"{self.kind.spec.source_id}: a collection is decoded from its files")
        bodies = (
            Body(table=p.table, data=p.path or p.body, part=p.part, media_type=p.media_type) for p in pages
        )  # one at a time: the pages are consumed as the kind reads them, and only then what goes beside them
        self._parsed = self.kind.parse(itertools.chain(bodies, aux_bodies(self.kind, self.get)))
        # the marks are the source tables' (`core.arrow.added`): what the frozen pipeline writes stays as it was
        plain = {name: without_marks(table) for name, table in self._parsed.items()}
        return cut(plain, self.row_limit) if self.row_limit else plain
