"""Extractors, offline. The access extractor's tool calls run only where mdbtools is installed and an
.mdb is supplied (AMA_TEST_MDB); its parsers are tested on text in mdbtools' output formats."""

from __future__ import annotations

import io
import os
import shutil
import zipfile

import pyarrow as pa
import pyogrio.raw
import pytest
import shapely

from ama.stage import extract


def make_zip(files: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, data in sorted(files.items()):
            zf.writestr(name, data)
    return buf.getvalue()


def test_csv_keeps_every_row_and_extra_columns():
    csv_bytes = b"ID,Name,Name,\n1,a,b,c\n2,,x\n\n3,y,z,w,EXTRA\n"
    tables, skipped = extract.extract_original(csv_bytes, "t.csv", "csv")
    (t,) = tables
    assert skipped == []
    assert t.columns[:3] == ["ID", "Name", "Name_2"] and t.columns[3] == "column_4" and t.columns[4] == "column_5"
    assert len(t.rows) == 3 and t.expected_rows == 3
    assert t.rows[1]["Name"] is None  # an empty cell is null
    assert t.rows[2]["column_5"] == "EXTRA"  # a longer row is not cut off
    assert t.notes["blank_rows_skipped"] == 1


def test_csv_not_utf8_keeps_bytes_readable():
    tables, _ = extract.extract_original("A\ncafé\n".encode("cp1252"), "t.csv", "csv")
    assert tables[0].rows[0]["A"] == "café" and tables[0].notes["encoding"] == "cp1252"


def test_zip_recurses_and_reports_what_it_cannot_read():
    inner = make_zip({"deep.csv": b"X\n1\n"})
    data = make_zip({"a/one.csv": b"A,B\n1,2\n", "b/notes.pdf": b"%PDF", "nested.zip": inner, "../evil.csv": b"Z\n9\n"})
    tables, skipped = extract.extract_original(data, "pack.zip", "zip")
    names = sorted(t.name for t in tables)
    assert names == ["a/one.csv", "evil.csv", "nested.zip/deep.csv"]  # a zip-slip path is made safe, not followed
    assert [s.member for s in skipped] == ["b/notes.pdf"]


def test_xlsx_sheets_types_and_blank_rows():
    import datetime as dt
    import openpyxl

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Sheet One"
    ws.append(["id", "when", "n", "flag"])
    ws.append([1, dt.datetime(2020, 1, 2, 3, 4, 5), 1.5, True])
    ws.append([None, None, None, None])
    ws.append([2, None, "text", False])
    wb.create_sheet("Empty")
    buf = io.BytesIO()
    wb.save(buf)
    tables, _ = extract.extract_original(buf.getvalue(), "book.xlsx", "xlsx")
    by = {t.name: t for t in tables}
    assert set(by) == {"book.xlsx/Sheet One", "book.xlsx/Empty"}
    t = by["book.xlsx/Sheet One"]
    assert len(t.rows) == 2 and t.notes["blank_rows_skipped"] == 1
    assert t.rows[0]["when"] == dt.datetime(2020, 1, 2, 3, 4, 5) and t.rows[1]["n"] == "text"


def test_ogr_geopackage_and_shapefile(tmp_path):
    geoms = [shapely.to_wkb(shapely.Point(149.0, -35.0)), shapely.to_wkb(shapely.Point(150.0, -36.0))]
    import numpy as np

    data = [np.array([1, 2], dtype="int64"), np.array(["x", None], dtype=object)]
    gpkg = tmp_path / "t.gpkg"
    pyogrio.raw.write(
        str(gpkg),
        geometry=np.array(geoms, dtype=object),
        field_data=data,
        fields=["num", "txt"],
        geometry_type="Point",
        crs="EPSG:4283",
        layer="pts",
    )
    tables, skipped = extract.extract_original(gpkg.read_bytes(), "t.gpkg", "gpkg")
    (t,) = tables
    assert t.name == "t.gpkg/pts" and t.expected_rows == 2 and t.crs == "EPSG:4283" and t.geometry_type == "Point"
    assert t.rows == [{"num": 1, "txt": "x"}, {"num": 2, "txt": None}] and len(t.geoms) == 2
    shp = tmp_path / "s.shp"
    pyogrio.raw.write(
        str(shp),
        geometry=np.array(geoms, dtype=object),
        field_data=data,
        fields=["num", "txt"],
        geometry_type="Point",
        crs="EPSG:4326",
    )
    members = {p.name: p.read_bytes() for p in tmp_path.glob("s.*")}
    assert {".shp", ".shx", ".dbf"} <= {os.path.splitext(n)[1] for n in members}
    tables, skipped = extract.extract_original(make_zip(members), "s.zip", "zip")
    assert (
        [t.name for t in tables] == ["s.shp"] and tables[0].expected_rows == 2 and skipped == []
    )  # sidecars are not skipped files


# ---- access: parsers on mdbtools-format text


def test_mdb_csv_distinguishes_null_empty_memo_and_dates():
    s = extract.NULL_SENTINEL
    text = f'ID,Memo,When\n1,"line one\nline ""two""",2017-04-01 10:00:00\n2,"",{s}\n3,{s},{s}\n'
    cols, rows = extract.parse_mdb_csv(text)
    assert cols == ["ID", "Memo", "When"]
    assert rows[0]["Memo"] == 'line one\nline "two"' and rows[0]["When"] == "2017-04-01 10:00:00"
    assert rows[1]["Memo"] == "" and rows[1]["When"] is None and rows[2]["Memo"] is None


def test_access_kinds():
    k = extract.access_kind
    assert [
        k("Long Integer"),
        k("Integer"),
        k("Double"),
        k("DateTime"),
        k("Text (50)"),
        k("Memo/Hyperlink (SQL_LONGVARCHAR)"),
        k("Boolean"),
        k("Currency"),
    ] == ["int", "int", "float", "date", "string", "string", "bool", "float"]


def test_mdb_schema_parse_with_spaces_and_foreign_keys():
    text = """
CREATE TABLE [Company reports]
 (
	[Site ID]			Long Integer,
	[Report No]			Text (20),
	[Summary]			Memo/Hyperlink (SQL_LONGVARCHAR)
);

CREATE TABLE [Location]
 (
	[ID]			Long Integer NOT NULL,
	[Added]			DateTime
);

ALTER TABLE [Company reports] ADD CONSTRAINT [Company reports_Location_fk] FOREIGN KEY ([Site ID]) REFERENCES [Location]([ID]);
"""
    tables, rels = extract.parse_schema(text)
    assert tables["Company reports"] == [
        ("Site ID", "Long Integer"),
        ("Report No", "Text (20)"),
        ("Summary", "Memo/Hyperlink (SQL_LONGVARCHAR)"),
    ]
    assert tables["Location"][1] == ("Added", "DateTime")
    assert rels == [
        {
            "name": "Company reports_Location_fk",
            "origin": "Location.ID",
            "destination": "Company reports.Site ID",
            "cardinality": "1:n",
            "declared_by": "access",
        }
    ]


@pytest.mark.skipif(
    not shutil.which("mdb-tables") or not os.environ.get("AMA_TEST_MDB"),
    reason="needs mdbtools and an .mdb in AMA_TEST_MDB",
)
def test_access_extractor_row_counts_equal_mdb_count():
    path = os.environ["AMA_TEST_MDB"]
    data = open(path, "rb").read()
    tables, _ = extract.extract_original(data, os.path.basename(path), os.path.splitext(path)[1].lstrip("."))
    assert tables
    for t in tables:
        assert len(t.rows) == t.expected_rows


def test_mdb_header_with_a_comma_in_a_column_name_is_the_declared_name():
    text = "ID,Map Name (100,000),NOTE\n1,CHARTERS TOWERS,a\n2,CAIRNS,b\n"
    cols, rows = extract.parse_mdb_csv(text, ["ID", "Map Name (100,000)", "NOTE"])
    assert cols == ["ID", "Map Name (100,000)", "NOTE"] and rows[0] == {
        "ID": "1",
        "Map Name (100,000)": "CHARTERS TOWERS",
        "NOTE": "a",
    }
    bad_cols, _ = extract.parse_mdb_csv(text)  # without the declared names the header splits (the fault this guards)
    assert len(bad_cols) == 4


def test_schema_column_names_include_numeric_types_with_a_comma():
    text = "CREATE TABLE [Location]\n (\n\t[SITE_NO]\t\t\tNumeric (6, 0) NOT NULL, \n\t[Map Name (100,000)]\t\t\tText (60), \n\t[LAT94]\t\t\tNumeric (18, 16)\n);\n"
    assert extract.schema_column_names(text) == {"Location": ["SITE_NO", "Map Name (100,000)", "LAT94"]}


def test_parse_schema_reads_a_numeric_type_with_a_comma():
    text = "CREATE TABLE [T]\n (\n\t[SITE_NO]\t\t\tNumeric (6, 0) NOT NULL, \n\t[N]\t\t\tText (60)\n);\n"
    assert extract.parse_schema(text)[0]["T"] == [("SITE_NO", "Numeric (6, 0)"), ("N", "Text (60)")]
