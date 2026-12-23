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

from minetl.connectors import file_tables, registry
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


def test_a_nested_element_is_a_column_by_its_path_and_a_repeated_one_a_list() -> None:
    site = (
        "<Site><Id>1</Id><Place><Name>A</Name></Place>"
        "<Contaminant><Name>lead</Name><Media>soil</Media></Contaminant>"
        "<Contaminant><Name>zinc</Name><Media>water</Media></Contaminant></Site>"
    )
    bare = "<Site><Id>2</Id><Place/></Site>"
    table = read({"format": "xml", "record_tag": "Site"}, f"<r xmlns='urn:x'>{site}{bare}</r>".encode())
    assert table.column_names == ["Contaminant.Media", "Contaminant.Name", "Id", "Place.Name"]
    assert table.to_pylist() == [
        {"Contaminant.Media": ["soil", "water"], "Contaminant.Name": ["lead", "zinc"], "Id": "1", "Place.Name": "A"},
        {"Contaminant.Media": [], "Contaminant.Name": [], "Id": "2", "Place.Name": None},
    ]


def test_each_value_stays_with_the_element_that_held_it() -> None:
    body = b"<r><Site><C><Name>lead</Name><M>soil</M><M>air</M></C><C><Name>zinc</Name></C><C/></Site></r>"
    row = read({"format": "xml", "record_tag": "Site"}, body).to_pylist()[0]
    assert row == {"C.M": [["soil", "air"], [], []], "C.Name": ["lead", "zinc", None]}


def test_flat_records_and_mixed_content_read_as_before() -> None:
    """The shapes of the XML read today: flat records, repeated elements, one absent, one empty, records in a group."""
    body = (
        b"<places><group><place type='x'><name> A  b </name><alt>1</alt><alt></alt><note/></place></group>"
        b"<place><name>C</name><history>Some <i>old</i> mine</history></place></places>"
    )
    assert read({"format": "xml", "record_tag": "place"}, body).to_pylist() == [
        {"alt": ["1", ""], "history": None, "name": "A b", "note": None},
        {"alt": [], "history": "Some old mine", "name": "C", "note": None},
    ]


def test_the_lists_under_one_element_stay_aligned_over_a_gap() -> None:
    year = '<AnnualData FiscalYear="{}">{}</AnnualData>'
    held = year.format("2001", "<Amount>1</Amount><Closed>no</Closed>")
    gap = year.format("2002", "<Closed>no</Closed>")
    last = "<AnnualData><Amount unit='t'>3</Amount><Closed>yes</Closed></AnnualData>"
    body = f"<r><Site id='7'>{held}{gap}{last}</Site></r>".encode()
    row = read({"format": "xml", "record_tag": "Site", "attributes": True}, body).to_pylist()[0]
    assert row == {
        "@id": "7",
        "AnnualData.Amount": ["1", None, "3"],
        "AnnualData.Amount@unit": [None, None, "t"],
        "AnnualData.Closed": ["no", "no", "yes"],
        "AnnualData@FiscalYear": ["2001", "2002", None],
    }


def test_attributes_of_a_text_element_and_of_one_that_holds_others_are_columns() -> None:
    body = (
        b"<r><Site><Name xml:lang='en'>A</Name><Media code='s'><EN>soil</EN></Media></Site>"
        b"<Site><Name>B</Name><Media code=''/></Site></r>"
    )
    table = read({"format": "xml", "record_tag": "Site", "attributes": True}, body)
    assert table.to_pylist() == [
        {"Media.EN": "soil", "Media@code": "s", "Name": "A", "Name@lang": "en"},
        {"Media.EN": None, "Media@code": None, "Name": "B", "Name@lang": None},
    ]
    assert read({"format": "xml", "record_tag": "Site"}, body).column_names == ["Media.EN", "Name"]


def test_a_csv_with_no_header_takes_its_names_and_keeps_a_quote_as_a_character(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(file_tables, "_BATCH", 2)
    body = b'1\t"Big Mine\tAU\n2\tPit "B"\t\n3\t\tCL\n'
    options = {"delimiter": "\t", "quoting": False, "columns": ["id", "name", "country"]}
    table = read(options, body)
    assert table.to_pylist() == [
        {"id": "1", "name": '"Big Mine', "country": "AU"},
        {"id": "2", "name": 'Pit "B"', "country": None},
        {"id": "3", "name": None, "country": "CL"},
    ]
    assert table["id"].num_chunks == 1
    with pytest.raises(ChangedShapeError, match="empty"):
        read(options, b"")
