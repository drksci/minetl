"""Landing over a fake document server: the adapter contract for the `file` connector in the formats of
`serving.CASES`, and what its readers make of a document."""

from __future__ import annotations

import asyncio
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pyarrow as pa
import pytest
from pyproj import CRS
from test_minetl_wfs import URL

from minetl.connectors import file_tables
from minetl.core.errors import ChangedShapeError
from minetl.harness.adapter_contract import assert_adapter_contract
from rebuild.serving import CASES, Down, Served, adapter, connector, parquet, source_spec


def read(options: Mapping[str, Any], body: bytes) -> pa.Table:
    """The one table of the document `body`, as the connector of these options reads it."""
    spec = source_spec("file", URL, "EPSG:4283", **{"format": "csv", **options})
    reading = connector(spec, Served(body))
    return reading.decode(list(reading.pages()))["data"]


@pytest.mark.parametrize("name", [name for name in CASES if name.startswith("file")])
def test_the_file_connector_passes_the_adapter_contract(name: str, tmp_path: Path) -> None:
    case = CASES[name]
    asyncio.run(
        assert_adapter_contract(
            lambda: adapter(case.spec, case.serve()),
            lambda: adapter(case.spec, Down()),
            tmp_path,
            expect_columns=(case.column,),
        )
    )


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
