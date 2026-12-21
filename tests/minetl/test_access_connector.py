"""The `access` connector (S1.2c), fast tier: the parsing layer on recorded mdbtools output, the Parquet mapping,
and the CocoIndex component with mdbtools replaced by recorded answers (no Access fixture is needed or shipped)."""

from __future__ import annotations

# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportUnknownParameterType=false, reportUnknownLambdaType=false, reportMissingTypeStubs=false
# (pyarrow and cocoindex ship partial types)
import hashlib
import io
import json
import pathlib
import zipfile
from datetime import datetime
from decimal import Decimal

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from minetl.connectors import access, mdbtools, staged
from minetl.connectors.mdbtools import NULL_SENTINEL, Column
from minetl.core.errors import ChangedShapeError
from minetl.core.status import Outcome

SCHEMA = """
CREATE TABLE [Location]
 (
	[SITE_NO]			Numeric (6, 0) NOT NULL, 
	[Name]			Text (60), 
	[Map Name (100,000)]			Text (20), 
	[Lat]			Numeric (18, 16), 
	[Opened]			DateTime, 
	[Ok]			Boolean NOT NULL, 
	[Grade]			Double, 
	[Blob]			OLE
);

CREATE TABLE [Company reports]
 (
	[Id]			Long Integer, 
	[Note]			Memo/Hyperlink (255)
);
"""
N = NULL_SENTINEL
CSV = (
    "SITE_NO,Name,Map Name (100,000),Lat,Opened,Ok,Grade,Blob\n"
    f'36271,"Vulcan, ""north""",,-17.0123456789012345,2017-04-01 00:00:00,1,{N},ff00\n'
    f'7,{N},"",{N},1900-01-00 00:00:00,0,2.5,{N}\n'
    '8,"two\nlines",A,1.5,2017-04-02 13:14:15,1,0,\n'
)


def test_parse_schema_keeps_types_requiredness_and_names_with_spaces():
    t = mdbtools.parse_schema(SCHEMA)
    assert list(t) == ["Location", "Company reports"]
    loc = t["Location"]
    assert loc[0] == Column("SITE_NO", "Numeric (6, 0)", True)
    assert loc[2] == Column("Map Name (100,000)", "Text (20)", False)
    assert [c.access_type for c in loc[3:5]] == ["Numeric (18, 16)", "DateTime"]
    assert t["Company reports"][1].access_type == "Memo/Hyperlink (255)"


def test_header_with_a_comma_in_a_column_name_uses_the_declared_names():
    declared = [c.name for c in mdbtools.parse_schema(SCHEMA)["Location"]]
    cols, rows = mdbtools.parse_csv(CSV, declared)
    assert cols == declared
    assert len(rows) == 3 and all(len(r) == len(cols) for r in rows)
    assert rows[0][1] == 'Vulcan, "north"' and rows[2][1] == "two\nlines"


def test_null_is_none_and_empty_string_stays_empty():
    _, rows = mdbtools.parse_csv(CSV, [c.name for c in mdbtools.parse_schema(SCHEMA)["Location"]])
    assert rows[0][2] == "" and rows[0][6] is None  # "" kept, NULL None
    assert rows[1][1] is None and rows[1][2] == ""


def test_a_short_row_is_a_changed_shape():
    with pytest.raises(ChangedShapeError):
        mdbtools.parse_csv("a,b\n1\n")


@pytest.mark.parametrize(
    ("access_type", "arrow"),
    [
        ("Numeric (6, 0)", pa.int64()),
        ("Numeric (18, 16)", pa.decimal128(18, 16)),
        ("Numeric (6, 2)", pa.decimal128(6, 2)),
        ("Long Integer", pa.int64()),
        ("Byte", pa.int64()),
        ("Double", pa.float64()),
        ("Single", pa.float32()),
        ("Boolean", pa.bool_()),
        ("DateTime", pa.timestamp("s")),
        ("Currency", pa.decimal128(19, 4)),
        ("Text (60)", pa.string()),
        ("Memo/Hyperlink (255)", pa.string()),
        ("OLE", pa.binary()),
        ("Replication ID", pa.string()),
        ("Something New", pa.string()),
    ],
)
def test_arrow_type_mapping(access_type: str, arrow: pa.DataType):
    assert access.arrow_type(access_type) == arrow


def test_slugs_are_stable_and_clashes_get_a_hash():
    s = access.slugs(["Company reports", "Location", "Company_reports"])
    assert s["Location"] == "location"
    assert s["Company reports"] != s["Company_reports"] and s["Company reports"].startswith("company_reports_")
    assert access.slugs(["Company reports", "Location", "Company_reports"]) == s


def _fake_tools(monkeypatch: pytest.MonkeyPatch, csv_text: str = CSV, count: int = 3) -> list[str]:
    calls: list[str] = []

    def rows(path: pathlib.Path, table: str, declared: list[str] | None = None):
        calls.append(table)
        yield from mdbtools._read(io.StringIO(csv_text if table == "Location" else "Id,Note\n", newline=""), declared)  # pyright: ignore[reportPrivateUsage]

    monkeypatch.setattr(mdbtools, "rows", rows)
    monkeypatch.setattr(mdbtools, "count", lambda p, t: count if t == "Location" else 0)
    monkeypatch.setattr(mdbtools, "table_names", lambda p: ["Location", "Company reports"])
    monkeypatch.setattr(mdbtools, "schema_text", lambda p: SCHEMA)
    monkeypatch.setattr(mdbtools, "version", lambda: "mdbtools vTEST")
    return calls


def test_export_table_types_nulls_and_metadata(monkeypatch: pytest.MonkeyPatch):
    _fake_tools(monkeypatch)
    declared = mdbtools.parse_schema(SCHEMA)["Location"]
    out = access.export_table(pathlib.Path("x.mdb"), "Location", declared)
    assert (out.rows, out.expected_rows) == (3, 3)
    f = io.BytesIO(out.data)
    t = pq.read_table(f)
    r = t.to_pylist()
    assert r[0]["SITE_NO"] == 36271 and r[0]["Lat"] == Decimal("-17.0123456789012345") and r[0]["Blob"] == b"\xff\x00"
    assert r[0]["Grade"] is None and r[0]["Map Name (100,000)"] == "" and r[1]["Name"] is None
    assert r[0]["Opened"] == datetime(2017, 4, 1) and r[1]["Opened"] is None  # day-zero date: null, counted
    assert r[1]["Ok"] is False and r[2]["Blob"] == b""
    meta = pq.read_metadata(io.BytesIO(out.data)).metadata
    assert meta is not None and json.loads(meta[b"minetl_unrepresentable_dates"]) == {"Opened": 1}
    assert t.schema.field("SITE_NO").metadata == {b"access_type": b"Numeric (6, 0)", b"access_required": b"true"}
    assert t.schema.metadata is not None and t.schema.metadata[b"access_table"] == b"Location"


def test_row_count_must_equal_mdb_count(monkeypatch: pytest.MonkeyPatch):
    _fake_tools(monkeypatch, count=4)
    with pytest.raises(ChangedShapeError, match="mdb-count"):
        access.export_table(pathlib.Path("x.mdb"), "Location", mdbtools.parse_schema(SCHEMA)["Location"])


def test_export_is_deterministic(monkeypatch: pytest.MonkeyPatch):
    _fake_tools(monkeypatch)
    d = mdbtools.parse_schema(SCHEMA)["Location"]
    a = access.export_table(pathlib.Path("x.mdb"), "Location", d).data
    assert a == access.export_table(pathlib.Path("x.mdb"), "Location", d).data


def _zip(tmp_path: pathlib.Path, payload: bytes = b"not really an mdb") -> pathlib.Path:
    p = tmp_path / "in" / "db.zip"
    p.parent.mkdir()
    with zipfile.ZipFile(p, "w") as z:
        z.writestr("Data/DB 2017.mdb", payload)
        z.writestr("Data/readme.pdf", b"%PDF")
    return p


def test_stage_is_by_hash_idempotent_and_checks_the_pin(tmp_path: pathlib.Path):
    z = _zip(tmp_path)
    digest = hashlib.sha256(z.read_bytes()).hexdigest()
    s = staged.stage(tmp_path / "root", "p", z, expect_sha256=digest)
    assert s.path.name == f"{digest}.zip" and s.bucket_key == f"staged/p/{digest}.zip" and s.bytes == z.stat().st_size
    assert staged.stage(tmp_path / "root", "p", z) == s
    with pytest.raises(ChangedShapeError):
        staged.stage(tmp_path / "root", "p", z, expect_sha256="0" * 64)


def test_run_is_memoised_and_a_changed_database_reexports(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch):
    calls = _fake_tools(monkeypatch)
    root = tmp_path / "root"
    s = staged.stage(root, "au_test_db", _zip(tmp_path))
    first = access.run_access(root, "au_test_db", s)
    assert first.outcome is Outcome.OK and first.exported_this_run == 2 and first.total_rows == 3
    assert first.database == "Data/DB 2017.mdb" and first.mdbtools == "mdbtools vTEST"
    assert sorted(p.name for p in (root / "source" / "au_test_db").iterdir()) == [
        "company_reports.parquet",
        "location.parquet",
    ]
    assert [t.rows for t in first.tables] == [t.expected_rows for t in first.tables]

    calls.clear()
    second = access.run_access(root, "au_test_db", s)
    assert second.exported_this_run == 0 and calls == []  # nothing re-exported
    assert [t.sha256 for t in second.tables] == [t.sha256 for t in first.tables]
    assert len(list((root / "runs").iterdir())) == 2

    z2 = tmp_path / "in2" / "db.zip"
    z2.parent.mkdir()
    (tmp_path / "y").mkdir()
    z2.write_bytes(_zip(tmp_path / "y", b"changed").read_bytes())
    third = access.run_access(root, "au_test_db", staged.stage(root, "au_test_db", z2))
    assert third.exported_this_run == 2


def test_one_failing_table_fails_the_run_and_leaves_the_others(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch):
    _fake_tools(monkeypatch, count=99)  # Location's count is wrong; Company reports is fine
    root = tmp_path / "root"
    rec = access.run_access(root, "au_test_db", staged.stage(root, "au_test_db", _zip(tmp_path)))
    assert rec.outcome is Outcome.FAILED
    assert [t.table for t in rec.tables] == ["Company reports"]


@pytest.mark.skipif(not __import__("shutil").which("mdb-tables"), reason="mdbtools is not installed")
def test_tools_report_a_version():
    assert mdbtools.version()
