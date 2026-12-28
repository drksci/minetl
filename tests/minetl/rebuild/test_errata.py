"""The list of errata: its shape, what becomes of each row against the stored tables, and the commands that say so
(change `errata`). Every table here is written by the test, and the Hub is a double."""

from __future__ import annotations

import asyncio
import csv
import io
import itertools
import json
from collections.abc import Callable, Mapping
from dataclasses import fields
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, cast

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
import shapely
import yaml
from typer.testing import CliRunner, Result

from minetl.connectors.file_tables import csv_table
from minetl.connectors.ports import DATA, Backoff
from minetl.contracts import ContractError, facet_path, sha256_hex, snapshot_prefix, table_path
from minetl.contracts.columns import FILE_ID
from minetl.contracts.names import check_source_id
from minetl.contracts.paths import ERRATA, ERRATA_SOURCE
from minetl.contracts.records import SCHEMA_FOLDER, Erratum, RunRow
from minetl.contracts.rows import row_faults
from minetl.contracts.states import RunStatus, SourceState
from minetl.contracts.types import ErratumOp, ErratumRelation, ErratumState
from minetl.core.errors import TransientError
from minetl.core.http import HttpResponse, Validators
from minetl.landing.connector import _request_hash  # pyright: ignore[reportPrivateUsage]
from minetl.landing.raw import StoreRaw
from minetl.runner.__main__ import app
from minetl.runner.catalogue import Catalogue, document
from minetl.runner.errata import COLUMNS, ErrataError, Outcome, check, read_list
from minetl.runner.fill import fill
from minetl.runner.status import State, states
from minetl.sources.catalogue import entry_hash
from minetl.store.files import FsFiles
from rebuild.test_cycle import GOOD, Publishers, World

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


@pytest.mark.parametrize(
    ("cells", "said"),
    [
        ({"source": "au_x_mines\n"}, "e1: source "),
        ({"table": "data\n"}, "e1: table "),
        ({"reason": " \t "}, "e1: reason "),
        ({"author": "  "}, "e1: author "),
        ({"id": "e1\n"}, "row 1: id "),
        ({"id": "e\x1b[31m1"}, "row 1: id "),
        ({"id": "e 1"}, "row 1: id "),
    ],
)
def test_a_name_an_id_or_a_reason_that_is_not_one_is_refused(cells: dict[str, str], said: str) -> None:
    with pytest.raises(ErrataError) as refused:
        read_list(_csv(_row(**cells)))
    assert str(refused.value).startswith(said) and len(str(refused.value).splitlines()) == 1
    assert str(refused.value).isprintable()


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


# 1.2 to 1.4 the list as a source

CATALOG = Path(__file__).resolve().parents[3] / "catalog"
ENTRY: dict[str, Any] = yaml.safe_load((CATALOG / "sources" / "xx.yaml").read_text())[ERRATA_SOURCE]
AT = datetime(2026, 12, 24, tzinfo=UTC)
SOON = timedelta(days=2, minutes=1)  # over the wait after one failure and two; the minute tells the runs apart


class Hub:
    """The one file of the dataset, with an ETag it answers 304 to."""

    def __init__(self, body: bytes) -> None:
        self.body, self.answers = body, list[int]()

    def get(
        self, url: str, params: Any = None, *, validators: Validators | None = None, to: Path | None = None, **kw: Any
    ) -> HttpResponse:
        etag = f'"{sha256_hex(self.body)}"'
        assert url == ENTRY["url"] and url.endswith(f"/{ERRATA}")
        self.answers.append(304 if validators and validators.etag == etag else 200)
        if self.answers[-1] == 304:
            return HttpResponse(304, {}, b"")
        if to is not None:
            to.write_bytes(self.body)
        return HttpResponse(200, {"etag": etag}, b"" if to else self.body)

    def stats(self) -> Mapping[str, Any]:
        return {}


def _catalog(tmp: Path) -> Path:
    folder = tmp / "catalog"
    (folder / "sources").mkdir(parents=True, exist_ok=True)
    (folder / "countries.yaml").write_text("XX:\n  name: World\n")
    (folder / "sources" / "xx.yaml").write_text(yaml.safe_dump({ERRATA_SOURCE: ENTRY}))
    return folder


def _fill(tmp: Path, hub: Any, at: datetime, run: str | None = None, *, accept: bool = False) -> list[RunRow]:
    store = FsFiles(f"file://{tmp / 'store'}")
    raw, none = StoreRaw(store, tmp / "work" / "scratch"), cast("Any", None)
    http: Callable[[Backoff], Any] = lambda _: hub  # noqa: E731
    run_id = run or f"urn:minetl:run:fill/{at:%H%M}"
    options: dict[str, Any] = {"http": http, "staging": none, "run_id": run_id, "now": lambda: at}
    options |= {"accept": [ERRATA_SOURCE] if accept else []}
    return asyncio.run(fill(store, raw, tmp / "work", _catalog(tmp), [ERRATA_SOURCE], **options))


def _snapshots(tmp: Path) -> int:
    return len(list((tmp / "store" / snapshot_prefix(ERRATA_SOURCE)).iterdir()))


def _in_use(tmp: Path) -> list[str]:
    return [str(i) for i in pq.read_table(tmp / "store" / table_path(ERRATA_SOURCE, DATA, 0))["id"].to_pylist()]


def _source_state(tmp: Path, at: datetime) -> State:
    store = FsFiles(f"file://{tmp / 'store'}")
    raw = StoreRaw(store, tmp / "work" / "scratch")
    return asyncio.run(states(store, raw, _catalog(tmp), [ERRATA_SOURCE], None, at))[0]


@pytest.mark.parametrize(
    ("bad", "said"),
    [
        ([_row(id="n1"), _row(id="n2", key="2", reason="")], "n2: reason is missing"),
        ([_row(id="n1"), _row(id="n1", key="2")], "n1: id is repeated"),
    ],
)
def test_a_bad_list_is_set_aside_and_the_last_good_one_stays_in_use(
    tmp_path: Path, bad: list[dict[str, str]], said: str
) -> None:
    hub = Hub(_csv(_row(id="good")))
    [first] = _fill(tmp_path, hub, AT)
    assert (first.status, _in_use(tmp_path)) == (RunStatus.OK, ["good"]), first.message
    table = (tmp_path / "store" / table_path(ERRATA_SOURCE, DATA, 0)).read_bytes()

    hub.body = _csv(*bad)
    for n in (1, 2):  # as it arrives, and again when the publisher has not changed it
        [row] = _fill(tmp_path, hub, AT + n * SOON)
        assert (row.status, row.held_unit_count) == (RunStatus.FAILED, 1)
        assert row.message == f"decode: rows refused: {said}"
        assert (tmp_path / "store" / table_path(ERRATA_SOURCE, DATA, 0)).read_bytes() == table
        state = _source_state(tmp_path, AT + n * SOON)
        assert state.state == SourceState.FAILING and state.needs_person and said in state.reason
        assert said not in (state.public_reason or "")

    hub.body = _csv(_row(id="mended"))
    [row] = _fill(tmp_path, hub, AT + 3 * SOON)
    assert (row.status, _in_use(tmp_path)) == (RunStatus.OK, ["mended"])


@pytest.mark.parametrize(
    ("bad", "why"),
    [
        (_csv(_row(reason="caf")).replace(b"caf", b"caf\xe9"), "the file is not UTF-8 text"),
        (_csv(_row()) + b"e2,au_x_mines\r\n", "a CSV row has 2 cells, the header 14"),
    ],
)
def test_a_list_that_cannot_be_decoded_needs_a_person_at_once_and_says_why(
    tmp_path: Path, bad: bytes, why: str
) -> None:
    hub = Hub(_csv(_row(id="good")))
    _fill(tmp_path, hub, AT)
    hub.body = bad
    for n in (1, 2):
        [row] = _fill(tmp_path, hub, AT + n * SOON)
        assert (row.status, _in_use(tmp_path)) == (RunStatus.FAILED, ["good"])
        state = _source_state(tmp_path, AT + n * SOON)
        assert state.needs_person and state.is_listed and why in state.reason
        assert why not in (state.public_reason or "")


def test_a_list_with_any_line_ends_is_read() -> None:
    crlf = _csv(_row(reason="two\nlines"), _row(id="e2", key="2")).replace(b"two\nlines", b"two lines")
    for ends in (b"\r\n", b"\n", b"\r"):
        assert read_list(crlf.replace(b"\r\n", ends)) == read_list(crlf)
    table = csv_table(b'a,b\r\n"x\ry\r\nz",2\r\n')
    assert table.to_pylist() == [{"a": "x\ry\r\nz", "b": "2"}], "a line end inside a quoted cell is kept as served"


class Down:
    """A dataset that does not answer."""

    def get(self, url: str, params: Any = None, **kw: Any) -> HttpResponse:
        raise TransientError("no answer")

    def stats(self) -> Mapping[str, Any]:
        return {}


def test_when_the_list_cannot_be_reached_the_last_good_one_stays_in_use(tmp_path: Path) -> None:
    _fill(tmp_path, Hub(_csv(_row(id="good"))), AT)
    [row] = _fill(tmp_path, Down(), AT + SOON)
    assert (row.status, row.error_class, _in_use(tmp_path)) == (RunStatus.FAILED, "transient", ["good"])
    assert _source_state(tmp_path, AT + SOON).state == SourceState.FAILING


def test_accept_asks_for_a_mended_list_before_the_wait_after_failures_ends(tmp_path: Path) -> None:
    hub = Hub(_csv(_row(reason="")))
    at = AT
    while rows := _fill(tmp_path, hub, at):
        assert rows[0].status == RunStatus.FAILED and at < AT + 9 * SOON
        at += SOON
    hub.body = _csv(_row(id="mended"))
    assert _fill(tmp_path, hub, at) == [], "still waiting"
    [row] = _fill(tmp_path, hub, at, accept=True)
    assert (row.status, _in_use(tmp_path)) == (RunStatus.OK, ["mended"])


def test_a_withdrawal_held_as_a_drop_is_shown_with_the_command_that_releases_it(tmp_path: Path) -> None:
    hub = Hub(_csv(_row(), _row(id="long", key="2", reason="why " * 500)))
    _fill(tmp_path, hub, AT)
    hub.body = _csv(_row())
    [row] = _fill(tmp_path, hub, AT + SOON)
    assert (row.status, _in_use(tmp_path)) == (RunStatus.HELD, ["e1", "long"])
    state = _source_state(tmp_path, AT + SOON)
    assert state.needs_person and f"run --accept {ERRATA_SOURCE}" in state.line
    [row] = _fill(tmp_path, hub, AT + 2 * SOON, accept=True)
    assert (row.status, _in_use(tmp_path)) == (RunStatus.OK, ["e1"])


def test_a_first_list_that_is_bad_leaves_no_list(tmp_path: Path) -> None:
    [row] = _fill(tmp_path, Hub(_csv(_row(op="nothing"))), AT)
    assert (row.status, row.error_class) == (RunStatus.FAILED, "changed_shape")
    assert "no list of errata is stored" in _errata(tmp_path).output


def test_a_list_with_no_rows_is_landed_and_a_withdrawn_erratum_is_in_the_earlier_snapshot(tmp_path: Path) -> None:
    hub = Hub(_csv(_row(), _row(id="e2", key="2")))
    _fill(tmp_path, hub, AT)
    hub.body = _csv(_row())
    [row] = _fill(tmp_path, hub, AT + SOON)
    assert (row.status, _in_use(tmp_path), _snapshots(tmp_path)) == (RunStatus.OK, ["e1"], 2)
    empty = tmp_path / "empty"
    [row] = _fill(empty, Hub(_csv()), AT)
    assert (row.status, _in_use(empty)) == (RunStatus.OK, [])


def test_the_list_is_asked_for_in_every_run_once_and_a_304_stores_nothing(tmp_path: Path) -> None:
    hub = Hub(_csv(_row()))
    assert len(_fill(tmp_path, hub, AT, "one")) == 1
    assert _fill(tmp_path, hub, AT, "one") == [], "a pass of the same run"
    before = hub.answers.copy()
    [again] = _fill(tmp_path, hub, AT + SOON, "two")
    assert (again.status, hub.answers) == (RunStatus.UNCHANGED, [*before, 304])
    assert _snapshots(tmp_path) == 1


def test_a_row_schema_changes_no_hash_of_an_entry_without_one_and_no_request_of_one_with_it(tmp_path: Path) -> None:
    entry = Catalogue(_catalog(tmp_path)).source(ERRATA_SOURCE).entry
    assert entry.row_schema == "erratum"
    bare = {k: v for k, v in ENTRY.items() if k != "row_schema"}
    path = tmp_path / "catalog" / "sources" / "xx.yaml"
    path.write_text(yaml.safe_dump({ERRATA_SOURCE: bare}))
    without = Catalogue(tmp_path / "catalog").source(ERRATA_SOURCE).entry
    assert without.row_schema is None and without.entry_sha256 == entry_hash(bare)
    assert _request_hash(without.spec, None) == _request_hash(entry.spec, None)


def test_every_row_schema_of_the_catalogue_is_a_record() -> None:
    entries = [
        entry
        for path in (CATALOG / "sources").glob("*.yaml")
        for entry in cast("dict[str, dict[str, Any]]", document(path) or {}).values()
    ]
    named = {str(entry["row_schema"]) for entry in entries if "row_schema" in entry}
    assert named and all((SCHEMA_FOLDER / f"{name}.json").is_file() for name in named)
    with pytest.raises(ContractError):
        row_faults("nothing", [], [])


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


FAR = 253_402_300_800_000  # ms: the first moment of the year 10000, which Python has no date for


def _odd() -> pa.Table:
    return pa.table(
        {
            "site_no": pa.array([1, 2], pa.int32()),
            "size": pa.array([5, 6], pa.int64()),
            "found": pa.array([datetime(2099, 1, 1, tzinfo=UTC), None], pa.timestamp("ms", "UTC")),
            "seen": pa.array([datetime(2099, 1, 1), None], pa.timestamp("us")),
            "far": pa.array([FAR, None], pa.timestamp("ms", "UTC")),
            "fars": pa.array([[FAR], None], pa.list_(pa.timestamp("ms", "UTC"))),
        }
    )


@pytest.mark.parametrize(
    ("column", "guard", "state"),
    [
        ("found", "2099-01-01", ErratumState.RECORDED),
        ("found", "2099-01-02", ErratumState.STALE),
        ("found", "2099-01-01 10:00:00+10:00", ErratumState.RECORDED),
        ("seen", "2099-01-01", ErratumState.RECORDED),
        ("size", "5.0", ErratumState.RECORDED),
        ("size", "5.5", ErratumState.STALE),
        ("size", "9" * 30 + ".0", ErratumState.STALE),
        ("far", "2099-01-01", ErratumState.STALE),
    ],
)
def test_a_guard_is_compared_in_the_type_of_the_column(
    tmp_path: Path, column: str, guard: str, state: ErratumState
) -> None:
    assert _state(_store(tmp_path, _odd()), _row(ErratumOp.NOTE, column=column, match_value=guard)) == state


def test_a_date_past_the_year_9999_can_be_drafted_and_checked(tmp_path: Path) -> None:
    store = _store(tmp_path, _odd())
    result = _draft(tmp_path, "1", "far", key_column="site_no")
    assert result.exit_code == 0, result.output
    assert [o.state for o in asyncio.run(check(read_list(result.stdout.encode()), store))] == [ErratumState.RECORDED]


def test_a_cell_or_a_table_that_cannot_be_read_is_the_state_of_its_errata_alone(tmp_path: Path) -> None:
    store = _store(tmp_path, _odd())
    path = tmp_path / "store" / table_path("au_z_broken", DATA, 0)
    path.parent.mkdir(parents=True)
    path.write_bytes(b"not a table")
    rows = [
        _row(ErratumOp.NOTE, id="list", column="fars", match_value="x"),
        _row(ErratumOp.NOTE, id="table", source="au_z_broken"),
        _row(ErratumOp.NOTE, id="column", column="no\x1b[31m\n", match_value="x"),
        _row(ErratumOp.NOTE, id="fine", column="size", match_value="5"),
    ]
    found = _check(store, *rows)
    assert [o.state for o in found] == [ErratumState.UNMATCHED] * 3 + [ErratumState.RECORDED]
    assert all(o.reason and o.line.isprintable() for o in found[:3])
    _land(tmp_path, *rows)
    result = _status(tmp_path)
    assert result.exit_code == 1 and "errata: recorded 1   unmatched 3" in result.output
    refused = _draft(tmp_path, "1", "fars", key_column="site_no")
    assert refused.exit_code == 1 and isinstance(refused.exception, SystemExit)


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


def test_two_pairs_of_one_record_do_not_conflict_and_one_pair_said_twice_does(tmp_path: Path) -> None:
    store = _store(tmp_path, _mines())
    for op, other in itertools.product((ErratumOp.LINK, ErratumOp.UNLINK), repeat=2):
        two = [_row(op), _row(other, id="e2", value="au_y_mines:8")]
        assert [o.state for o in _check(store, *two)] == [ErratumState.APPLIED] * 2
    twice = [_row(ErratumOp.UNLINK), _row(ErratumOp.UNLINK, id="e2")]
    assert [o.state for o in _check(store, *twice)] == [ErratumState.CONFLICT] * 2


def test_a_cell_is_found_in_whichever_row_group_holds_it(tmp_path: Path) -> None:
    path = tmp_path / "store" / table_path(SOURCE, DATA, 0)
    path.parent.mkdir(parents=True)
    pq.write_table(pa.table({"site_no": range(10), "depth": [float(n) for n in range(10)]}), path, row_group_size=3)
    store = FsFiles(f"file://{tmp_path / 'store'}")
    rows = [_row(id=f"e{n}", key=str(n), match_value=str(n), value="99") for n in range(10)]
    assert {o.state for o in _check(store, *rows)} == {ErratumState.APPLIED}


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
    assert result.exit_code == 1, "one is stale"
    assert [line.split() for line in result.output.splitlines()] == [
        ["applied", "e1", "records=1"],
        ["applied", "e2", "records=1"],
        ["stale", "e3", "records=1"],
        ["applied", "2", "stale", "1"],
    ]
    for value in ("2015", "20.15", "Secret", "Hidden", "Other", "Third"):
        assert value not in result.output
    assert _bytes(tmp_path) == before


@pytest.mark.parametrize(
    ("rows", "code"),
    [
        ([_row(), _row(ErratumOp.NOTE, id="e2")], 0),
        ([_row(match_value="1")], 1),
        ([_row(key="99")], 1),
        ([_row(), _row(id="e2")], 1),
    ],
)
def test_a_file_exits_1_when_a_row_is_not_applied_or_recorded(
    tmp_path: Path, rows: list[dict[str, str]], code: int
) -> None:
    _store(tmp_path, _mines())
    assert _errata(tmp_path, "--file", _file(tmp_path, *rows)).exit_code == code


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


def _draft(
    tmp: Path, key: str, column: str, *more: str, key_column: str = "ref", reason: str = "looks wrong"
) -> Result:
    cell = [SOURCE, DATA, key_column, key, column]
    return _errata(tmp, "draft", *cell, "--reason", reason, "--author", "a reader", *more)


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
    (erratum,) = read_list(result.stdout.encode())
    assert (erratum.op, erratum.match_value or "") == (ErratumOp.NOTE, guard)
    assert asyncio.run(check([erratum], store)) == [Outcome(erratum.id, ErratumState.RECORDED, 1)]

    (tmp_path / "errata.csv").write_bytes(result.stdout.encode())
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


def test_a_draft_with_a_value_is_a_replace_that_would_be_applied(tmp_path: Path) -> None:
    store = _store(tmp_path, _mines())
    result = _draft(tmp_path, "A1", "depth", "--value", "20.15")
    assert result.exit_code == 0, result.output
    (erratum,) = read_list(result.stdout.encode())
    assert (erratum.op, erratum.match_value, erratum.value) == (ErratumOp.REPLACE, "2015", "20.15")
    assert [o.state for o in asyncio.run(check([erratum], store))] == [ErratumState.APPLIED]
    for value, said in (("deep", "value is not a double"), ("2015", "already")):
        refused = _draft(tmp_path, "A1", "depth", "--value", value)
        assert refused.exit_code == 1 and said in refused.output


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


# the whole run


def test_a_run_asks_for_the_list_once_says_what_became_of_it_and_leaves_the_file_in_place(tmp_path: Path) -> None:
    hub, publishers = Hub(b""), Publishers()
    layer = publishers.get
    publishers.get = lambda url, params=None, **kw: (hub.get if url == ENTRY["url"] else layer)(url, params, **kw)
    world = World(tmp_path, publishers=publishers)
    (world.catalog / "sources" / "xx.yaml").write_text(yaml.safe_dump({ERRATA_SOURCE: ENTRY}))
    note = {"source": GOOD, "key_column": "objectid", "column": "occur_name", "match_value": "not this"}
    hub.body = _csv(_row(ErratumOp.NOTE, **note, id="old", key="-1"))
    file = tmp_path / "errata.csv"
    file.write_bytes(hub.body)
    world.facets_repo.ensure()
    world.facets_repo.commit(parent=None, add={ERRATA: file}, delete=[], message="the first list")

    assert world.run(AT) == 1, world.lines  # an erratum that finds nothing needs a person
    assert hub.answers.count(200) == 1
    assert "errata: unmatched 1" in world.lines
    assert [line.split()[:2] for line in world.lines if "records=" in line] == [["unmatched", "old"]]
    assert facet_path("site", "all", 0) in world.facets_repo.tree()
    assert world.facets_repo.read(ERRATA) == hub.body
    (config,) = [
        c
        for c in yaml.safe_load(world.facets_repo.read("README.md").decode().split("---\n")[1])["configs"]
        if c["config_name"] == "errata"
    ]
    assert config["data_files"] == ERRATA

    head, asked = world.facets_repo.head(), len(hub.answers)
    world.run(AT + SOON)
    assert hub.answers[asked:] == [304], "asked again in the next run, a minute later, and only once"
    assert world.facets_repo.head() == head
