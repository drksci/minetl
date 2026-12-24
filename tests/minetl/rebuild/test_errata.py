"""The list of errata: its shape, what becomes of each row against the stored tables, and the commands that say so
(change `errata`, tasks 1.1 and 2.1 to 2.4). Every table here is written by the test."""

from __future__ import annotations

import asyncio
import csv
import io
import itertools
import json
from collections.abc import Mapping
from dataclasses import fields
from datetime import UTC, datetime
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
import shapely
from typer.testing import CliRunner, Result

from minetl.connectors.file_tables import csv_table
from minetl.connectors.ports import DATA
from minetl.contracts import sha256_hex, table_path
from minetl.contracts.columns import FILE_ID
from minetl.contracts.names import check_source_id
from minetl.contracts.paths import ERRATA_SOURCE
from minetl.contracts.records import SCHEMA_FOLDER, Erratum
from minetl.contracts.types import ErratumOp, ErratumRelation, ErratumState
from minetl.runner.__main__ import app
from minetl.runner.errata import COLUMNS, ErrataError, Outcome, check, read_list
from minetl.store.files import FsFiles

pytestmark = pytest.mark.fast

SOURCE = "au_x_mines"
LONG = "Hidden words " * 20
POINT = shapely.Point(145.123456789012, -16.5)
AREA = shapely.Point(145, -16).buffer(1)  # its WKT is over 200 characters
ROW: dict[str, str] = {
    "id": "e1",
    "source": SOURCE,
    "table": DATA,
    "key_column": "site_no",
    "key": "1",
    "column": "depth",
    "op": "replace",
    "match_value": "2015",
    "value": "20.15",
    "reason": "metres typed as millimetres",
    "evidence": "https://example.org/report",
    "author": "a reader",
    "written_on": "2026-12-24",
}
ONLY_A_GUARD = {"column": "", "value": "", "match_column": "name", "match_value": "Secret Lode"}
PAIR = {"column": "same_as", "value": "au_y_mines:7", "match_column": "name", "match_value": "Secret Lode"}
OF_OP: dict[ErratumOp, dict[str, str]] = {
    ErratumOp.REPLACE: {},
    ErratumOp.CLEAR: {"value": ""},
    ErratumOp.EXCLUDE: ONLY_A_GUARD,
    ErratumOp.LINK: PAIR,
    ErratumOp.UNLINK: PAIR,
    ErratumOp.NOTE: {"value": ""},
}


def _row(op: ErratumOp = ErratumOp.REPLACE, /, **cells: str) -> dict[str, str]:
    return {**ROW, "op": op, **OF_OP[op], **cells}


def _csv(*rows: Mapping[str, str]) -> bytes:
    out = io.StringIO()
    writer = csv.DictWriter(out, COLUMNS, restval="")
    writer.writeheader()
    writer.writerows(rows)
    return out.getvalue().encode()


# 1.1 the shape


@pytest.mark.parametrize("op", ErratumOp)
def test_a_row_of_each_operation_is_accepted(op: ErratumOp) -> None:
    (erratum,) = read_list(_csv(_row(op)))
    assert (erratum.op, erratum.id) == (op, "e1")


ALWAYS = ("source", "table", "key_column", "key", "op", "reason", "evidence", "author", "written_on")
NEEDS = {
    ErratumOp.REPLACE: ("column", "value"),
    ErratumOp.CLEAR: ("column",),
    ErratumOp.EXCLUDE: ("match_column",),
    ErratumOp.LINK: ("column", "match_column", "value"),
    ErratumOp.UNLINK: ("column", "match_column", "value"),
    ErratumOp.NOTE: ("column",),
}


@pytest.mark.parametrize(("op", "column"), [(op, c) for op in ErratumOp for c in (*ALWAYS, *NEEDS[op])])
def test_a_missing_part_is_refused_by_name(op: ErratumOp, column: str) -> None:
    with pytest.raises(ErrataError) as refused:
        read_list(_csv(_row(op, **{column: ""})))
    assert str(refused.value).splitlines() == [f"e1: {column} is missing"]


def test_a_row_with_no_id_is_named_by_its_place() -> None:
    with pytest.raises(ErrataError, match=r"^row 2: id is missing$"):
        read_list(_csv(_row(), _row(id="")))


@pytest.mark.parametrize(
    ("op", "cells", "column"),
    [
        (ErratumOp.REPLACE, {"op": "Hidden"}, "op"),
        (ErratumOp.REPLACE, {"source": "Hidden"}, "source"),
        (ErratumOp.REPLACE, {"evidence": "Hidden"}, "evidence"),
        (ErratumOp.REPLACE, {"written_on": "2026-13-45"}, "written_on"),
        (ErratumOp.CLEAR, {"value": "Hidden"}, "value"),
        (ErratumOp.EXCLUDE, {"value": "Hidden"}, "value"),
        (ErratumOp.NOTE, {"value": "Hidden"}, "value"),
        (ErratumOp.LINK, {"column": "Hidden"}, "column"),
        (ErratumOp.LINK, {"value": "Hidden"}, "value"),
    ],
)
def test_a_cell_that_does_not_fit_is_refused_by_name_and_not_shown(
    op: ErratumOp, cells: dict[str, str], column: str
) -> None:
    with pytest.raises(ErrataError) as refused:
        read_list(_csv(_row(op, **cells)))
    assert str(refused.value).startswith(f"e1: {column} ")
    assert "Hidden" not in str(refused.value)


def test_a_list_is_refused_whole_for_a_repeated_id_a_pair_both_ways_or_another_header() -> None:
    with pytest.raises(ErrataError, match=r"^e1: id is repeated$"):
        read_list(_csv(_row(), _row(key="2")))
    other_way = _row(ErratumOp.UNLINK, id="e2", source="au_y_mines", key="7", value=f"{SOURCE}:1")
    for rows in itertools.permutations([_row(ErratumOp.LINK), other_way]):
        with pytest.raises(ErrataError, match=r"^e1: value is the pair that e2 unlinks$"):
            read_list(_csv(*rows))
    with pytest.raises(ErrataError, match="header"):
        read_list(b"id,source\n")
    with pytest.raises(ErrataError):
        read_list(b"")
    with pytest.raises(ErrataError, match="UTF-8"):
        read_list(_csv(_row()) + b"\xff\n")
    assert read_list(_csv()) == []  # a header and no rows is an empty list


def test_the_schema_has_the_names_of_the_contracts() -> None:
    schema = json.loads((SCHEMA_FOLDER / "erratum.json").read_text())
    assert schema["properties"]["op"]["enum"] == list(ErratumOp)
    assert list(schema["properties"]) == [f.name for f in fields(Erratum)]
    ruled: list[str] = [op for rule in schema["allOf"] for op in rule["if"]["properties"]["op"]["enum"]]
    assert sorted(ruled) == sorted(ErratumOp)
    (relations,) = [r["then"]["properties"]["column"]["enum"] for r in schema["allOf"] if "link" in str(r["if"])]
    assert relations == list(ErratumRelation)
    assert check_source_id(ERRATA_SOURCE)


# 2.1 what becomes of each


def _store(tmp: Path, *parts: pa.Table, source: str = SOURCE) -> FsFiles:
    for n, part in enumerate(parts):
        path = tmp / "store" / table_path(source, DATA, n)
        path.parent.mkdir(parents=True, exist_ok=True)
        pq.write_table(part, path)
    return FsFiles(f"file://{tmp / 'store'}")


def _mines() -> pa.Table:
    return pa.table(
        {
            "site_no": pa.array([1, 2, 3, 3], pa.int32()),
            "ref": ["A1", "A2", "A3", "A4"],
            "name": ["Secret Lode", " padded ", None, "Twin"],
            "depth": [2015.0, 20.15, None, 7.0],
            "notes": ["short", LONG, None, ""],
            "found": pa.array([datetime(2099, 1, 1, 3, tzinfo=UTC)] * 4, pa.timestamp("ms", "UTC")),
            "metals": [["gold", "tin"], [], None, ["tin"]],
            "geometry_wkb": pa.array([shapely.to_wkb(POINT), shapely.to_wkb(AREA), None, None], pa.binary()),
        }
    )


def _check(store: FsFiles, *rows: Mapping[str, str]) -> list[Outcome]:
    return asyncio.run(check(read_list(_csv(*rows)), store))


def _state(store: FsFiles, *rows: Mapping[str, str]) -> ErratumState:
    return _check(store, *rows)[0].state


def _bytes(tmp: Path) -> dict[str, bytes]:
    return {str(p): p.read_bytes() for p in sorted((tmp / "store").rglob("*")) if p.is_file()}


@pytest.mark.parametrize(
    ("op", "cells", "state"),
    [
        (ErratumOp.REPLACE, {}, ErratumState.APPLIED),
        (ErratumOp.REPLACE, {"match_value": "2015.0"}, ErratumState.APPLIED),  # the same double
        (ErratumOp.REPLACE, {"match_column": "name", "match_value": "Secret Lode"}, ErratumState.APPLIED),
        (ErratumOp.REPLACE, {"match_value": "205"}, ErratumState.STALE),
        (ErratumOp.REPLACE, {"match_value": ""}, ErratumState.STALE),
        (ErratumOp.REPLACE, {"key": "2"}, ErratumState.ADOPTED),
        (ErratumOp.CLEAR, {}, ErratumState.APPLIED),
        (ErratumOp.CLEAR, {"key_column": "ref", "key": "A3"}, ErratumState.ADOPTED),
        (ErratumOp.EXCLUDE, {}, ErratumState.APPLIED),
        (ErratumOp.EXCLUDE, {"key": "2"}, ErratumState.STALE),
        (ErratumOp.EXCLUDE, {"key": "2", "match_value": "padded"}, ErratumState.STALE),  # not trimmed
        (ErratumOp.EXCLUDE, {"key": "2", "match_value": " padded "}, ErratumState.APPLIED),
        (ErratumOp.LINK, {}, ErratumState.APPLIED),
        (ErratumOp.UNLINK, {"match_value": "Another"}, ErratumState.STALE),
        (ErratumOp.NOTE, {}, ErratumState.RECORDED),
        (ErratumOp.NOTE, {"match_value": "1"}, ErratumState.STALE),
    ],
)
def test_the_state_of_one_erratum(tmp_path: Path, op: ErratumOp, cells: dict[str, str], state: ErratumState) -> None:
    store = _store(tmp_path, _mines())
    before = _bytes(tmp_path)
    assert _check(store, _row(op, **cells)) == [Outcome("e1", state, 1)]
    assert _bytes(tmp_path) == before


@pytest.mark.parametrize(
    ("cells", "found", "reason"),
    [
        ({"source": "au_z_none"}, 0, "no such table is stored"),
        ({"table": "other"}, 0, "no such table is stored"),
        ({"key_column": "nope"}, 0, "no column nope"),
        ({"key": "99"}, 0, "the key finds no record"),
        ({"key": "one"}, 0, "the key finds no record"),
        ({"key": "3"}, 2, "the key finds more than one record"),
        ({"column": "nope"}, 1, "no column nope"),
        ({"match_column": "nope"}, 1, "no column nope"),
        ({"value": "twenty"}, 1, "value is not a double"),
    ],
)
def test_what_an_erratum_cannot_be_matched_with_is_said(
    tmp_path: Path, cells: dict[str, str], found: int, reason: str
) -> None:
    store = _store(tmp_path, _mines())
    assert _check(store, _row(**cells)) == [Outcome("e1", ErratumState.UNMATCHED, found, reason)]


def test_two_for_one_cell_conflict_in_any_order_and_however_the_record_is_named(tmp_path: Path) -> None:
    store = _store(tmp_path, _mines())
    rows = [
        _row(),
        _row(id="e2", key_column="ref", key="A1", value="21"),
        _row(ErratumOp.NOTE, id="e3"),
        _row(id="e4", column="name", match_value="Secret Lode", value="Open Lode"),
        _row(id="e5", value="22", match_value="1"),  # stale, so in nobody's way
        _row(id="e6", key="2", value="9", match_value="20.15"),
    ]
    wanted = {
        "e1": ErratumState.CONFLICT,
        "e2": ErratumState.CONFLICT,
        "e3": ErratumState.RECORDED,
        "e4": ErratumState.APPLIED,
        "e5": ErratumState.STALE,
        "e6": ErratumState.APPLIED,
    }
    for order in itertools.permutations(rows):
        found = _check(store, *order)
        assert [o.id for o in found] == [r["id"] for r in order]
        assert {o.id: o.state for o in found} == wanted


def test_an_exclude_conflicts_with_all_but_a_note(tmp_path: Path) -> None:
    store = _store(tmp_path, _mines())
    exclude, note = _row(ErratumOp.EXCLUDE), _row(ErratumOp.NOTE, id="e2")
    assert [o.state for o in _check(store, exclude, note)] == [ErratumState.APPLIED, ErratumState.RECORDED]
    for other in (_row(id="e3"), _row(ErratumOp.LINK, id="e3")):
        states = [o.state for o in _check(store, exclude, note, other)]
        assert states == [ErratumState.CONFLICT, ErratumState.RECORDED, ErratumState.CONFLICT]


def test_a_file_fetched_again_is_one_record_and_its_last_part_counts(tmp_path: Path) -> None:
    first = pa.table({FILE_ID: ["f1", "f2"], "site_no": [1, 2], "depth": [5.0, 6.0]})
    again = pa.table({FILE_ID: ["f1"], "site_no": [1], "depth": [2015.0], "name": ["Secret Lode"]})
    store = _store(tmp_path, first, again)
    assert _check(store, _row()) == [Outcome("e1", ErratumState.APPLIED, 1)]
    assert _state(store, _row(match_value="5")) == ErratumState.STALE
    assert _state(store, _row(key="2", column="name", match_value="")) == ErratumState.APPLIED  # no such column then


def test_a_record_that_only_a_replaced_file_had_is_not_found(tmp_path: Path) -> None:
    first = pa.table({FILE_ID: ["f1", "f2"], "site_no": [1, 2], "depth": [2015.0, 6.0]})
    again = pa.table({FILE_ID: ["f1"], "site_no": [9], "depth": [2015.0]})
    store = _store(tmp_path, first, again)
    assert _check(store, _row()) == [Outcome("e1", ErratumState.UNMATCHED, 0, "the key finds no record")]


# 2.2 the command


def _errata(tmp: Path, *args: str) -> Result:
    return CliRunner().invoke(app, ["errata", *args, "--store", f"file://{tmp / 'store'}"])


def _file(tmp: Path, *rows: Mapping[str, str]) -> str:
    path = tmp / "errata.csv"
    path.write_bytes(_csv(*rows))
    return str(path)


def test_a_malformed_file_exits_1_and_names_the_id_and_the_column(tmp_path: Path) -> None:
    result = _errata(tmp_path, "--file", _file(tmp_path, _row(), _row(id="e2", reason="")))
    assert result.exit_code == 1
    assert "e2: reason is missing" in result.output
    assert ErratumState.UNMATCHED not in result.output  # none of its rows is looked at


def test_the_command_prints_ids_states_and_counts_and_no_publishers_value(tmp_path: Path) -> None:
    _store(tmp_path, _mines())
    before = _bytes(tmp_path)
    rows = [
        _row(),
        _row(ErratumOp.CLEAR, id="e2", column="notes", key="2", match_value=LONG),
        _row(id="e3", column="name", match_value="Other", value="Third"),
    ]
    result = _errata(tmp_path, "--file", _file(tmp_path, *rows))
    assert result.exit_code == 0, result.output
    assert [line.split() for line in result.output.splitlines()] == [
        ["applied", "e1", "records=1"],
        ["applied", "e2", "records=1"],
        ["stale", "e3", "records=1"],
        ["applied", "2", "stale", "1"],
    ]
    for value in ("2015", "20.15", "Secret", "Hidden", "Other", "Third"):
        assert value not in result.output
    assert _bytes(tmp_path) == before


def _land(tmp: Path, *rows: Mapping[str, str]) -> None:
    """The list as the connector's decoder would leave it in the store."""
    _store(tmp, csv_table(_csv(*rows)), source=ERRATA_SOURCE)


def test_without_a_file_the_stored_list_is_read_and_no_list_is_not_an_empty_one(tmp_path: Path) -> None:
    _store(tmp_path, _mines())
    none = _errata(tmp_path)
    assert (none.exit_code, none.output.strip()) == (1, "no list of errata is stored")
    _land(tmp_path)
    empty = _errata(tmp_path)
    assert (empty.exit_code, empty.output.strip()) == (0, "no errata")
    _land(tmp_path, _row())
    assert _errata(tmp_path).output.split() == ["applied", "e1", "records=1", "applied", "1"]


# 2.3 the draft


def _draft(tmp: Path, key: str, column: str, *, key_column: str = "ref", reason: str = "looks wrong") -> Result:
    cell = [SOURCE, DATA, key_column, key, column]
    return _errata(tmp, "draft", *cell, "--reason", reason, "--author", "a reader")


@pytest.mark.parametrize(
    ("key", "column", "guard"),
    [
        ("A1", "name", "Secret Lode"),
        ("A2", "name", " padded "),
        ("A1", "depth", "2015"),
        ("A2", "depth", "20.15"),
        ("A1", "site_no", "1"),
        ("A1", "found", "2099-01-01 03:00:00.000Z"),
        ("A1", "metals", '["gold","tin"]'),
        ("A3", "name", ""),
        ("A4", "notes", ""),
        ("A2", "notes", f"sha256:{sha256_hex(LONG.encode())}"),
        ("A1", "geometry_wkb", "POINT (145.123456789012 -16.5)"),
        ("A2", "geometry_wkb", f"sha256:{sha256_hex(shapely.to_wkb(AREA))}"),
        ("A3", "geometry_wkb", ""),
    ],
)
def test_a_drafted_row_passes_the_check_with_its_guard_filled_in(
    tmp_path: Path, key: str, column: str, guard: str
) -> None:
    store = _store(tmp_path, _mines())
    result = _draft(tmp_path, key, column)
    assert result.exit_code == 0, result.output
    header = ",".join(COLUMNS).encode()
    (erratum,) = read_list(header + b"\n" + result.stdout.encode())
    assert (erratum.op, erratum.match_value or "") == (ErratumOp.NOTE, guard)
    assert asyncio.run(check([erratum], store)) == [Outcome(erratum.id, ErratumState.RECORDED, 1)]

    (tmp_path / "errata.csv").write_bytes(header + b"\n" + result.stdout.encode())
    dry = _errata(tmp_path, "--file", str(tmp_path / "errata.csv"))
    assert dry.output.split() == ["recorded", erratum.id, "records=1", "recorded", "1"]


def test_a_draft_of_no_one_record_or_with_no_reason_is_refused(tmp_path: Path) -> None:
    _store(tmp_path, _mines())
    for result, said in (
        (_draft(tmp_path, "3", "name", key_column="site_no"), "more than one record"),
        (_draft(tmp_path, "A9", "name"), "no record"),
        (_draft(tmp_path, "A1", "nope"), "no column nope"),
        (_draft(tmp_path, "A1", "name", reason=""), "reason is missing"),
    ):
        assert result.exit_code == 1
        assert said in result.output


def test_a_geometry_can_be_replaced_and_adopted(tmp_path: Path) -> None:
    store = _store(tmp_path, _mines())
    here, there = shapely.to_wkt(POINT, rounding_precision=-1), "POINT (1 2)"
    move = _row(column="geometry_wkb", match_value=here, value=there)
    assert _state(store, move) == ErratumState.APPLIED
    assert _state(store, {**move, "match_value": there, "value": here}) == ErratumState.ADOPTED
    assert _state(store, {**move, "value": "somewhere"}) == ErratumState.UNMATCHED


# 2.4 status


def _status(tmp: Path) -> Result:
    catalog = tmp / "catalog"
    (catalog / "sources").mkdir(parents=True, exist_ok=True)
    (catalog / "sources" / "au.yaml").write_text("{}\n")
    args = ["status", "--offline", "--store", f"file://{tmp / 'store'}", "--catalog", str(catalog)]
    return CliRunner().invoke(app, args)


def test_status_counts_errata_and_names_those_that_need_a_person(tmp_path: Path) -> None:
    _store(tmp_path, _mines())
    assert (_status(tmp_path).exit_code, "errata" in _status(tmp_path).output) == (0, False)  # no list, nothing said
    _land(tmp_path, _row(ErratumOp.NOTE, id="fine"))
    settled = _status(tmp_path)
    assert (settled.exit_code, settled.output.splitlines()[1:]) == (0, ["errata: recorded 1"])

    rows = [_row(id="one"), _row(id="two", value="3"), _row(id="old", key="2", match_value="1", value="4")]
    _land(tmp_path, *rows, _row(ErratumOp.NOTE, id="fine"))
    result = _status(tmp_path)
    assert result.exit_code == 1
    assert "errata: recorded 1   stale 1   conflict 2" in result.output
    named = [line.split()[:2] for line in result.output.splitlines() if "records=" in line]
    assert named == [["conflict", "one"], ["conflict", "two"], ["stale", "old"]]


def test_status_says_that_a_stored_list_is_refused(tmp_path: Path) -> None:
    _land(tmp_path, _row(reason=""))
    result = _status(tmp_path)
    assert result.exit_code == 1
    assert "errata: the list is refused: e1: reason is missing" in result.output
