"""What every table kind promises about columns: a publisher's column is never displaced by one of ours, a column of
a type the reader cannot hold is left out and named, and a long CSV field is read. Every body is invented."""

from __future__ import annotations

# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportMissingTypeStubs=false, reportAttributeAccessIssue=false
# (pyogrio, osmium, shapely and pyarrow ship partial types)
import asyncio
import csv
import io
import json
import sqlite3
import struct
import tempfile
import zipfile
from collections.abc import Mapping
from pathlib import Path
from typing import Any, cast

import numpy as np
import pyarrow as pa
import shapely
from fakes import LAYER_URL, FakeArcgis
from test_minetl_wfs import URL

from minetl.connectors import registry
from minetl.connectors.ports import Connector, ConnectorContext, ConnectorSpec, geometry_column, own_name
from minetl.core.errors import TransientError
from minetl.core.http import HttpClient, HttpResponse
from minetl.harness.adapter_contract import assert_adapter_contract
from minetl.landing.connector import ConnectorAdapter
from minetl.landing.land import land
from minetl.landing.raw import StoreRaw
from minetl.runner.add import suggestions
from minetl.store.files import FsFiles

SOURCE = "xx_test_columns"
POINT = bytes(shapely.to_wkb(shapely.Point(1, 2), byte_order=1))
THEIRS = {"feature_id": "their id", "geometry_wkb": "their shape", "minetl_feature_id": "their other id"}


class Served:
    """One document for every request."""

    def __init__(self, body: bytes) -> None:
        self.body = body

    def get(self, url: str, params: Mapping[str, str | int] | None = None, **kw: Any) -> HttpResponse:
        if to := kw.get("to"):
            to.write_bytes(self.body)
            return HttpResponse(200, {}, b"")
        return HttpResponse(200, {}, self.body)


class Paged:
    """A count for a hits request, else the one page."""

    def __init__(self, page: bytes, hits: bytes = b"") -> None:
        self.page, self.hits = page, hits

    def get(self, url: str, params: Mapping[str, str | int] | None = None, **kw: Any) -> HttpResponse:
        return HttpResponse(200, {}, self.hits if (params or {}).get("resultType") == "hits" else self.page)


class Down:
    def get(self, url: str, params: Mapping[str, str | int] | None = None, **kw: Any) -> HttpResponse:
        raise TransientError("HTTP 503")


def run_contract(
    tmp: Path, fake: object, kind: str, url: str = URL, crs: str | None = "EPSG:4326", **options: Any
) -> tuple[Connector, Mapping[str, pa.Table]]:
    """The adapter contract over `fake`, then a connector of the same entry and what it decodes."""
    spec = ConnectorSpec(source_id=SOURCE, kind=kind, url=url, crs=crs, options=options)

    def build(client: HttpClient) -> Connector:
        return registry.build(spec, ConnectorContext(http=client, staging=None))  # type: ignore[arg-type]

    def adapter(http: object) -> ConnectorAdapter:
        return ConnectorAdapter(SOURCE, build, cast("HttpClient", http))

    asyncio.run(assert_adapter_contract(lambda: adapter(fake), lambda: adapter(Down()), tmp))
    connector = build(cast("HttpClient", fake))
    return connector, connector.decode(list(connector.pages()))


def geojson(properties: Mapping[str, Any]) -> bytes:
    feature = {
        "type": "Feature",
        "id": "mine.1",
        "geometry": {"type": "Point", "coordinates": [1, 2]},
        "properties": dict(properties),
    }
    return json.dumps({"type": "FeatureCollection", "numberMatched": 1, "features": [feature]}).encode()


def assert_both_kept(table: pa.Table, ours_id: str = "mine.1") -> None:
    row = table.to_pylist()[0]
    assert {name: row[name] for name in THEIRS} == THEIRS
    assert (row["minetl_minetl_feature_id"], row["minetl_geometry_wkb"]) == (ours_id, POINT)
    assert geometry_column(table.schema) == "minetl_geometry_wkb"


def test_a_name_of_ours_is_prefixed_until_it_is_free() -> None:
    assert own_name("a", []) == "a"
    assert own_name("a", ["a", "minetl_a"]) == "minetl_minetl_a"


def test_wfs_geojson_keeps_the_publishers_columns(tmp_path: Path) -> None:
    fake = Paged(geojson(THEIRS), b'<wfs:FeatureCollection numberMatched="1"/>')
    connector, tables = run_contract(tmp_path, fake, "wfs", type_name="a:b")
    assert_both_kept(tables["data"])
    assert connector.row_key("data") == "minetl_minetl_feature_id"


def test_ogc_api_keeps_the_publishers_columns(tmp_path: Path) -> None:
    connector, tables = run_contract(tmp_path, Paged(geojson(THEIRS)), "ogc_api", crs=None)
    assert_both_kept(tables["data"])
    assert connector.row_key("data") == "minetl_minetl_feature_id"


def test_a_geojson_file_keeps_the_publishers_columns(tmp_path: Path) -> None:
    _, tables = run_contract(tmp_path, Served(geojson(THEIRS)), "file", format="geojson")
    assert_both_kept(tables["data"])


def test_gml_keeps_the_publishers_columns(tmp_path: Path) -> None:
    values = THEIRS | {"geometry_error": "their note"}
    properties = "".join(f"<ms:{k}>{v}</ms:{k}>" for k, v in values.items())
    point = '<gml:Point srsName="urn:ogc:def:crs:EPSG::4326"><gml:pos>abc 1</gml:pos></gml:Point>'
    body = (
        '<wfs:FeatureCollection xmlns:ms="http://example.test/ms" xmlns:wfs="http://www.opengis.net/wfs/2.0" '
        'xmlns:gml="http://www.opengis.net/gml/3.2" numberMatched="1"><wfs:member><ms:mine gml:id="mine.1">'
        f"{properties}<ms:geom>{point}</ms:geom></ms:mine></wfs:member></wfs:FeatureCollection>"
    ).encode()
    connector, tables = run_contract(
        tmp_path, Paged(body, body), "wfs", type_name="ms:mine", output_format="text/xml; subtype=gml/3.2.1"
    )
    row = tables["data"].to_pylist()[0]
    assert {name: row[name] for name in values} == values
    assert row["minetl_minetl_feature_id"] == "mine.1" and row["minetl_geometry_wkb"] is None
    assert row["minetl_geometry_error"] == "a coordinate is not a number"
    assert connector.row_key("data") == "minetl_minetl_feature_id"


def layer(*fields: tuple[str, str], **attributes: Any) -> FakeArcgis:
    fake = FakeArcgis([{"attributes": {"objectid": 1, **attributes}, "geometry": {"x": 1, "y": 2}}])
    fake.layer["fields"] = [{"name": "objectid", "type": "esriFieldTypeOID"}] + [
        {"name": name, "type": f"esriFieldType{kind}"} for name, kind in fields
    ]
    return fake


def test_arcgis_keeps_the_publishers_columns(tmp_path: Path) -> None:
    fake = layer(*((name, "String") for name in THEIRS), **THEIRS)
    connector, tables = run_contract(tmp_path, fake, "arcgis", LAYER_URL)
    row = tables["data"].to_pylist()[0]
    assert {name: row[name] for name in THEIRS} == THEIRS
    assert row["minetl_geometry_wkb"] == POINT and connector.row_key("data") == "objectid"


def test_arcgis_leaves_out_a_field_it_cannot_hold_and_the_snapshot_names_it(tmp_path: Path) -> None:
    fake = layer(("name", "String"), ("scan", "Raster"), name="one", scan="any value")
    spec = ConnectorSpec(source_id=SOURCE, kind="arcgis", url=LAYER_URL, crs="EPSG:4326", options={})
    _, tables = run_contract(tmp_path / "contract", fake, "arcgis", LAYER_URL)
    assert tables["data"].column_names == ["objectid", "name", "geometry_wkb"]
    assert tables["data"].to_pylist() == [{"objectid": 1, "name": "one", "geometry_wkb": POINT}]

    class Before(ConnectorAdapter):  # a snapshot written before the field was named
        @property
        def left_out(self) -> Mapping[str, tuple[str, ...]]:
            return {}

    def adapter(cls: type[ConnectorAdapter]) -> ConnectorAdapter:
        def build(client: HttpClient) -> Connector:
            return registry.build(spec, ConnectorContext(http=client, staging=None))  # type: ignore[arg-type]

        return cls(SOURCE, build, cast("HttpClient", fake))

    async def go() -> None:
        raw = StoreRaw(FsFiles(f"file://{tmp_path / 'store'}"))
        old = await land(adapter(Before), raw)
        assert "left_out" not in old.to_json()
        named = await land(adapter(ConnectorAdapter), raw)
        assert named.snapshot_id != old.snapshot_id
        assert [u.sha256 for u in named.units] == [u.sha256 for u in old.units]
        held = await StoreRaw(FsFiles(f"file://{tmp_path / 'store'}")).snapshot(SOURCE)
        assert held is not None and held.left_out == {"data": ("scan (esriFieldTypeRaster)",)}
        assert (await land(adapter(ConnectorAdapter), raw)).snapshot_id == named.snapshot_id

    asyncio.run(go())


def geopackage() -> bytes:
    header = b"GP\x00\x01" + struct.pack("<i", 4326)
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "a.gpkg"
        database = sqlite3.connect(path)
        database.executescript(
            """
            CREATE TABLE gpkg_contents (table_name TEXT, data_type TEXT);
            CREATE TABLE gpkg_geometry_columns (table_name TEXT, column_name TEXT, srs_id INTEGER);
            CREATE TABLE gpkg_spatial_ref_sys (srs_id INTEGER, organization TEXT, organization_coordsys_id INTEGER);
            CREATE TABLE mines (geom POINT, geometry_wkb TEXT);
            INSERT INTO gpkg_contents VALUES ('mines', 'features');
            INSERT INTO gpkg_geometry_columns VALUES ('mines', 'geom', 4326);
            INSERT INTO gpkg_spatial_ref_sys VALUES (4326, 'EPSG', 4326);
            """
        )
        database.execute("INSERT INTO mines VALUES (?, 'their shape')", (header + POINT,))
        database.commit()
        database.close()
        return path.read_bytes()


def test_a_geopackage_keeps_the_publishers_column(tmp_path: Path) -> None:
    _, tables = run_contract(tmp_path, Served(geopackage()), "file", format="gpkg")
    assert tables["mines"].to_pylist() == [{"minetl_geometry_wkb": POINT, "geometry_wkb": "their shape"}]


def geodatabase() -> bytes:
    from pyogrio.raw import write

    names = ["geometry_wkb", "geometry_error", "decode_error"]
    with tempfile.TemporaryDirectory() as folder:
        write(
            str(Path(folder) / "mines.gdb"),
            geometry=np.array([POINT], dtype=object),
            field_data=[np.array([f"their {n}"], dtype=object) for n in names],
            fields=names,
            driver="OpenFileGDB",
            geometry_type="Point",
            crs="EPSG:4326",
            layer="mines",
        )
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w") as z:
            for path in sorted(Path(folder).rglob("*")):
                if path.is_file():
                    z.write(path, str(path.relative_to(folder)))
        return out.getvalue()


def test_a_geodatabase_keeps_the_publishers_columns(tmp_path: Path) -> None:
    _, tables = run_contract(tmp_path, Served(geodatabase()), "file", format="gdb", archive="zip")
    row = tables["mines"].to_pylist()[0]
    assert [row[n] for n in ("geometry_wkb", "geometry_error", "decode_error")] == [
        "their geometry_wkb",
        "their geometry_error",
        "their decode_error",
    ]
    assert row["minetl_geometry_wkb"] == POINT


def test_kml_keeps_the_publishers_values_under_their_names(tmp_path: Path) -> None:
    names = ("feature_id", "folder", "geometry_wkb", "geometry_error", "name")
    data = "".join(f'<Data name="{n}"><value>their {n}</value></Data>' for n in names)
    body = (
        '<kml xmlns="http://www.opengis.net/kml/2.2"><Document><Folder><name>Gold</name>'
        f'<Placemark id="p1"><name>One</name><ExtendedData>{data}</ExtendedData>'
        "<Point><coordinates>abc</coordinates></Point></Placemark></Folder></Document></kml>"
    ).encode()
    _, tables = run_contract(tmp_path, Served(body), "file", format="kml")
    assert tables["data"].to_pylist() == [
        {
            "minetl_feature_id": "p1",
            "minetl_folder": "Gold",
            "name": "One",
            "feature_id": "their feature_id",
            "folder": "their folder",
            "geometry_wkb": "their geometry_wkb",
            "geometry_error": "their geometry_error",
            "extended_name": "their name",
            "minetl_geometry_wkb": None,
            "minetl_geometry_error": "a coordinate is not a number",
        }
    ]


def test_a_csv_with_a_position_keeps_the_publishers_column(tmp_path: Path) -> None:
    body = b"x,y,geometry_wkb\n1,2,their shape\n"
    _, tables = run_contract(tmp_path, Served(body), "file", format="csv", position={"lon": "x", "lat": "y"})
    assert tables["data"].to_pylist() == [
        {"x": "1", "y": "2", "geometry_wkb": "their shape", "minetl_geometry_wkb": POINT}
    ]


def test_an_osm_extract_keeps_tags_with_the_names_of_our_columns(tmp_path: Path) -> None:
    import osmium

    keep = ["osm_id", "lon", "lat", "geometry_wkb"]
    tags = {"man_made": "adit"} | {name: f"their {name}" for name in keep}
    path = tmp_path / "a.osm.pbf"
    with osmium.SimpleWriter(str(path)) as writer:
        writer.add_node(osmium.osm.mutable.Node(id=1, location=(1, 2), tags=tags))
    table = {"match": {"man_made": ["adit"]}, "keep": keep, "geometry": "point"}
    _, tables = run_contract(
        tmp_path / "contract", Served(path.read_bytes()), "file", format="osm_pbf", tables={"adits": table}
    )
    assert tables["adits"].to_pylist() == [
        {name: f"their {name}" for name in keep}
        | {"minetl_osm_id": "n1", "minetl_lon": 1.0, "minetl_lat": 2.0, "minetl_geometry_wkb": POINT}
    ]


def test_add_suggests_a_position_for_our_geometry_and_not_the_publishers_column() -> None:
    table = pa.table({"geometry_wkb": ["their shape"], "minetl_geometry_wkb": [POINT]})
    assert list(suggestions(table, {}, "EPSG:4326")) == ["minetl_geometry_wkb"]


def test_a_csv_field_longer_than_the_readers_default_is_read(tmp_path: Path) -> None:
    long = "x" * 200_000
    before = csv.field_size_limit(131_072)
    try:
        _, tables = run_contract(tmp_path, Served(f"id,note\n1,{long}\n".encode()), "file", format="csv")
        assert tables["data"].to_pylist() == [{"id": "1", "note": long}]
        raised = csv.field_size_limit()
        run_contract(tmp_path / "short", Served(b"id\n1\n"), "file", format="csv")
        assert csv.field_size_limit() == raised, "the limit is never lowered"
    finally:
        csv.field_size_limit(max(before, csv.field_size_limit()))
