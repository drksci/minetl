"""What is kept of a source: the three storage requirements of `source-coverage`, one test a scenario."""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Mapping
from dataclasses import replace
from datetime import timedelta
from pathlib import Path
from typing import Any, ClassVar, cast

import pyarrow.parquet as pq
import pytest
from fakes import LAYER_URL, FakeArcgis
from typer.testing import CliRunner

from minetl.connectors.file import FileConnector
from minetl.connectors.mirrored import Storage
from minetl.connectors.ports import ConnectorSpec
from minetl.contracts import ErrorClass, facet_path, source_card_path, table_path
from minetl.core.errors import ChangedShapeError
from minetl.core.http import HttpClient, HttpResponse
from minetl.landing.check import check
from minetl.landing.connector import adapter_of
from minetl.landing.land import land
from minetl.landing.raw import StoreRaw
from minetl.publish.stores import LocalObjectStore
from minetl.runner.__main__ import app
from minetl.runner.catalogue import Catalogue
from minetl.services.http import Client
from minetl.store.files import FsFiles
from rebuild.serving import Served, resuming
from rebuild.test_adapter_ows import BODIES as CAPABILITIES
from rebuild.test_adapter_raster import CELLS, GRID, IMAGES, TILE, Images
from rebuild.test_adapter_stac import CHILDREN, Releases
from rebuild.test_adapter_stac import ROOT as CATALOGUE
from rebuild.test_cycle import (
    AT,
    BAD,
    ENTRIES,
    GOOD,
    Publishers,
    World,
    _asks,  # pyright: ignore[reportPrivateUsage]
    _cli,  # pyright: ignore[reportPrivateUsage]
    catalogue,
)

URL = "https://example.org/register.csv"
# a source of each kind whose units are the publisher's listing: its address, options and publisher
LISTINGS: dict[str, tuple[str, dict[str, Any], Callable[[], object]]] = {
    "arcgis_image": (IMAGES, {}, Images),
    "cog_grid": (GRID, {"tile": TILE, "tile_list": "cells.txt"}, lambda: Served(CELLS)),
    "stac": (CATALOGUE, {"children": CHILDREN}, Releases),
    "wms": ("https://x.test/wms", {}, lambda: Served(CAPABILITIES["wms"])),
    "wmts": ("https://x.test/wmts", {}, lambda: Served(CAPABILITIES["wmts"])),
}


def _spec(kind: str, url: str, storage: str | None = None, **options: Any) -> ConnectorSpec:
    mode = None if storage is None else Storage(storage)
    return ConnectorSpec(source_id="au_x_source", kind=kind, url=url, storage=mode, options=options)


def _layer() -> HttpClient:
    return cast("HttpClient", FakeArcgis())


class Large:
    """A large file: a request for its first byte says how large it is, and any other request fails the test."""

    def __init__(self) -> None:
        self.ranges: list[tuple[int, int]] = []

    def get(self, url: str, params: Mapping[str, str | int] | None = None, **kw: Any) -> HttpResponse:
        assert kw.get("byte_range") == (0, 0), "the file itself was asked for"
        self.ranges.append(kw["byte_range"])
        return HttpResponse(206, {"content-range": "bytes 0-0/5000000000", "etag": '"v7"'}, b"I")


def _landed(spec: ConnectorSpec, http: Any, tmp: Path, limit: int | None = None) -> tuple[Any, dict[str, Any]]:
    adapter = adapter_of(spec, http, LocalObjectStore(tmp / "staged"), limit=limit, to_end=True)

    async def go() -> tuple[Any, dict[str, Any]]:
        raw = StoreRaw(FsFiles(f"file://{tmp / 'raw'}"))
        snapshot = await land(adapter, raw, resuming(raw))
        return snapshot, dict(adapter.parse([(u, await raw.open(adapter.source, u)) for u in snapshot.stored]))

    return asyncio.run(go())


# -- an entry says what is kept of its source


def test_an_unsupported_mode_is_refused_and_names_the_modes(tmp_path: Path) -> None:
    spec = _spec("arcgis", LAYER_URL, "reference")
    result = asyncio.run(check(adapter_of(spec, _layer(), LocalObjectStore(tmp_path), limit=1)))
    assert not result.is_ok and result.error_class == ErrorClass.INVALID
    assert "'arcgis' does not support storage 'reference', only ['keep', 'never']" in result.detail


def test_a_catalogue_entry_with_an_unsupported_mode_is_invalid_and_names_the_modes(tmp_path: Path) -> None:
    world = World(tmp_path)
    catalogue(world.catalog, GOOD, extra={GOOD: {**ENTRIES[GOOD], "storage": "reference"}})
    said = "'arcgis' does not support storage 'reference', only ['keep', 'never']"
    with pytest.raises(ChangedShapeError) as refused:
        Catalogue(world.catalog).source(GOOD)
    assert said in str(refused.value)
    out = CliRunner().invoke(
        app, ["check", GOOD, "--store", world.url, "--catalog", str(world.catalog), "--work", str(world.work)]
    )
    assert out.exit_code == 1 and isinstance(out.exception, SystemExit), out.output
    assert out.output.startswith(f"{GOOD}: {ErrorClass.INVALID} ") and said in out.output


def test_stating_the_default_mode_changes_nothing_that_is_asked(tmp_path: Path) -> None:
    said = {}
    for mode in (None, "keep", "never"):
        adapter = adapter_of(_spec("arcgis", LAYER_URL, mode), _layer(), LocalObjectStore(tmp_path))
        said[mode] = adapter.request
    assert said[None] == said["keep"] != said["never"]


def test_the_catalogue_tables_say_the_mode_of_each_entry_and_the_modes_of_each_kind(tmp_path: Path) -> None:
    world = World(tmp_path)
    assert world.run() == 0, world.lines
    rows: dict[str, dict[str, Any]] = {}
    for name in ("catalog_source", "catalog_connector"):
        table = pq.read_table(world.facets_repo.fetch(facet_path(name, "all", 0), tmp_path))
        rows[name] = {r["id"]: r for r in table.to_pylist()}
    assert rows["catalog_source"][GOOD]["storage"] == "keep"
    assert rows["catalog_connector"]["file"]["storage_modes"] == ["keep", "reference", "never"]
    assert rows["catalog_connector"]["wfs"]["storage_modes"] == ["keep", "never"]


# -- a reference source stores its listing


def test_one_large_file_by_reference_is_one_row_and_is_not_downloaded(tmp_path: Path) -> None:
    server = Large()
    snapshot, tables = _landed(_spec("file", URL, "reference", format="csv"), server, tmp_path)
    assert server.ranges == [(0, 0)]
    assert [u.resource for u in snapshot.stored] == ["listing"]
    assert tables["listing"].to_pylist() == [
        {"table": "data", "url": URL, "media_type": "text/csv", "size_bytes": 5_000_000_000, "version": '"v7"'}
    ]


class Ignores:
    """A server that ignores `Range` and sends the whole file, counting what is read of it."""

    status = 200
    headers: ClassVar[dict[str, str]] = {"Content-Length": "5000000", "ETag": '"v7"'}

    def __init__(self) -> None:
        self.read_count = 0

    def open(self, request: Any, timeout: float) -> Ignores:
        return self

    def read(self, amt: int = -1) -> bytes:
        body = b"x" * (5_000_000 - self.read_count if amt < 0 else amt)
        self.read_count += len(body)
        return body

    def __enter__(self) -> Ignores:
        return self

    def __exit__(self, *args: object) -> None:
        return None


def test_a_server_that_ignores_the_range_is_not_downloaded(tmp_path: Path) -> None:
    server = Ignores()
    client = Client(opener=cast("Any", server.open), sleep=lambda _: None)
    _, tables = _landed(_spec("file", URL, "reference", format="csv"), client, tmp_path)
    assert server.read_count == 1
    (row,) = tables["listing"].to_pylist()
    assert (row["size_bytes"], row["version"]) == (5_000_000, '"v7"')


# -- a pass-through source keeps nothing


def _never(tmp: Path) -> ConnectorSpec:
    return _spec("arcgis", LAYER_URL, "never")


def test_a_source_read_on_demand_checks_ok_and_stores_nothing(tmp_path: Path) -> None:
    adapter = adapter_of(_never(tmp_path), _layer(), LocalObjectStore(tmp_path / "staged"), limit=1)
    result = asyncio.run(check(adapter))
    assert result.is_ok and result.row_count
    assert not [p for p in tmp_path.rglob("*") if p.is_file()]


def test_a_stored_source_that_is_no_longer_kept_is_not_fetched_and_nothing_of_it_is_published(tmp_path: Path) -> None:
    world = World(tmp_path, GOOD, BAD)
    assert world.run() == 0 or world.states(GOOD)[GOOD].state == "live", world.lines

    def data() -> dict[str, str]:
        """What the source dataset holds of the source, but for its card, which says how the source is kept."""
        found = {p: h for p, h in world.published.items() if "minetl-source/" in p and GOOD in p}
        return {p: h for p, h in found.items() if not p.endswith(source_card_path(GOOD))}

    of_the_source = data()
    assert of_the_source
    catalogue(world.catalog, GOOD, BAD, extra={GOOD: {**ENTRIES[GOOD], "storage": "never"}})
    layer = world.publishers.layer
    layer.features[0]["attributes"]["occur_name"] = "Renamed"
    layer.layer = {**layer.layer, "editingInfo": {"lastEditDate": 1_760_000_000_000}}
    layer.calls.clear()
    world.run(AT + timedelta(days=60))
    assert not layer.calls
    assert data() == of_the_source
    said = world.states(GOOD)[GOOD]
    assert (said.state, said.public_reason) == ("on demand", "read when asked for: not stored or published")
    assert not said.needs_person
    card = world.facets_repo.read(source_card_path(GOOD)).decode()
    assert "| Source state | on demand |" in card
    assert "| Stored | Not stored or published: read from the publisher when asked for |" in card
    for path in ("README.md", source_card_path(GOOD)):
        assert "read on demand: nothing more is stored or published" in world.source_repo.read(path).decode()


def _raw_sources(world: World) -> set[str]:
    return {p.name for p in (world.root / "raw").glob("*")}


def test_run_stores_and_publishes_the_listing_of_a_reference_source_and_never_asks_for_its_item(
    tmp_path: Path,
) -> None:
    class Register(Publishers):
        item = Large()  # fails the test when the file itself is asked for

        def get(self, url: str, params: Any = None, **kw: Any) -> Any:
            return self.item.get(url, params, **kw) if url == URL else super().get(url, params, **kw)

    publishers, source = Register(), "au_x_register"
    world = World(tmp_path, publishers=publishers)
    entry = {**ENTRIES[GOOD], "kind": "file", "url": URL, "storage": "reference", "options": {"format": "csv"}}
    catalogue(world.catalog, GOOD, extra={source: entry})
    world.run()
    assert publishers.item.ranges == [(0, 0)] and source in _raw_sources(world)
    path = table_path(source, "listing", 0)
    assert f"drksci/minetl-source/{path}" in world.published
    assert pq.read_table(world.root / path).column("url").to_pylist() == [URL]


def test_run_does_not_fetch_store_or_publish_a_source_that_is_never_kept(tmp_path: Path) -> None:
    world = World(tmp_path, GOOD)
    catalogue(world.catalog, GOOD, extra={GOOD: {**ENTRIES[GOOD], "storage": "never"}})
    assert world.run() == 0, world.lines
    assert not world.publishers.asked and not _raw_sources(world)
    assert not [p for p in world.work.rglob("*") if p.name == GOOD], "no folder of the source either"
    assert not [p for p in world.published if "minetl-source/" in p and GOOD in p]


def test_check_and_then_run_leave_nothing_of_a_source_that_is_never_kept(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    world = World(tmp_path, GOOD)
    catalogue(world.catalog, GOOD, extra={GOOD: {**ENTRIES[GOOD], "storage": "never"}})
    _asks(monkeypatch, world.publishers)
    code, output = _cli(world, "check", GOOD, "--work", str(world.work))
    assert code == 0 and world.publishers.asked, output
    assert world.run() == 0, world.lines
    served = [str(f["attributes"]["occur_name"]).encode() for f in world.publishers.layer.features]
    left = [p for p in world.work.rglob("*") if p.is_file()]
    assert served and not [p for p in world.work.rglob("*") if p.name == GOOD]
    assert not [p for p in left if any(name in p.read_bytes() for name in served)]


# -- a kind whose units are the publisher's listing


@pytest.mark.parametrize("kind", ["arcgis_image", "cog_grid", "stac", "wms", "wmts"])
def test_a_listing_is_stored_and_parsed_by_reference(kind: str, tmp_path: Path) -> None:
    url, options, serve = LISTINGS[kind]
    snapshot, tables = _landed(_spec(kind, url, "reference", **options), serve(), tmp_path)
    assert snapshot.stored and "listing" not in {u.resource for u in snapshot.stored}
    assert sum(t.num_rows for t in tables.values())


# -- an entry that does not yet say what its kind lists from


def test_an_entry_without_the_option_its_kind_lists_by_waits_and_is_not_fetched(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(FileConnector, "traits", replace(FileConnector.traits, needs_option="member"))
    world, waits = World(tmp_path), "au_x_register"
    catalogue(world.catalog, GOOD, extra={waits: {**ENTRIES[GOOD], "kind": "file", "url": URL, "options": {}}})
    assert world.run() == 0, world.lines
    assert URL not in world.publishers.asked
    said = world.states(waits)[waits]
    assert said.state == "waiting" and not said.needs_person
    assert said.reason.startswith("waiting: its entry does not yet set `member`: ")
    table = pq.read_table(world.facets_repo.fetch(facet_path("catalog_source", "all", 0), tmp_path))
    assert {r["id"]: r["state"] for r in table.to_pylist()}[waits] == "waiting"
