"""A fetch that ends with fewer records than the publisher counts is not a table: every kind that has a count."""

from __future__ import annotations

# pyright: reportUnknownVariableType=false, reportUnknownArgumentType=false
# (the pages are JSON)
import asyncio
import json
import re
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any, cast

import pytest
from fakes import recorded_features

from minetl.connectors import registry
from minetl.connectors.kind import Kind
from minetl.core.errors import ChangedShapeError
from minetl.core.http import HttpResponse
from minetl.landing.connector import adapter_of
from minetl.landing.land import ShortFetchError, land
from minetl.landing.ports import PLAIN, Drive, Snapshot
from minetl.landing.raw import StoreRaw
from minetl.store.files import FsFiles
from rebuild.serving import CASES, adapter, resuming

LAST_ID = recorded_features()[-1]["attributes"]["objectid"]


def _id(item: dict[str, Any]) -> object:
    return cast("dict[str, Any]", item.get("attributes") or {}).get("objectid") or item.get("id")


# kind -> whether a request asks for its count, and the id of the last record of a table
COUNTED: dict[str, tuple[Callable[[Mapping[str, Any]], bool], object]] = {
    "arcgis": (lambda p: "returnCountOnly" in p, LAST_ID),
    "ogc_api": (lambda p: str(p.get("limit")) == "1", 3),
    "wfs": (lambda p: p.get("resultType") == "hits", "mines.5"),
    "ckan": (lambda p: str(p.get("rows")) == "0", "id-cr4"),
}
_COUNT = re.compile(rb'(numberMatched"?\s*[=:]\s*"?|"count":\s*)(\d+)')


class Publisher:
    """The kind's fake, which can leave out its last record while it goes on counting it."""

    def __init__(self, kind: str) -> None:
        self.fake = cast("Any", CASES[kind].serve())
        self.is_count, self.last = COUNTED[kind]
        self.leaves_out = False
        self.count_after: bytes | None = None  # what a count says once a page came short; None: as before
        self.count_always: bytes | None = None
        self.names_ids = "objectid" if kind == "arcgis" else None  # as every ArcGIS server's page does
        self.counts = self.pages = 0
        self._came_short = False
        self.repeats = False  # its last record is its first one again
        self.has_ids = True
        self._first: Any = None

    def stats(self) -> Mapping[str, Any]:
        return {}

    def get(
        self, url: str, params: Mapping[str, str | int] | None = None, *, to: Path | None = None, **kw: Any
    ) -> HttpResponse:
        """With `to` the body is written there, as the client does."""
        reply = self._answer(url, params, **kw)
        if to is None or reply.status != 200:
            return reply
        to.write_bytes(reply.body)
        return reply._replace(body=b"")

    def _answer(self, url: str, params: Mapping[str, str | int] | None, **kw: Any) -> HttpResponse:
        reply: HttpResponse = self.fake.get(url, params, **kw)
        if self.is_count(params or {}):
            self.counts += 1
            said = self.count_always or (self.count_after if self._came_short else None)
            if said is None:
                return reply
            body = reply.body.replace(b"<wfs:FeatureCollection", b'<wfs:FeatureCollection xmlns:wfs="urn:wfs"')
            return reply._replace(body=_COUNT.sub(rb"\g<1>" + said, body))
        if not reply.body.startswith(b"{"):
            return reply
        page = json.loads(reply.body)
        holder = page if "features" in page else page.get("result") or {}
        name = "features" if "features" in page else "results"
        if not isinstance(holder.get(name), list):
            return reply
        self.pages += 1
        kept = [i for i in holder[name] if not (self.leaves_out and _id(i) == self.last)]
        if self.repeats:
            self._first = self._first or kept[0]
            kept = [self._first if _id(i) == self.last else i for i in kept]
        if not self.has_ids:
            kept = [{**i, "id": None} for i in kept]
        self._came_short |= len(kept) < len(holder[name])
        body = page | {name: kept} if holder is page else page | {"result": holder | {name: kept}}
        if self.names_ids is not None:
            body["objectIdFieldName"] = self.names_ids
        return reply._replace(body=json.dumps(body).encode())


def _plain(_: StoreRaw) -> Drive:
    return PLAIN


def _land(kind: str, http: Publisher, raw: StoreRaw, drive: Callable[[StoreRaw], Drive] = _plain) -> Snapshot:
    return asyncio.run(land(adapter(CASES[kind].spec, http), raw, drive(raw)))


def _raw(folder: Path) -> StoreRaw:
    return StoreRaw(FsFiles(f"file://{folder / 'store'}"), folder / "work")


@pytest.mark.parametrize("kind", COUNTED)
def test_a_fetch_short_of_the_publishers_count_keeps_the_last_snapshot(tmp_path: Path, kind: str) -> None:
    raw, http = _raw(tmp_path), Publisher(kind)
    whole = _land(kind, http, raw)
    asked = http.counts
    http.leaves_out = True
    with pytest.raises(ShortFetchError, match=r"\d+ of the \d+ records"):
        _land(kind, http, raw)
    assert http.counts == asked * 3, "once for the marker, as before, and once more before it fails"
    source = CASES[kind].spec.source_id
    assert asyncio.run(raw.snapshot(source)) == whole and not raw.scratch(source).exists()


@pytest.mark.parametrize("drive", [_plain, resuming])
@pytest.mark.parametrize("kind", COUNTED)
def test_the_pages_of_a_short_fetch_are_asked_for_again(
    tmp_path: Path, kind: str, drive: Callable[[StoreRaw], Drive]
) -> None:
    """Though the change marker is the same as before."""
    raw, http = _raw(tmp_path), Publisher(kind)
    http.leaves_out = True
    with pytest.raises(ShortFetchError):
        _land(kind, http, raw, drive)
    http.leaves_out, http.pages = False, 0
    found = _land(kind, http, raw, drive)
    fresh = Publisher(kind)
    whole = _land(kind, fresh, _raw(tmp_path / "other"))
    assert http.pages == fresh.pages and [u.sha256 for u in found.units] == [u.sha256 for u in whole.units]


@pytest.mark.parametrize("kind", ["ogc_api", "wfs"])
def test_a_record_sent_twice_is_refused_by_its_id_and_cannot_be_told_without_one(tmp_path: Path, kind: str) -> None:
    http = Publisher(kind)
    http.repeats = True
    raw, reader = _raw(tmp_path), adapter(CASES[kind].spec, http)

    def rows() -> int:
        async def bodies() -> Any:
            found = await land(reader, raw, PLAIN)
            return reader.parse([(u, await raw.open(reader.source, u)) for u in found.stored])

        return max(table.num_rows for table in asyncio.run(bodies()).values())

    with pytest.raises(ChangedShapeError):
        rows()
    http.has_ids = False
    assert rows() == {"ogc_api": 3, "wfs": 5}[kind]


@pytest.mark.parametrize("kind", COUNTED)
def test_a_table_that_shrank_while_it_was_read_is_whole(tmp_path: Path, kind: str) -> None:
    http = Publisher(kind)
    http.leaves_out, http.count_after = True, b"1"
    assert _land(kind, http, _raw(tmp_path)).units


@pytest.mark.parametrize("kind", COUNTED)
def test_a_count_lower_than_what_arrived_is_no_fault(tmp_path: Path, kind: str) -> None:
    http = Publisher(kind)
    http.count_always = b"1"
    asked = http.counts
    assert _land(kind, http, _raw(tmp_path)).units and http.counts > asked


@pytest.mark.parametrize("kind", ["ogc_api", "wfs"])
def test_a_publisher_that_gives_no_number_is_not_checked(tmp_path: Path, kind: str) -> None:
    http = Publisher(kind)
    http.leaves_out, http.count_always = True, b"null" if kind == "ogc_api" else b"unknown"
    assert _land(kind, http, _raw(tmp_path)).units


def test_an_arcgis_layer_whose_features_have_no_ids_is_not_checked(tmp_path: Path) -> None:
    http = Publisher("arcgis")
    http.leaves_out, http.names_ids = True, "no_such_field"
    assert _land("arcgis", http, _raw(tmp_path)).units


def test_a_sample_is_not_held_to_the_count_of_the_whole(tmp_path: Path) -> None:
    lands = adapter_of(CASES["arcgis"].spec, cast("Any", Publisher("arcgis")), cast("Any", None), limit=1)
    assert asyncio.run(land(lands, _raw(tmp_path), PLAIN, is_complete=False)).units


def test_every_kind_that_has_a_count_says_how_many_records_a_page_holds() -> None:
    kinds = registry.registered().items()
    assert {name for name, kind in kinds if kind.total is not Kind.total} == set(COUNTED)
    assert {name for name, kind in kinds if kind.records is not Kind.records} == set(COUNTED)
