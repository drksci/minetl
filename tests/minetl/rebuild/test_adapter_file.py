"""Landing over a fake document server: the adapter contract for the `file` connector, plain csv and zipped."""

from __future__ import annotations

import asyncio
import io
import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from pyproj import CRS
from test_minetl_wfs import CSV, URL, zipped

from minetl.connectors import registry
from minetl.connectors.ports import Connector, ConnectorContext, ConnectorSpec
from minetl.core.errors import ChangedShapeError
from minetl.core.http import HttpClient
from minetl.harness.adapter_contract import assert_adapter_contract
from minetl.landing.connector import ConnectorAdapter
from minetl.landing.land import land
from minetl.landing.raw import StoreRaw
from minetl.store.files import FsFiles
from rebuild.serving import Down, Served

SOURCE = "au_test_file"
GRID = {"easting": "E", "northing": "N", "zone": "Z", "epsg_base": 28300}


def parquet(geo: dict[str, Any] | None = None) -> bytes:
    """A small file with declared types; with `geo`, a GeoParquet whose geometry column says that of itself."""
    columns = {
        "ID": pa.array([1], pa.int32()),
        "opened": pa.array([0], pa.date32()),
        "tags": pa.array([["a"]], pa.list_(pa.string())),
        "shape": pa.array([b"\x01wkb"], pa.binary()),
    }
    table = pa.table(columns)
    if geo is not None:
        said = {"version": "1.1.0", "primary_column": "shape", "columns": {"shape": {"encoding": "WKB"} | geo}}
        table = table.replace_schema_metadata({"geo": json.dumps(said)})
    held = io.BytesIO()
    pq.write_table(table, held)
    return held.getvalue()


CASES: dict[str, tuple[dict[str, Any], bytes]] = {
    "parquet": ({"format": "parquet"}, parquet()),
    "csv": ({}, CSV.encode()),
    "geojson": (
        {"format": "geojson"},
        b'{"type": "FeatureCollection", "features": [{"type": "Feature", "geometry": null, "properties": {"ID": 1}}]}',
    ),
    "zip": ({"archive": "zip", "member": "a.csv", "position": GRID}, zipped("a.csv", CSV)),
}


def build(options: Mapping[str, Any], http: HttpClient) -> Connector:
    spec = ConnectorSpec(source_id=SOURCE, kind="file", url=URL, crs="EPSG:4283", options={"format": "csv", **options})
    return registry.build(spec, ConnectorContext(http=http, staging=None))  # type: ignore[arg-type]


def read(options: Mapping[str, Any], body: bytes) -> pa.Table:
    """The one table of the document `body`, as the connector of these options reads it."""
    connector = build(options, Served(body))  # type: ignore[arg-type]
    return connector.decode(list(connector.pages()))["data"]


def adapter(options: Mapping[str, Any], fake: Any) -> ConnectorAdapter:
    return ConnectorAdapter(SOURCE, lambda http: build(options, http), fake)


@pytest.mark.parametrize("case", CASES)
def test_the_file_connector_passes_the_adapter_contract(case: str, tmp_path: Path) -> None:
    options, body = CASES[case]
    asyncio.run(
        assert_adapter_contract(
            lambda: adapter(options, Served(body)),
            lambda: adapter(options, Down()),
            tmp_path,
            expect_columns=("ID",),
        )
    )


@pytest.mark.parametrize("case", CASES)
def test_stored_bodies_decode_to_what_the_connector_decodes(case: str, tmp_path: Path) -> None:
    options, body = CASES[case]
    connector = build(options, Served(body))  # type: ignore[arg-type]
    expected = connector.decode(list(connector.pages()))

    async def go() -> Any:
        raw = StoreRaw(FsFiles(f"file://{tmp_path}"))
        snapshot = await land(adapter(options, Served(body)), raw)
        bodies = [(u, await raw.open(SOURCE, u)) for u in snapshot.stored]
        return snapshot, adapter(options, Down()).parse(bodies)

    snapshot, tables = asyncio.run(go())
    assert [(u.part, u.ext) for u in snapshot.units] == [("rows", case)]
    assert set(tables) == set(expected) and all(tables[n].equals(expected[n]) for n in expected)


def test_parquet_keeps_the_declared_types_and_a_geometry_column_is_geometry_wkb() -> None:
    plain = read({"format": "parquet"}, parquet())
    assert plain.schema.types == [pa.int32(), pa.date32(), pa.list_(pa.string()), pa.binary()]
    assert plain.column_names == ["ID", "opened", "tags", "shape"]
    geo = read({"format": "parquet"}, parquet({"crs": CRS("EPSG:4283").to_json_dict()}))
    assert geo.column_names == ["ID", "opened", "tags", "geometry_wkb"]
    assert geo["geometry_wkb"].to_pylist() == [b"\x01wkb"] and geo.schema.metadata is None


NOT_4283: list[dict[str, Any]] = [{}, {"crs": None}, {"crs": CRS("EPSG:3857").to_json_dict()}]


@pytest.mark.parametrize("geo", NOT_4283)
def test_a_geoparquet_in_another_crs_than_the_entrys_is_refused(geo: dict[str, Any]) -> None:
    with pytest.raises(ChangedShapeError, match="EPSG:4283"):  # no `crs` key is CRS84; a null one is unknown
        read({"format": "parquet"}, parquet(geo))
