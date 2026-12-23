"""The `file` connector's GeoPackage format: a small GeoPackage through the adapter contract, plain and zipped."""

from __future__ import annotations

import asyncio
import io
import sqlite3
import struct
import tempfile
import zipfile
from collections.abc import Mapping
from pathlib import Path
from typing import Any, cast

import pytest
import shapely
from test_minetl_wfs import URL

from minetl.connectors import registry
from minetl.connectors.ports import Connector, ConnectorContext, ConnectorSpec
from minetl.core.errors import ChangedShapeError
from minetl.core.http import HttpClient
from minetl.harness.adapter_contract import assert_adapter_contract
from minetl.landing.connector import ConnectorAdapter
from rebuild.serving import Down, Served

SOURCE = "xx_test_gpkg"
SQUARE = shapely.to_wkb(shapely.box(0, 0, 1, 1), byte_order=1)


def geopackage(undefined: tuple[int, bytes | None] | None = None) -> bytes:
    """With `undefined`, the srs_id and only geometry of a second layer, `names`."""
    header = b"GP\x00\x03" + struct.pack("<i4d", 4326, 0, 1, 0, 1)  # little endian, with an xy envelope
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "a.gpkg"
        database = sqlite3.connect(path)
        database.executescript(
            """
            CREATE TABLE gpkg_contents (table_name TEXT, data_type TEXT);
            CREATE TABLE gpkg_geometry_columns (table_name TEXT, column_name TEXT, srs_id INTEGER);
            CREATE TABLE gpkg_spatial_ref_sys (srs_id INTEGER, organization TEXT, organization_coordsys_id INTEGER);
            CREATE TABLE "mining polygons"
                (fid INTEGER PRIMARY KEY, geom POLYGON, iso TEXT, area REAL, checked BOOLEAN);
            INSERT INTO gpkg_contents VALUES ('mining polygons', 'features');
            INSERT INTO gpkg_geometry_columns VALUES ('mining polygons', 'geom', 4326);
            INSERT INTO gpkg_spatial_ref_sys VALUES (4326, 'EPSG', 4326);
            """
        )
        database.executemany(
            'INSERT INTO "mining polygons" VALUES (?, ?, ?, ?, ?)',
            [(1, header + SQUARE, "CHL", 1.5, 1), (2, None, None, None, None)],
        )
        if undefined is not None:
            srs_id, geometry = undefined
            database.execute("CREATE TABLE names (fid INTEGER PRIMARY KEY, geom POINT, name TEXT)")
            database.execute("INSERT INTO gpkg_contents VALUES ('names', 'features')")
            database.execute("INSERT INTO gpkg_geometry_columns VALUES ('names', 'geom', ?)", (srs_id,))
            database.execute("INSERT INTO gpkg_spatial_ref_sys VALUES (?, 'NONE', ?)", (srs_id, srs_id))
            database.execute("INSERT INTO names VALUES (1, ?, 'x')", (geometry,))
        database.commit()
        database.close()
        return path.read_bytes()


def zipped(body: bytes) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as archive:
        archive.writestr(zipfile.ZipInfo("data/a.gpkg"), body)
    return out.getvalue()


BODY = geopackage()
CASES: dict[str, tuple[dict[str, Any], bytes]] = {
    "gpkg": ({}, BODY),
    "zip": ({"archive": "zip", "member": "data/a.gpkg"}, zipped(BODY)),
}


def build(options: Mapping[str, Any], http: object, crs: str = "EPSG:4326") -> Connector:
    spec = ConnectorSpec(source_id=SOURCE, kind="file", url=URL, crs=crs, options={"format": "gpkg", **options})
    return registry.build(spec, ConnectorContext(http=cast("HttpClient", http), staging=None))  # type: ignore[arg-type]


def adapter(options: Mapping[str, Any], fake: object) -> ConnectorAdapter:
    return ConnectorAdapter(SOURCE, lambda http: build(options, http), cast("HttpClient", fake))


@pytest.mark.parametrize("case", CASES)
def test_a_geopackage_passes_the_adapter_contract(case: str, tmp_path: Path) -> None:
    options, body = CASES[case]
    asyncio.run(
        assert_adapter_contract(
            lambda: adapter(options, Served(body)),
            lambda: adapter(options, Down()),
            tmp_path,
            expect_columns=("iso", "geometry_wkb"),
        )
    )


@pytest.mark.parametrize("case", CASES)
def test_columns_keep_their_declared_types_and_the_geometry_its_bytes(case: str) -> None:
    options, body = CASES[case]
    connector = build(options, Served(body))
    table = connector.decode(list(connector.pages()))["mining_polygons"]
    assert [str(t) for t in table.schema.types] == ["int64", "binary", "string", "double", "bool"]
    assert table["geometry_wkb"].to_pylist() == [SQUARE, None]


def test_an_entry_in_another_crs_is_refused() -> None:
    connector = build({}, Served(BODY), crs="EPSG:3857")
    with pytest.raises(ChangedShapeError, match="EPSG:4326"):
        connector.decode(list(connector.pages()))


@pytest.mark.parametrize("srs_id", [0, -1])
def test_a_layer_in_an_undefined_crs_with_no_geometry_is_a_table_without_one(srs_id: int) -> None:
    connector = build({}, Served(geopackage((srs_id, None))))
    assert connector.decode(list(connector.pages()))["names"].to_pylist() == [{"fid": 1, "name": "x"}]


def test_a_geometry_in_an_undefined_crs_is_refused() -> None:
    connector = build({}, Served(geopackage((0, b"GP\x00\x01\x00\x00\x00\x00" + SQUARE))))
    with pytest.raises(ChangedShapeError, match="NONE:0"):
        connector.decode(list(connector.pages()))
