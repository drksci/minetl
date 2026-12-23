"""The `file` connector's zipped shapefile and geodatabase formats, on small files GDAL writes here."""

from __future__ import annotations

# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportMissingTypeStubs=false
# (pyogrio, shapely and pyarrow ship partial types)
import asyncio
import io
import tempfile
import zipfile
from collections.abc import Mapping
from functools import cache
from pathlib import Path
from typing import Any, cast

import numpy as np
import pyogrio
import pytest
import shapely
from test_minetl_wfs import URL

from minetl.connectors import registry
from minetl.connectors.ports import Connector, ConnectorContext, ConnectorSpec
from minetl.core.errors import ChangedShapeError, TransientError
from minetl.core.http import HttpClient, HttpResponse
from minetl.harness.adapter_contract import assert_adapter_contract
from minetl.landing.check import check
from minetl.landing.connector import ConnectorAdapter, adapter_of

SOURCE = "xx_test_ogr"
POINT = bytes(shapely.to_wkb(shapely.Point(1, 2), byte_order=1))
NAMES = {"shapefile": "mines.shp", "gdb": "mines.gdb"}
DRIVERS = {"shapefile": "ESRI Shapefile", "gdb": "OpenFileGDB"}


class Served:
    def __init__(self, body: bytes) -> None:
        self.body = body

    def get(self, url: str, params: Mapping[str, str | int] | None = None, **kw: Any) -> HttpResponse:
        if to := kw.get("to"):
            to.write_bytes(self.body)
            return HttpResponse(200, {}, b"")
        return HttpResponse(200, {}, self.body)


class Down:
    def get(self, url: str, params: Mapping[str, str | int] | None = None, **kw: Any) -> HttpResponse:
        raise TransientError("HTTP 503")


@cache
def archive(kind: str, *, encoding: str | None = None, rows: int = 2) -> bytes:
    from pyogrio.raw import write

    with tempfile.TemporaryDirectory() as folder:
        write(
            str(Path(folder) / NAMES[kind]),
            geometry=np.array([POINT, None] + [POINT] * (rows - 2), dtype=object),
            field_data=[
                np.array(["007", "Zz"] + [f"{i:03d}" for i in range(2, rows)], dtype=object),
                np.array([1.5, 2.0] + [float(i) for i in range(2, rows)]),
            ],
            fields=["code", "area"],
            driver=DRIVERS[kind],
            geometry_type="Point",
            crs="EPSG:4326",
            layer="mines",
        )
        if encoding:  # the second row's code becomes a byte the declared encoding does not have
            dbf = Path(folder) / "mines.dbf"
            dbf.write_bytes(dbf.read_bytes().replace(b"Zz", b"\xffz"))
            (Path(folder) / "mines.cpg").write_text(encoding)
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w") as z:
            for path in sorted(Path(folder).rglob("*")):
                if path.is_file():
                    z.write(path, f"data/{path.relative_to(folder)}")
        return out.getvalue()


def build(kind: str, http: object, crs: str = "EPSG:4326") -> Connector:
    return registry.build(entry(kind, crs), ConnectorContext(http=cast("HttpClient", http), staging=None))  # type: ignore[arg-type]


def entry(kind: str, crs: str = "EPSG:4326") -> ConnectorSpec:
    return ConnectorSpec(source_id=SOURCE, kind="file", url=URL, crs=crs, options={"format": kind, "archive": "zip"})


def adapter(kind: str, fake: object) -> ConnectorAdapter:
    return ConnectorAdapter(SOURCE, lambda http: build(kind, http), cast("HttpClient", fake))


@pytest.mark.parametrize("kind", NAMES)
def test_a_zipped_file_passes_the_adapter_contract(kind: str, tmp_path: Path) -> None:
    body = archive(kind)
    asyncio.run(
        assert_adapter_contract(
            lambda: adapter(kind, Served(body)),
            lambda: adapter(kind, Down()),
            tmp_path,
            expect_columns=("code", "geometry_wkb"),
        )
    )


@pytest.mark.parametrize("kind", NAMES)
def test_columns_keep_their_declared_types(kind: str) -> None:
    connector = build(kind, Served(archive(kind)))
    table = connector.decode(list(connector.pages()))["mines"]
    assert table["code"].to_pylist() == ["007", "Zz"]
    assert str(table.schema.field("area").type) == "double"
    assert table["geometry_wkb"].to_pylist() == [POINT, None]
    assert ("OBJECTID" in table.column_names) == (kind == "gdb")
    assert "geometry_error" not in table.column_names


def test_text_that_is_not_in_the_declared_encoding_is_null_with_the_column_named() -> None:
    connector = build("shapefile", Served(archive("shapefile", encoding="UTF-8")))
    table = connector.decode(list(connector.pages()))["mines"]
    assert table["code"].to_pylist() == ["007", None]
    assert table["decode_error"].to_pylist() == [None, "not valid text: code"]


def test_the_entry_can_name_the_shapefiles_it_reads() -> None:
    body = archive("shapefile")
    spec = ConnectorSpec(
        source_id=SOURCE,
        kind="file",
        url=URL,
        options={"format": "shapefile", "archive": "zip", "member": ["data/mines.shp", "data/gone.shp"]},
    )
    connector = registry.build(spec, ConnectorContext(http=cast("HttpClient", Served(body)), staging=None))  # type: ignore[arg-type]
    with pytest.raises(ChangedShapeError, match="gone"):
        connector.decode(list(connector.pages()))


@pytest.mark.parametrize("kind", NAMES)
def test_a_layer_in_another_crs_is_refused(kind: str) -> None:
    connector = build(kind, Served(archive(kind)), crs="EPSG:3857")
    with pytest.raises(ChangedShapeError, match="EPSG:3857"):
        connector.decode(list(connector.pages()))


def rows_read(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    """The rows GDAL handed over, one entry a layer read."""
    read, counts = pyogrio.read_arrow, list[int]()

    def counted(*args: Any, **kwargs: Any) -> Any:
        meta, table = read(*args, **kwargs)
        counts.append(table.num_rows)
        return meta, table

    monkeypatch.setattr(pyogrio, "read_arrow", counted)
    return counts


@pytest.mark.parametrize("kind", NAMES)
def test_a_sample_reads_one_feature_of_a_layer_of_many(kind: str, monkeypatch: pytest.MonkeyPatch) -> None:
    served = cast("HttpClient", Served(archive(kind, rows=500)))
    counts = rows_read(monkeypatch)
    sample = adapter_of(entry(kind), served, None, limit=1)  # type: ignore[arg-type]
    result = asyncio.run(check(sample, expect_columns=("code", "geometry_wkb")))
    assert (result.is_ok, result.row_count) == (True, 1), result.detail
    assert counts == [1]


@pytest.mark.parametrize("kind", NAMES)
def test_without_a_limit_every_feature_is_decoded(kind: str, monkeypatch: pytest.MonkeyPatch) -> None:
    body = archive(kind, rows=500)
    counts = rows_read(monkeypatch)
    whole = adapter_of(entry(kind), cast("HttpClient", Served(body)), None)  # type: ignore[arg-type]
    result = asyncio.run(check(whole))
    assert result.row_count == 500, result.detail
    assert counts == [500]
    connector = build(kind, Served(body))
    table = connector.decode(list(connector.pages()))["mines"]
    assert table["code"].to_pylist() == ["007", "Zz"] + [f"{i:03d}" for i in range(2, 500)]
    assert table["area"].to_pylist() == [1.5, 2.0] + [float(i) for i in range(2, 500)]
    assert table["geometry_wkb"].to_pylist() == [POINT, None] + [POINT] * 498
