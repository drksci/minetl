"""An area chosen in slices gives the rows, and the files, of the area chosen at once (change `choose-in-slices`)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from pathlib import Path

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from minetl.contracts.keys import record_id
from minetl.core.arrow import parquet_bytes
from minetl.unify.choose import CELL_ORDER, CELL_SCHEMA, STATEMENT_SCHEMA, cells
from minetl.unify.kinds import KIND_ORDER, kind_schema, kind_table
from minetl.unify.slices import slice_count, slice_members, together

from .test_choose import ONTOLOGY, Row, members_of
from .test_kinds import many

pytestmark = pytest.mark.fast


def area(folder: Path, stated: Sequence[Row], things: Mapping[str, str], size: int) -> tuple[int, dict[str, pa.Table]]:
    """The number of slices of at most `size` things, and the area's `cell` rows and sites, chosen slice by slice."""
    folder.mkdir()
    statements = pa.Table.from_pylist(list(stated), STATEMENT_SCHEMA)
    members = members_of(things)
    shown: list[Path] = []
    sites: list[Path] = []
    with duckdb.connect() as con:
        count = slice_count(con, members, things=size)
        for number in range(count):
            own = slice_members(con, members, number, things=size)
            chosen = cells(con, ONTOLOGY, statements=statements, members=own, targets=members).read_all()
            table = kind_table(
                con, ONTOLOGY, "site", statements=statements, members=own, targets=members, cells=chosen
            ).read_all()
            shown.append(folder / f"cell-{number}.parquet")
            sites.append(folder / f"site-{number}.parquet")
            pq.write_table(chosen, shown[-1])
            pq.write_table(table, sites[-1])
        return count, {
            "cell": together(con, shown, CELL_SCHEMA, CELL_ORDER).read_all(),
            "site": together(con, sites, kind_schema(ONTOLOGY, "site"), KIND_ORDER).read_all(),
        }


def test_one_slice_and_several_give_the_same_files(tmp_path: Path) -> None:
    stated, things = many()
    one, whole = area(tmp_path / "one", stated, things, 10)
    three, sliced = area(tmp_path / "three", stated, things, 4)
    assert (one, three) == (1, 3)
    assert whole["site"].num_rows == 10
    for name, table in whole.items():
        assert sliced[name] == table
        assert parquet_bytes(sliced[name], {}) == parquet_bytes(table, {})


def test_the_rows_put_together_are_those_chosen_at_once(tmp_path: Path) -> None:
    stated, things = many()
    members = members_of(things)
    _, sliced = area(tmp_path / "area", stated, things, 3)
    with duckdb.connect() as con:
        statements = pa.Table.from_pylist(stated, STATEMENT_SCHEMA)
        chosen = cells(con, ONTOLOGY, statements=statements, members=members, targets=members).read_all()
        sites = kind_table(
            con, ONTOLOGY, "site", statements=statements, members=members, targets=members, cells=chosen
        ).read_all()
    assert (sliced["cell"], sliced["site"]) == (chosen, sites)


@pytest.mark.parametrize(("things", "size", "count"), [(10, 3, 4), (10, 5, 2), (10, 10, 1), (1, 4, 1), (0, 4, 0)])
def test_the_slices_are_the_things_over_the_limit_rounded_up(things: int, size: int, count: int) -> None:
    records = [record_id("site", "xx_example_survey", str(i)) for i in range(things * 3)]
    members = members_of({r: records[i % things] for i, r in enumerate(records)})
    with duckdb.connect() as con:
        assert slice_count(con, members, things=size) == count
        slices = [slice_members(con, members, n, things=size).to_pylist() for n in range(count)]
    held = [{m["thing_id"] for m in rows} for rows in slices]
    assert all(len(of_slice) <= size for of_slice in held)
    assert sum(map(len, held)) == things  # no thing is in two slices
    assert sorted(m["id"] for rows in slices for m in rows) == sorted(records)


def test_an_empty_area_has_empty_files(tmp_path: Path) -> None:
    count, files = area(tmp_path / "area", [], {}, 4)
    assert count == 0
    assert files == {"cell": CELL_SCHEMA.empty_table(), "site": kind_schema(ONTOLOGY, "site").empty_table()}


def test_an_area_of_one_thing(tmp_path: Path) -> None:
    record = record_id("site", "xx_example_survey", "1")
    count, files = area(tmp_path / "area", [], {record: record}, 4)
    assert (count, files["cell"].num_rows, files["site"]["id"].to_pylist()) == (1, 0, [record])
