"""The `arcgis_image` and `cog_grid` kinds read by reference, on answers written here: only the listing is asked for.
And the two collections beside them, `arcgis_image_windows` and `cog_grid_files`, which fetch what the listings name."""

from __future__ import annotations

import asyncio
import json
import os
import signal
import subprocess
import sys
import time
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, cast

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
import shapely
import yaml
from pydantic import ValidationError
from pyproj import Transformer

from minetl.connectors import registry
from minetl.connectors.arcgis_image import ArcgisImageConnector, Window, window_bbox
from minetl.connectors.kind import Body
from minetl.connectors.ports import CADENCE, ConnectorContext, ConnectorSpec, ViewOptions
from minetl.connectors.rasters import RASTER
from minetl.contracts import ErrorClass, table_path
from minetl.core.errors import ChangedShapeError, TransientError
from minetl.core.spatial import box_wkb
from minetl.engine.fetch import driver
from minetl.jobs.capture import _export_window  # pyright: ignore[reportPrivateUsage]  the frozen capture is the measure
from minetl.jobs.views import needed_tiles, tile_span
from minetl.landing.check import check
from minetl.landing.collection import collection_of
from minetl.landing.land import Collected, land, land_collection
from minetl.landing.ports import Snapshot
from minetl.landing.raw import StoreRaw
from minetl.runner.catalogue import Catalogue
from minetl.sources.study import load_study_area
from minetl.store.files import FsFiles
from rebuild.serving import (
    CELLS,
    GRID,
    IMAGES,
    TILE,
    Drawing,
    Images,
    Item,
    Served,
    adapter,
    geotiff,
    listed_tables,
    parsed_from_store,
    source_spec,
)

pytestmark = pytest.mark.fast


def table(kind: str, url: str, http: object, folder: Path, **options: Any) -> pa.Table:
    spec = source_spec(kind, url, **options)
    lands, parses = adapter(spec, http), adapter(spec, Served(b""))
    return parsed_from_store(lands, parses, folder)["data"]


def test_a_service_with_a_catalogue_gives_a_row_an_item_with_its_footprint_and_address(tmp_path: Path) -> None:
    service = Images()
    rows = table("arcgis_image", IMAGES, service, tmp_path)
    assert rows.num_rows == 150 and service.asked.count(f"{IMAGES}/query") == 3  # the ids, then two chunks
    first = rows.slice(0, 1).to_pylist()[0]
    assert (first["url"], first["res_value"], first["captureend"].year) == (f"{IMAGES}/1", 1.0, 2020)
    assert shapely.from_wkb(first["geometry_wkb"]).bounds == (0, 0, 1, 1)


class Heavy(Images):
    """Times out on a page of more than `most` items. Notes the first item and the length of each page asked for, and
    kills its own process at the page numbered `deadly`."""

    def __init__(self, most: int, book: Path, deadly: int | None = None) -> None:
        super().__init__()
        self.most, self.book, self.deadly = most, book, deadly

    def get(self, url: str, params: Mapping[str, str | int] | None = None, **kw: Any) -> Any:
        if ids := str((params or {}).get("objectIds", "")):
            named = ids.split(",")
            with self.book.open("a") as book:
                book.write(f"{named[0]},{len(named)}\n")
            if len(self.book.read_text().split()) == self.deadly:
                os.kill(os.getpid(), signal.SIGKILL)
                time.sleep(60)  # the thread runs on for a moment, and would ask for another page
            if len(named) > self.most:
                raise TransientError("timed out")
        return super().get(url, params, **kw)


def land_heavy(folder: Path, most: int, deadly: int | None = None) -> pa.Table:
    """The listing's table, landed through CocoIndex."""
    lands = adapter(source_spec("arcgis_image", IMAGES), Heavy(most, folder / "asked", deadly))
    raw = StoreRaw(FsFiles(f"file://{folder / 'store'}"), folder / "work")

    async def go() -> pa.Table:
        snapshot = await land(lands, raw, driver(raw))
        return lands.parse([(u, await raw.open(lands.source, u)) for u in snapshot.stored])["data"]

    return asyncio.run(go())


def test_a_page_that_times_out_is_asked_for_smaller_until_every_item_is_listed(tmp_path: Path) -> None:
    (tmp_path / "healthy").mkdir()
    rows = land_heavy(tmp_path, most=30)
    assert (tmp_path / "asked").read_text().split() == ["1,100", "1,50", *(f"{i},25" for i in range(1, 151, 25))]
    assert rows.equals(table("arcgis_image", IMAGES, Images(), tmp_path / "healthy")), "footprints as served"


def test_a_listing_that_fails_at_every_size_gives_up_at_the_smallest(tmp_path: Path) -> None:
    with pytest.raises(TransientError):
        land_heavy(tmp_path, most=0)
    assert (tmp_path / "asked").read_text().split() == ["1,100", "1,50", "1,25", "1,12"]


def test_the_page_size_a_listing_reached_survives_a_kill(tmp_path: Path) -> None:
    call = f"land_heavy(Path({str(tmp_path)!r}), most=30, deadly=5)"
    code = f"from pathlib import Path\nfrom rebuild.test_adapter_raster import land_heavy\n{call}"
    path = os.pathsep.join([*(p for p in sys.path if p), str(Path(__file__).parents[1])])
    done = subprocess.run([sys.executable, "-c", code], env={**os.environ, "PYTHONPATH": path}, capture_output=True)
    assert done.returncode == -signal.SIGKILL, done.stderr.decode()[-3000:]
    book = tmp_path / "asked"
    assert book.read_text().split() == ["1,100", "1,50", "1,25", "26,25", "51,25"]
    book.unlink()
    assert land_heavy(tmp_path, most=30).num_rows == 150
    assert book.read_text().split() == ["51,25", "76,25", "101,25", "126,25"]


@pytest.mark.parametrize(
    ("capabilities", "options"), [("Image", {}), ("Image,Catalog", {"catalogue": "none"})], ids=["none", "unused"]
)
def test_a_service_without_a_catalogue_gives_one_row_the_service(
    capabilities: str, options: dict[str, str], tmp_path: Path
) -> None:
    (row,) = table("arcgis_image", IMAGES, Images(capabilities), tmp_path, **options).to_pylist()
    assert (row["url"], row["pixel_type"], row["cell_size"], row["wkid"]) == (IMAGES, "F32", 0.5, 3857)
    assert shapely.from_wkb(row["geometry_wkb"]).bounds == (0, 0, 10, 5)


def test_a_chunk_that_is_short_of_an_item_is_a_changed_shape() -> None:
    result = asyncio.run(check(adapter(source_spec("arcgis_image", IMAGES), Images(drop=1))))
    assert result.error_class == ErrorClass.CHANGED_SHAPE.value and "too few" in result.detail


def test_a_grid_of_a_hundred_cells_gives_each_its_file_and_footprint(tmp_path: Path) -> None:
    rows = table("cog_grid", GRID, Served(CELLS), tmp_path, tile=TILE, tile_list="cells.txt")
    assert rows.num_rows == 100
    (row,) = rows.slice(0, 1).to_pylist()
    assert (row["name"], row["url"]) == ("Cell_S01_E140", f"{GRID}/Cell_S01_E140/Cell_S01_E140.tif")
    assert shapely.from_wkb(row["geometry_wkb"]).bounds == (140, -1, 141, 0)


def test_a_line_that_is_no_cell_of_the_pattern_is_a_changed_shape() -> None:
    result = asyncio.run(
        check(adapter(source_spec("cog_grid", GRID, tile=TILE, tile_list="cells.txt"), Served(b"index.html\n")))
    )
    assert result.error_class == ErrorClass.CHANGED_SHAPE.value and "index.html" in result.detail


def test_a_grid_whose_entry_names_no_list_says_which_option_is_unset() -> None:
    result = asyncio.run(check(adapter(source_spec("cog_grid", GRID, tile=TILE), Served(CELLS))))
    assert result.error_class == ErrorClass.INVALID.value and "options.tile_list" in result.detail


# -- the bodies, as collections ----------------------------------------------------------------------------------------

LISTING = "xx_test_source"
CATALOG = Path(__file__).resolve().parents[3] / "catalog"
AT = datetime(2026, 12, 24, tzinfo=UTC)
FAR = (900.0, 900.0, 901.0, 901.0)


def degrees(*box: float) -> list[float]:
    """An envelope in degrees that is this box of Web Mercator."""
    back = Transformer.from_crs(3857, 4326, always_xy=True).transform
    west, south, east, north = box
    return [*back(west, south), *back(east, north)]


def windows(*boxes: tuple[float, float, float, float], **options: Any) -> ConnectorSpec:
    given = {"from": LISTING, "envelopes": [degrees(*box) for box in boxes], **options}
    return source_spec("arcgis_image_windows", IMAGES, "EPSG:3857", **given)


def files(*boxes: tuple[float, float, float, float], **options: Any) -> ConnectorSpec:
    given = {"from": LISTING, "envelopes": boxes, **options}
    return source_spec("cog_grid_files", GRID, "EPSG:4326", **given)


@dataclass
class World:
    """A store with the listing's one table, and collections landed into it through CocoIndex."""

    folder: Path
    listing: pa.Table

    def __post_init__(self) -> None:
        self.store = FsFiles(f"file://{self.folder / 'store'}")
        self.list(self.listing)

    def list(self, listing: pa.Table) -> None:
        path = self.folder / "store" / table_path(LISTING, "data", 0)
        path.parent.mkdir(parents=True, exist_ok=True)
        pq.write_table(listing, path)

    @property
    def raw(self) -> StoreRaw:
        return StoreRaw(self.store, self.folder / "work")

    def land(self, spec: ConnectorSpec, server: object, at: datetime = AT, **options: Any) -> Collected:
        collection = collection_of(spec, cast("Any", server), cast("Any", None), self.store)
        assert collection is not None
        raw = self.raw
        return asyncio.run(land_collection(collection, raw, driver(raw, lambda: at), now=lambda: at, **options))

    def chain(self, spec: ConnectorSpec) -> list[Snapshot]:
        return asyncio.run(self.raw.chain(spec.source_id))

    def rows(self, spec: ConnectorSpec) -> list[dict[str, Any]]:
        """The rows of every part, in order."""

        async def go() -> list[dict[str, Any]]:
            reader = collection_of(spec, cast("Any", None), cast("Any", None))
            assert reader is not None
            out: list[dict[str, Any]] = []
            for snapshot in await self.raw.chain(spec.source_id):
                bodies = [(u, await self.raw.open(spec.source_id, u)) for u in snapshot.stored]
                out += reader.parse(bodies)[RASTER].to_pylist()
            return out

        return asyncio.run(go())


def items(*found: Item, folder: Path, limit: int = 2048) -> World:
    """A world whose listing is what `arcgis_image` makes of a service with these items."""
    return World(folder, table("arcgis_image", IMAGES, Drawing(*found, limit=limit), folder / "listing"))


def cells(folder: Path) -> World:
    return World(folder, table("cog_grid", GRID, Served(CELLS), folder / "listing", tile=TILE, tile_list="cells.txt"))


class Files:
    """Serves the same body for every file, but `first` the first time, and notes what was asked."""

    def __init__(self, body: bytes, first: bytes | None = None) -> None:
        self.body, self.first, self.asked = body, first, list[str]()

    def get(self, url: str, params: Any = None, *, to: Path | None = None, **kw: Any) -> Any:
        self.asked.append(url)
        body, self.first = self.body if self.first is None else self.first, None
        return Served(body).get(url, params, to=to)


CELL = geotiff((140, -1, 141, 0), 4, crs="EPSG:4326")
PNG = b"\x89PNG\r\n\x1a\n" + bytes(64)
BOX = (0.0, 0.0, 100.0, 100.0)


@pytest.mark.parametrize(
    ("box", "wanted"),
    [((140.2, -0.8, 140.4, -0.6), ["S01_E140"]), ((140.9, -0.8, 141.1, -0.6), ["S01_E140", "S01_E141"])],
    ids=["inside one", "across an edge"],
)
def test_only_the_files_an_envelope_touches_are_fetched(
    box: tuple[float, float, float, float], wanted: list[str], tmp_path: Path
) -> None:
    world, server, spec = cells(tmp_path), Files(CELL), files(box)
    assert world.land(spec, server).fetched == len(wanted)
    assert server.asked == [f"{GRID}/Cell_{n}/Cell_{n}.tif" for n in wanted]
    unit = world.chain(spec)[0].units[0]
    assert (unit.ext, asyncio.run(world.raw.open(spec.source_id, unit))) == ("tif", CELL)
    assert [r["item_url"] for r in world.rows(spec)] == server.asked


def test_a_raster_row_says_what_the_header_states(tmp_path: Path) -> None:
    box = (0.0, 0.0, 187.0, 187.0)
    world, spec = items(Item(7, box), folder=tmp_path), windows(box)
    world.land(spec, Drawing(Item(7, box)))
    ((unit,), (row,)) = world.chain(spec)[0].units, world.rows(spec)
    assert cast("Any", shapely.from_wkb(row.pop("geometry_wkb"))).bounds == pytest.approx(box, abs=1e-4)
    assert row == {
        "key": "7:0.00,0.00,187.00,187.00@1",
        "item_url": f"{IMAGES}/7",
        "crs": "EPSG:3857",
        "width": 187,
        "height": 187,
        "band_count": 1,
        "pixel_type": "float32",
        "nodata": -9999.0,
        "byte_count": unit.byte_count,
        "sha256": unit.sha256,
    }


@pytest.mark.parametrize("held", [b"", b"II*\x00\x08\x00"], ids=["empty", "cut in its header"])
def test_a_body_with_no_readable_header_keeps_its_row(held: bytes) -> None:
    """Such a body is not stored by a fetch of today; one that is there does not stop the decode."""
    reader = registry.build(files(BOX), ConnectorContext(http=cast("Any", None), staging=cast("Any", None)))
    bodies = [Body(table=RASTER, data=data, key=key, sha256=key) for key, data in (("a", held), ("b", CELL))]
    broken, whole = cast("Any", reader).kind.parse(bodies)[RASTER].to_pylist()
    assert (broken["byte_count"], broken["width"], broken["crs"], broken["geometry_wkb"]) == (
        len(held),
        None,
        None,
        None,
    )
    assert (broken["sha256"], whole["width"]) == ("a", 4)


def _half(body: bytes) -> bytes:
    return body[: len(body) // 2]


@pytest.mark.parametrize(
    "answer",
    [
        b"<html><body>Service unavailable</body></html>",
        b'<?xml version="1.0"?><Error><Code>NoSuchKey</Code></Error>',
        PNG,
        b"",
        _half(geotiff((140, -1, 141, 0), 256, crs="EPSG:4326")),
        _half(geotiff((140, -1, 141, 0), 256, crs="EPSG:4326", compress=None)),
        geotiff((140, -1, 141, 0), 256, crs="EPSG:4326", compress=None)[:-1],
    ],
    ids=["html", "xml", "png", "empty", "half", "half, uncompressed", "a byte short"],
)
def test_an_answer_that_is_no_whole_grid_file_is_not_stored(answer: bytes, tmp_path: Path) -> None:
    world, spec = cells(tmp_path), files((140.9, -0.8, 141.1, -0.6))
    server = Files(CELL, first=answer)
    result = world.land(spec, server)
    assert (result.fetched, result.failed) == (1, 1), "a failure is that file's own"
    server.asked.clear()
    assert world.land(spec, server).fetched == 1 and len(server.asked) == 1, "it is asked for again"
    assert [r["width"] for r in world.rows(spec)] == [4, 4]


@pytest.mark.parametrize(
    "answer",
    [
        geotiff((0, 0, 100, 100), 50),
        geotiff((50, 0, 150, 100), 100),
        geotiff((0, 0, 100, 100), 100, bands=3),
        geotiff((0, 0, 100, 100), 100, crs="EPSG:3577"),
        _half(geotiff((0, 0, 100, 100), 100, compress=None)),
        _half(geotiff((0, 0, 100, 100), 100)),
    ],
    ids=["size", "place", "bands", "crs", "half", "half, compressed"],
)
def test_an_image_that_is_not_the_window_asked_for_is_not_stored(answer: bytes, tmp_path: Path) -> None:
    found = (Item(1, BOX), Item(2, BOX))
    world, spec = items(*found, folder=tmp_path), windows(BOX)
    first = world.land(spec, Drawing(*found, answers=(answer,)))
    assert (first.fetched, first.failed) == (1, 1)
    server = Drawing(*found)
    assert world.land(spec, server).fetched == 1 and sizes(server) == [([1], "100,100")]


@pytest.mark.parametrize("kind", ["cog_grid_files", "arcgis_image_windows"])
def test_a_raster_entry_with_no_envelopes_is_invalid(kind: str, tmp_path: Path) -> None:
    server = Files(CELL)
    spec = source_spec(kind, GRID, "EPSG:4326", **{"from": LISTING})
    collection = collection_of(spec, cast("Any", server), cast("Any", None), World(tmp_path, one_row()).store)
    result = asyncio.run(check(cast("Any", collection)))
    assert (result.error_class, server.asked) == (ErrorClass.INVALID.value, []) and "envelopes" in result.detail


@pytest.mark.parametrize("kind", ["cog_grid_files", "arcgis_image_windows"])
def test_a_raster_entry_refuses_select(kind: str) -> None:
    with pytest.raises(ValidationError, match="select"):
        registry.options_model(kind).model_validate({"from": LISTING, "select": {"near": "site"}})


def one_row() -> pa.Table:
    return listed_tables()["data"][0]


def sizes(server: Drawing) -> list[tuple[list[int], str]]:
    """Of each export: the items it is locked to, and its pixels."""
    return [(json.loads(p["mosaicRule"])["lockRasterIds"], str(p["size"])) for p in server.drawn]


def test_every_item_at_the_centre_is_drawn_at_its_own_cell(tmp_path: Path) -> None:
    found = (Item(1, BOX, res=1), Item(2, BOX, res=0.5), Item(3, FAR))
    world, server = items(*found, folder=tmp_path), Drawing(*found)
    assert world.land(windows(BOX), server).fetched == 2
    assert sizes(server) == [([1], "100,100"), ([2], "200,200")]


def test_the_finest_item_alone_is_drawn_when_the_entry_says_so(tmp_path: Path) -> None:
    found = (Item(1, BOX, res=0.5), Item(2, BOX, res=0.2), Item(3, BOX, res=2), Item(4, BOX, res=None))
    world, server = items(*found, folder=tmp_path), Drawing(*found)
    world.land(windows(BOX, item_pick="finest", item_max_res_m=1), server)
    assert sizes(server) == [([2], "500,500")]


@pytest.mark.parametrize(("cell", "side"), [(None, 3840), (5, 384)], ids=["the service's", "the entry's"])
def test_a_service_with_no_catalogue_is_drawn_at_its_own_cell_or_the_entrys(
    cell: float | None, side: int, tmp_path: Path
) -> None:
    world, server = items(folder=tmp_path, limit=4000), Drawing(limit=4000)
    world.land(windows((0.0, 0.0, 1920.0, 1920.0), catalogue="none", cell=cell), server)
    ((export,),) = (server.drawn,)
    assert (export["size"], "mosaicRule" in export) == (f"{side},{side}", False)


def test_a_window_over_the_limit_is_a_grid_of_equal_images(tmp_path: Path) -> None:
    box = (0.0, 0.0, 3000.0, 3000.0)
    world, spec = items(Item(1, box), folder=tmp_path), windows(box)
    assert world.land(spec, Drawing(Item(1, box))).fetched == 4
    rows = world.rows(spec)
    assert {(r["width"], r["height"]) for r in rows} == {(1500, 1500)}
    drawn: list[Any] = [shapely.from_wkb(r["geometry_wkb"]) for r in rows]
    joined = shapely.union_all(drawn, grid_size=0.01)
    assert joined.bounds == pytest.approx(box, abs=0.01) and joined.area == pytest.approx(sum(d.area for d in drawn))


@pytest.mark.parametrize(
    ("found", "catalogue"), [((), "items"), ((Item(1, BOX),), "none")], ids=["the service alone", "items unasked for"]
)
def test_a_service_that_lists_no_item_is_not_exported_as_a_mosaic(
    found: tuple[Item, ...], catalogue: str, tmp_path: Path
) -> None:
    world, server = items(*found, folder=tmp_path), Drawing(*found)
    with pytest.raises(ChangedShapeError, match="catalogue"):
        world.land(windows(BOX, catalogue=catalogue), server)
    assert server.asked == []


def test_an_item_that_states_no_resolution_is_drawn_at_the_services_cell(tmp_path: Path) -> None:
    found = (Item(5, BOX, res=None), Item(6, BOX))
    world, server = items(*found, folder=tmp_path), Drawing(*found)
    assert world.land(windows(BOX), server).fetched == 2
    assert sizes(server) == [([5], "200,200"), ([6], "100,100")]  # as the frozen capture: 0.5, the service's own


def test_an_envelope_with_no_item_has_no_window_and_stops_no_other(tmp_path: Path) -> None:
    found = (Item(1, BOX), Item(2, FAR, res=5))
    world, server = items(*found, folder=tmp_path), Drawing(*found)
    nowhere = (5000.0, 5000.0, 5100.0, 5100.0)
    spec = windows(nowhere, BOX, FAR, item_max_res_m=1)  # nothing listed there; one item; one that is too coarse
    result = world.land(spec, server)
    assert (result.listed, result.fetched, result.failed) == (1, 1, 0) and sizes(server) == [([1], "100,100")]
    server.asked.clear()
    assert world.land(spec, server).todo == 0 and server.asked == [], "a source with nothing to do says so"


def test_the_items_are_those_under_the_centre_and_not_under_a_corner(tmp_path: Path) -> None:
    corners = [(x, y, x + 20, y + 20) for x in (-10.0, 90.0) for y in (-10.0, 90.0)]
    found = (*(Item(n, corner) for n, corner in enumerate(corners, 1)), Item(9, (40.0, 40.0, 60.0, 60.0)))
    world, server = items(*found, folder=tmp_path), Drawing(*found)
    world.land(windows(BOX), server)
    assert sizes(server) == [([9], "100,100")]


def test_a_service_in_another_crs_than_the_entrys_is_not_drawn(tmp_path: Path) -> None:
    found = (Item(1, BOX), Item(2, BOX))
    world, server = items(*found, folder=tmp_path), Drawing(*found, wkid=28356)
    with pytest.raises(ChangedShapeError, match="28356"):
        world.land(windows(BOX), server)
    assert server.drawn == []


def test_a_satellite_item_is_drawn_only_when_the_entry_says_so(tmp_path: Path) -> None:
    """D90: whatever the listing's own filter let through."""
    found = (Item(1, BOX, res=0.2, platform=2), Item(2, BOX, res=0.5, platform=1), Item(3, BOX))
    world, server = items(*found, folder=tmp_path), Drawing(*found)
    world.land(windows(BOX, item_pick="finest"), server)
    assert sizes(server) == [([2], "200,200")]
    entries = Catalogue(CATALOG)
    allowing = [s for s in ENTRIES if entries.source(s).entry.options.get("satellite_items")]
    assert allowing == ["au_qld_dem_timeseries_windows"], "elevation of the State's own, and not imagery"
    everything = Drawing(*found)
    world.land(windows(BOX, satellite_items=True), everything)
    assert [oid for ids, _ in sizes(everything) for oid in ids] == [1, 3], "the second is held"


@pytest.mark.parametrize("limit", [1000, 2048, 300])
def test_a_window_is_split_at_the_services_limit_as_the_frozen_capture_splits_it(limit: int, tmp_path: Path) -> None:
    lon, lat = POINTS[SITE]
    x, y = Transformer.from_crs(4326, 3857, always_xy=True).transform(lon, lat)
    here = Item(1, (x - 5000, y - 5000, x + 5000, y + 5000), 0.5)
    theirs, ours = Drawing(here, limit=limit), Drawing(here, limit=limit)
    frozen, _ = _kind("au_qld_dem_timeseries", theirs)
    (item,) = frozen.items_at(lon, lat) or []
    _export_window(frozen, Window(lon=lon, lat=lat, half_m=450, cell=0.5), item, frozen.info())
    world = items(here, folder=tmp_path, limit=limit)
    world.land(windows(_window(SITE, 900)), ours)
    assert len(ours.drawn) == {1000: 4, 2048: 1, 300: 49}[limit]
    assert sorted(sizes(ours)) == sorted(sizes(theirs))


@pytest.mark.parametrize(
    "answer", [b'{"error": {"code": 400, "message": "Unable to complete"}}', b"{}"], ids=["error", "other"]
)
def test_an_error_served_as_an_image_is_not_stored(answer: bytes, tmp_path: Path) -> None:
    found = (Item(1, BOX), Item(2, BOX))
    world, spec = items(*found, folder=tmp_path), windows(BOX)
    first = world.land(spec, Drawing(*found, answers=(answer,)))
    assert (first.fetched, first.failed) == (1, 1) and len(world.rows(spec)) == 1
    server = Drawing(*found)
    assert world.land(spec, server).fetched == 1 and sizes(server) == [([1], "100,100")]


# -- what is asked for again ----------------------------------------------------------------------------------------


@pytest.mark.parametrize("cadence", [name for name, period in CADENCE.items() if period])
def test_a_unit_with_no_marker_is_asked_again_after_the_cadence_and_not_before(cadence: str, tmp_path: Path) -> None:
    world, server = items(folder=tmp_path), Drawing()
    spec = windows(BOX, catalogue="none").model_copy(update={"cadence": cadence})
    period = CADENCE[cadence]
    assert [world.land(spec, server, AT + after).fetched for after in (timedelta(0), period - timedelta(hours=1))] == [
        1,
        0,
    ]
    assert len(server.drawn) == 1
    # the publisher is asked, not only the driver: its memo must not answer with the last body
    assert world.land(spec, server, AT + period).fetched == 1 and len(server.drawn) == 2
    assert world.land(spec, server, AT + period * 1.5).fetched == 0 and len(server.drawn) == 2
    assert [len(s.units) for s in world.chain(spec)] == [1, 1], (
        "a later part has the later body; the first is as it was"
    )


def test_an_interrupted_refetch_goes_on_from_what_it_finished(tmp_path: Path) -> None:
    boxes = (BOX, (100.0, 0.0, 200.0, 100.0))
    world, spec = items(folder=tmp_path), windows(*boxes, catalogue="none")
    world.land(spec, Drawing())
    later = AT + CADENCE["weekly"]
    with pytest.raises(KeyboardInterrupt):
        world.land(spec, Drawing(answers=(geotiff(BOX, 200), KeyboardInterrupt())), later)
    server = Drawing()
    assert world.land(spec, server, later + timedelta(hours=1)).fetched == 2
    assert len(server.drawn) == 1, "the first window was finished"


def test_an_item_with_a_new_date_is_drawn_again_and_no_other(tmp_path: Path) -> None:
    before = (Item(1, BOX), Item(2, BOX))
    world, spec = items(*before, folder=tmp_path), windows(BOX)
    world.land(spec, Drawing(*before))
    after = (Item(1, BOX), Item(2, BOX, end=1_700_000_000_000))
    world.list(table("arcgis_image", IMAGES, Drawing(*after), tmp_path / "relisted"))
    server = Drawing(*after)
    assert world.land(spec, server, AT + timedelta(days=400)).fetched == 1
    assert sizes(server) == [([2], "100,100")]


def test_a_longer_list_of_envelopes_fetches_the_difference_only(tmp_path: Path) -> None:
    more = (100.0, 0.0, 200.0, 100.0)
    world, server = items(folder=tmp_path), Drawing()
    world.land(windows(BOX, catalogue="none"), server)
    assert world.land(windows(more, BOX, catalogue="none"), server).fetched == 1
    assert [round(float(str(p["bbox"]).split(",")[0])) for p in server.drawn] == [0, 100]


def test_a_collection_whose_files_all_have_markers_fetches_none_again(tmp_path: Path) -> None:
    world, server, spec = cells(tmp_path), Files(CELL), files((140.9, -0.8, 141.1, -0.6))
    world.land(spec, server)
    added = {"name": "new", "url": f"{GRID}/new.tif", "geometry_wkb": box_wkb(0, 0, 1, 1)}
    world.list(pa.concat_tables([world.listing, pa.Table.from_pylist([added], schema=world.listing.schema)]))
    server.asked.clear()
    assert world.land(spec, server, AT + timedelta(days=4000)).todo == 0 and server.asked == []


# -- the frozen captures --------------------------------------------------------------------------------------------


def _kind(source: str, http: object) -> tuple[ArcgisImageConnector, Mapping[str, Any]]:
    entry = Catalogue(CATALOG).source(source).entry
    built = registry.build(entry.spec, ConnectorContext(http=cast("Any", http), staging=cast("Any", None)))
    return cast("ArcgisImageConnector", built), entry.options


POINTS = load_study_area(CATALOG, "qld-exemplars").points
SITE = sorted(POINTS)[0]
SPAN = tile_span(ViewOptions())


def _tiles() -> list[tuple[float, float, float, float]]:
    points = [(name, *POINTS[name]) for name in sorted(POINTS)]
    keys = needed_tiles(points, 3857, ViewOptions(), 128)
    return [(x * SPAN, y * SPAN, (x + 1) * SPAN, (y + 1) * SPAN) for x, y in keys]


def _window(name: str, metres: float) -> tuple[float, float, float, float]:
    lon, lat = POINTS[name]
    return window_bbox(Window(lon=lon, lat=lat, half_m=metres / 2, cell=1), 3857)[0]


@pytest.mark.parametrize(
    ("area", "boxes"),
    [
        ("qld-exemplars-terrain", [_window(name, 900) for name in sorted(POINTS)]),
        ("qld-exemplars-aerial", [_window(name, 800) for name in sorted(POINTS)]),
        ("qld-exemplars-scene", _tiles()),
    ],
)
def test_the_written_envelopes_are_those_of_the_frozen_capture(
    area: str, boxes: list[tuple[float, float, float, float]]
) -> None:
    project = Transformer.from_crs(4326, 3857, always_xy=True).transform
    written = [(*project(*b[:2]), *project(*b[2:])) for b in load_study_area(CATALOG, area).boxes()]
    assert len(written) == len(boxes) > 14
    for ours, frozen in zip(written, boxes, strict=True):
        assert ours == pytest.approx(frozen, abs=1e-4)
        cells_ = (0.1, 0.5, 1.0, 5.0)
        assert [round((ours[2] - ours[0]) / c) for c in cells_] == [round((frozen[2] - frozen[0]) / c) for c in cells_]


ENTRIES = {
    "au_qld_dem_latest_windows": "au_qld_dem_latest",
    "au_qld_dem_latest_scene": "au_qld_dem_latest",
    "au_qld_dem_timeseries_windows": "au_qld_dem_timeseries",
    "au_qld_aerial_latest_windows": "au_qld_aerial_latest",
    "xx_copernicus_dem_glo30_files": "xx_copernicus_dem_glo30",
}


@pytest.mark.parametrize(
    ("source", "exports"),
    [
        ("au_qld_dem_latest_windows", 1),
        ("au_qld_dem_latest_scene", 1),
        ("au_qld_dem_timeseries_windows", 28),  # 1 each for the items of 0.5, 1 and 10 m, and 25 for that of 0.1 m
        ("au_qld_aerial_latest_windows", 25),  # the finest item alone
    ],
)
def test_the_requests_are_those_of_the_frozen_capture(source: str, exports: int, tmp_path: Path) -> None:
    entry = Catalogue(CATALOG).source(source).entry
    lon, lat = POINTS[SITE]
    x, y = Transformer.from_crs(4326, 3857, always_xy=True).transform(lon, lat)
    here = (x - 5000, y - 5000, x + 5000, y + 5000)
    is_mosaic, bands = entry.options.get("catalogue") == "none", 3 if "aerial" in source else 1
    found = (
        ()
        if is_mosaic
        else (Item(1, here, 1), Item(2, here, 0.5), Item(3, here, 0.1), Item(4, FAR, 0.1), Item(5, here, 10))
    )
    frozen_asks, ours = Drawing(*found, bands=bands), Drawing(*found, bands=bands)

    frozen, options = _kind(ENTRIES[source], frozen_asks)
    if "scene" in source:
        frozen.export_box(_tiles()[0], ViewOptions().tile_px)
        envelopes = entry.options["envelopes"][:1]
    else:
        listed = frozen.items_at(lon, lat)
        for item in [None] if listed is None else frozen.select(listed):
            cell = item.res_m if item and item.res_m else frozen.info().native_cell
            _export_window(
                frozen, Window(lon=lon, lat=lat, half_m=options["window_m"] / 2, cell=cell), item, frozen.info()
            )
        envelopes = [entry.options["envelopes"][sorted(POINTS).index(SITE)]]

    world = World(tmp_path, table("arcgis_image", entry.url, Drawing(*found), tmp_path / "listing"))
    spec = entry.spec.model_copy(update={"options": {**entry.options, "from": LISTING, "envelopes": envelopes}})
    world.land(spec, ours)

    def asked(server: Drawing) -> tuple[list[dict[str, Any]], list[float]]:
        """The exports in one order: their parameters, and the edges of their boxes."""
        found = [(dict(p), [float(v) for v in str(p["bbox"]).split(",")]) for p in server.drawn]
        found.sort(key=lambda f: (str(f[0].get("mosaicRule")), round(f[1][3]), round(f[1][0])))
        return [{k: v for k, v in p.items() if k != "bbox"} for p, _ in found], [e for _, box in found for e in box]

    (params, edges), (frozen_params, frozen_edges) = asked(ours), asked(frozen_asks)
    assert params == frozen_params and len(params) == exports
    assert edges == pytest.approx(frozen_edges, abs=1e-3)


@pytest.mark.parametrize(("source", "listing"), ENTRIES.items())
def test_the_raster_entries_have_the_licence_of_their_listing(source: str, listing: str) -> None:
    country = source.split("_")[0]
    held = yaml.load((CATALOG / "sources" / f"{country}.yaml").read_text(), Loader=yaml.CSafeLoader)
    ours, theirs = held[source], held[listing]
    same = {"url", "crs", "cadence", "redistribute", "attribution"} | {k for k in theirs if k.startswith("licence")}
    assert {k: ours[k] for k in same} == {k: theirs[k] for k in same} and ours["options"]["from"] == listing
