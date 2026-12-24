"""An ArcGIS server that leaves rows out of an answer and does not say so: the page or window is asked for in halves."""

from __future__ import annotations

import asyncio
import json
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any, cast

import pytest
from fakes import FakeArcgis, make_connector
from test_minetl_arcgis_gappy import GappyArcgis

from minetl.connectors.ports import ConnectorSpec
from minetl.core.errors import ChangedShapeError
from minetl.core.http import HttpResponse
from minetl.landing.land import ShortFetchError, land
from minetl.landing.ports import PLAIN, Drive, Snapshot
from minetl.landing.raw import StoreRaw
from minetl.store.files import FsFiles
from rebuild.serving import CASES, adapter, resuming

SOURCE = CASES["arcgis"].spec


class Quiet(GappyArcgis):
    """A layer of `n` rows. An answer with geometry holds the first `most` rows alone, and never those in `lost`; an
    answer without geometry never those in `gone`. Nothing says that any are missing; with `is_silent`, nor does a page
    say that others follow it."""

    def __init__(
        self,
        n: int,
        *,
        most: int = 10**6,
        lost: tuple[int, ...] = (),
        gone: tuple[int, ...] = (),
        is_silent: bool = False,
    ) -> None:
        super().__init__(n, range(0))
        self.is_silent = is_silent
        self.most, self.lost, self.gone = most, lost, gone

    def _query(self, params: dict[str, str | int]) -> HttpResponse:
        if "objectIds" in params:
            self.queries.append(dict(params))
            asked = {int(i) for i in str(params["objectIds"]).split(",")}
            found = [f for f in self.features if f["attributes"]["objectid"] in asked]
            return self._left_out(self._reply({"features": found}), is_whole=True)
        if "resultOffset" not in params:
            reply = super()._query(params)
            if params.get("returnIdsOnly") or params.get("returnCountOnly"):
                return reply
            return self._left_out(reply, is_whole=params["returnGeometry"] == "true")
        self.queries.append(dict(params))
        return self._left_out(FakeArcgis._query(self, params), is_whole=True)

    def _left_out(self, reply: HttpResponse, *, is_whole: bool) -> HttpResponse:
        page = cast("dict[str, Any]", json.loads(reply.body))
        left = self.lost if is_whole else self.gone
        rows = [f for f in page["features"] if f["attributes"]["objectid"] not in left]
        page["features"] = rows[: self.most] if is_whole else rows
        if self.is_silent:
            page.pop("exceededTransferLimit", None)
        return self._reply({**page, "objectIdFieldName": "objectid"})

    @property
    def geometry(self) -> list[tuple[int, int]]:
        """The windows of object ids asked for."""
        asked = [q for q in self.queries if q.get("returnGeometry") == "true" and "AND" in str(q["where"])]
        return [cast("tuple[int, int]", tuple(map(int, re.findall(r"\d+", str(q["where"]))[:2]))) for q in asked]


def _spec(**options: Any) -> ConnectorSpec:
    return SOURCE.model_copy(update={"options": {"min_page_size": 1, **options}})


PAGED = _spec(page_size=8)
GAPPY = _spec(page_size=8, gappy=True, geometry_window=16)


def _plain(_: StoreRaw) -> Drive:
    return PLAIN


def _land(spec: ConnectorSpec, http: Quiet, folder: Path, drive: Callable[[StoreRaw], Drive] = _plain) -> Any:
    raw = StoreRaw(FsFiles(f"file://{folder / 'store'}"), folder / "work")
    lands = adapter(spec, http)

    async def go() -> Any:
        found: Snapshot = await land(lands, raw, drive(raw))
        return lands.parse([(u, await raw.open(lands.source, u)) for u in found.stored])["data"]

    return asyncio.run(go())


@pytest.mark.parametrize("is_silent", [False, True])
@pytest.mark.parametrize("drive", [_plain, resuming])
@pytest.mark.parametrize("spec", [PAGED, GAPPY], ids=["pages", "windows"])
def test_an_answer_cut_short_in_silence_is_asked_for_in_halves_until_every_row_came(
    tmp_path: Path, spec: ConnectorSpec, drive: Callable[[StoreRaw], Drive], is_silent: bool
) -> None:
    table = _land(spec, Quiet(21, most=3, is_silent=is_silent), tmp_path, drive)
    assert table["objectid"].to_pylist() == list(range(1, 22)) and table["geometry_wkb"].null_count == 0


def test_a_short_page_of_attributes_is_halved_and_the_row_that_never_comes_is_named(tmp_path: Path) -> None:
    with pytest.raises(ShortFetchError, match=r"20 of the 21 records .* arrived; without 5$"):
        _land(GAPPY, Quiet(21, gone=(5,)), tmp_path)


@pytest.mark.parametrize("size", [8, 100])
def test_a_page_is_not_halved_below_the_smallest_and_the_fetch_fails_with_the_rows_named(
    tmp_path: Path, size: int
) -> None:
    http = Quiet(21, lost=(5, 7, 9, 11, 13))
    with pytest.raises(ShortFetchError, match=r"16 of the 21 records .* arrived; without 5, 7, 9 and 2 more$"):
        _land(_spec(page_size=size, min_page_size=4), http, tmp_path)
    assert min(int(q["resultRecordCount"]) for q in http.queries if "resultRecordCount" in q) >= 4


@pytest.mark.parametrize("is_area", [True, False], ids=["a study area", "a server that cannot page"])
def test_a_list_of_object_ids_that_comes_short_fails_and_is_not_halved(tmp_path: Path, is_area: bool) -> None:
    http = Quiet(21, most=3)
    if not is_area:
        http.layer = {**http.layer, "advancedQueryCapabilities": {"supportsPagination": False}}
    with pytest.raises(ChangedShapeError):
        _land(_spec(page_size=8, **({"envelopes": [[140, -21, 142, -19]]} if is_area else {})), http, tmp_path)
    assert len([q for q in http.queries if "objectIds" in q]) == 1


def test_a_row_whose_geometry_never_comes_is_asked_for_alone_and_kept_without_one(tmp_path: Path) -> None:
    http = Quiet(21, lost=(5, 6, 19))
    table = _land(GAPPY, http, tmp_path)
    without = [
        i for i, g in zip(table["objectid"].to_pylist(), table["geometry_wkb"].to_pylist(), strict=True) if not g
    ]
    assert without == [5, 6, 19] and {(5, 5), (6, 6), (19, 19)} <= set(http.geometry)
    assert (9, 16) not in http.geometry, "a half that lacks nothing is not asked for again"


@pytest.mark.parametrize("spec", [PAGED, GAPPY], ids=["pages", "windows"])
def test_a_healthy_layer_is_asked_nothing_more(tmp_path: Path, spec: ConnectorSpec) -> None:
    ours, frozen = Quiet(21), Quiet(21)
    _land(spec, ours, tmp_path)
    old = make_connector(frozen, **spec.options)
    old.probe()
    list(old.pages())

    def asked(http: Quiet) -> list[dict[str, Any]]:
        return [q for q in http.queries if "returnGeometry" in q]

    assert [q["where"] for q in asked(ours)] == [q["where"] for q in asked(frozen)]
    assert len(ours.queries) == len(frozen.queries)


@pytest.mark.parametrize("spec", [PAGED, GAPPY], ids=["pages", "windows"])
def test_the_frozen_pipeline_asks_what_it_did_of_a_short_answer(spec: ConnectorSpec) -> None:
    short, whole = Quiet(21, lost=(20,)), Quiet(21)
    for http in (short, whole):
        old = make_connector(http, **spec.options)
        old.probe()
        list(old.pages())
    assert short.queries == whole.queries
