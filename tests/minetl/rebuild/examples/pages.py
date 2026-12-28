"""The `example_pages` connector kind: a register that answers `GET <url>?offset=0&limit=100` with a page of records.

{"total": 5, "records": [{"id": 1, "name": "Alma", "lon": 145.1, "lat": -17.2}]}
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import replace
from typing import Any

import pyarrow as pa

from minetl.connectors.drive import json_answer
from minetl.connectors.kind import Ask, Body, Get, Paged, Traits, Unit
from minetl.connectors.mirrored import Storage
from minetl.connectors.ports import DATA, JSON, HalvingOptions, Probe
from minetl.connectors.registry import connector
from minetl.core.errors import ChangedShapeError, TransientError


class ExamplePagesOptions(HalvingOptions):
    """The keys of `options:` this connector reads. Any other key is refused."""

    page_size: int = 100
    """Records a page (`limit`), at most what the server allows; a page that keeps failing is retried at half the size."""
    region: str | None = None
    """Only the records of this region."""


def _page(body: bytes) -> dict[str, Any]:
    """A page, or an error that says what came instead: an error document is never stored as data."""
    page = json_answer(body, "a page of the register is cut short")
    if not isinstance(page, dict) or "records" not in page:
        raise ChangedShapeError("the answer has no `records`")
    return page  # pyright: ignore[reportUnknownVariableType]


@connector("example_pages")
class ExamplePages(Paged):
    """The records of the example register, a page at a time."""

    traits = Traits(storage=(Storage.KEEP, Storage.NEVER))
    Options = ExamplePagesOptions
    options: ExamplePagesOptions

    def _ask(self, offset: int, limit: int, *, hold: bool = False) -> Ask:
        params: dict[str, str | int] = {"offset": offset, "limit": limit}
        if self.options.region:
            params["region"] = self.options.region
        return Ask(self.spec.url, params, hold=hold)

    # what is there: one table, named by its first page
    def units(self, get: Get) -> Iterable[Unit]:
        yield Unit(DATA, "000000", self._ask(0, self.options.page_size), JSON, cached=True)

    # check a page, and name the one after it
    def after(self, unit: Unit, body: bytes) -> Unit | None:
        params = unit.ask.params or {}
        offset, limit = int(params["offset"]), int(params["limit"])
        came = len(_page(body)["records"])
        if came < limit:  # a short page is the last one
            return None
        return replace(unit, key=f"{offset + came:06d}", ask=self._ask(offset + came, limit))

    # a page that keeps failing: the same one, at half the size
    def smaller(self, unit: Unit, error: Exception) -> Unit | None:
        return self.halved(unit, "limit") if isinstance(error, TransientError) else None

    # has it changed? a count can stay equal while a record changes, so it is a weak marker
    def mark(self, get: Get) -> Mapping[str, Probe]:
        return {DATA: Probe(fingerprint=f"count:{self.total(get)}", strong=False)}

    # did all of it come? the publisher's count, and the ids a page holds, so that one sent twice hides no other
    def total(self, get: Get) -> int | None:
        return _page(get(self._ask(0, 1, hold=True)).body).get("total")

    def records(self, body: Body) -> frozenset[int]:
        return frozenset(record["id"] for record in _page(body.read())["records"])

    # stored pages into tables, with no request: every field of every record, as the publisher named it
    def parse(self, bodies: Iterable[Body]) -> Mapping[str, pa.Table]:
        rows = [record for body in bodies for record in _page(body.read())["records"]]
        names = dict.fromkeys(name for row in rows for name in row)
        return {DATA: pa.table({name: [row.get(name) for row in rows] for name in names})}
