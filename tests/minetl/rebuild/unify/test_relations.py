"""A column that says again what another says is found by a join, and set aside only when every row agrees."""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path
from typing import Any

import pyarrow as pa
import pytest

from minetl.connectors.ports import FIELD_CODES
from minetl.core.arrow import with_added
from minetl.engine.app import Engine
from minetl.unify.ask import profiles
from minetl.unify.columns import Column
from minetl.unify.names import Relation
from minetl.unify.opening import About, Opening
from minetl.unify.profile import profile_step
from minetl.unify.relations import relations_of, relations_step
from minetl.unify.vocabulary import present
from rebuild.unify.fixtures import CATALOG, SETTINGS, write

pytestmark = pytest.mark.fast
N = 60
A, B = "xx_example_a", "xx_example_b"
MINES = {
    "no": [500 + 7 * i + i % 3 for i in range(N)],
    "mine": [f"Mine {i}" for i in range(N)],
    "lat": [-20 - i / 7 for i in range(N)],
    "state": ["QLD"] * (N - 1) + ["NSW"],
}


def _yields(**changed: list[Any]) -> dict[str, list[Any]]:
    """Two rows a mine, with the mine's name and latitude again."""
    at = [i % N for i in range(2 * N)]
    said: dict[str, list[Any]] = {
        "row": list(range(9000, 9000 + 2 * N)),
        "mine_no": [float(MINES["no"][i]) for i in at],
        "mine_name": [MINES["mine"][i] for i in at],
        "y": [MINES["lat"][i] for i in at],
        "region": [MINES["state"][i] for i in at],
        "tonnes": [i * 1.5 for i in range(2 * N)],
    }
    return {**said, "mine_no": [int(v) for v in said["mine_no"]], **changed}


def _relations(root: Path, **tables: dict[str, list[Any]]) -> dict[str, dict[str, Any]]:
    """By column, what is said of it; the last if several."""
    files = {name: [write(pa.table(data), root / f"{name}.parquet")] for name, data in tables.items()}
    return {f"{r['table']}.{r['column']}": r for r in relations_of(A, files).to_pylist()}


def _of(row: dict[str, Any]) -> tuple[str, str]:
    return row["relation"], f"{row['of_table']}.{row['of_column']}"


def test_a_column_that_says_the_same_on_every_joined_row_is_a_repeat(tmp_path: Path) -> None:
    found = _relations(tmp_path, mines=MINES, yields=_yields())
    assert _of(found["yields.mine_name"]) == (Relation.REPEATED, "mines.mine")
    assert _of(found["yields.y"]) == (Relation.REPEATED, "mines.lat")
    assert not {"mines.mine", "mines.lat", "yields.tonnes", "yields.mine_no"} & found.keys()


def test_one_row_that_differs_keeps_a_column_and_is_shown(tmp_path: Path) -> None:
    names = list(_yields()["mine_name"])
    names[7] = "Another"
    row = _relations(tmp_path, mines=MINES, yields=_yields(mine_name=names))["yields.mine_name"]
    assert row["relation"] == Relation.NEAR and (row["equal"], row["filled"]) == (2 * N - 1, 2 * N)


def test_one_row_that_joins_nothing_keeps_a_column(tmp_path: Path) -> None:
    yields, mines = _yields(), {k: v for k, v in MINES.items() if k != "mine"}
    del yields["mine_name"]
    assert _relations(tmp_path, mines=mines, yields=yields)["yields.y"]["relation"] == Relation.REPEATED
    yields["mine_no"][7] = 99998
    assert _relations(tmp_path, mines=mines, yields=yields)["yields.y"]["relation"] == Relation.NEAR


def test_the_column_that_joins_two_tables_is_never_set_aside(tmp_path: Path) -> None:
    """The name would join them too, and then the number would repeat a column of the other table."""
    found = _relations(tmp_path, mines=MINES, yields=_yields())
    assert found["yields.mine_name"]["relation"] == Relation.REPEATED
    assert found.get("yields.mine_no", {}).get("relation") in (None, Relation.NEAR)


def test_too_few_values_set_nothing_aside(tmp_path: Path) -> None:
    found = _relations(tmp_path, mines=MINES, yields=_yields())
    assert found["yields.region"]["relation"] == Relation.NEAR
    few = {"code": [i % 5 for i in range(N)], "said": ["abcde"[i % 5] * 3 for i in range(N)]}
    assert not _relations(tmp_path, few=few)


def test_another_datum_is_no_repeat_and_its_distance_is_shown(tmp_path: Path) -> None:
    moved = [v + 0.000015 for v in _yields()["y"]]
    row = _relations(tmp_path, mines=MINES, yields=_yields(y=moved))["yields.y"]
    assert row["relation"] == Relation.NEAR and row["equal"] == 0
    assert row["most_apart"] == pytest.approx(0.000015, rel=1e-3)


def test_a_code_beside_its_label_is_set_aside_and_the_label_is_kept(tmp_path: Path) -> None:
    table = {
        "STATUS_CODE": [f"C{i % 12}" for i in range(N)],
        "StatusDesc": [f"A long label {i % 12}" for i in range(N)],
        "OTHER_CODE": [f"C{(i * i) % 13}" for i in range(N)],
    }
    found = _relations(tmp_path, t=table)
    assert _of(found["t.STATUS_CODE"]) == (Relation.CODE_OF, "t.StatusDesc") and found.keys() == {"t.STATUS_CODE"}


@pytest.mark.parametrize(
    ("code", "label", "is_one"),
    [
        ("STATUS_CODE", "STATUS", True), ("statusCd", "StatusName", True), ("COD_ESTADO", "ESTADO", True),
        ("OWNER", "MINE", False), ("OWNER_CODE", "MINE", False), ("OWNER_CODE", "MINE_NAME", False),
        ("CODE", "NAME", False), ("STATUS", "STATUS_NAME", False), ("MINE_ID", "MINE_NAME", False),
        ("STATUS_CODE", "STATUS_CD", False),
    ],
)  # fmt: skip
def test_a_column_is_a_code_by_its_name_only_beside_a_label_of_the_same_words(
    tmp_path: Path, code: str, label: str, is_one: bool
) -> None:
    table = {code: [f"C{i % 12}" for i in range(N)], label: [f"A long label {i % 12}" for i in range(N)]}
    found = _relations(tmp_path, t=table)
    assert found[f"t.{code}"]["relation"] == (Relation.CODE_OF if is_one else Relation.NEAR)
    assert (f"t.{label}" in found) is not is_one


def test_facts_of_one_thing_that_go_one_to_one_are_all_asked_about_and_shown(tmp_path: Path) -> None:
    """Ten years of twelve mines, each with one owner, one year of opening and one depth."""
    k, n = 12, 120
    production = {
        "MINE": [f"Mine number {i % k}" for i in range(n)],
        "OWNER": [f"Owner {chr(65 + i % k)}" for i in range(n)],
        "OPENED": [1900 + 3 * (i % k) for i in range(n)],
        "DEPTH_M": [100 + 17 * (i % k) for i in range(n)],
    }
    found = _relations(tmp_path, production=production)
    assert {r["relation"] for r in found.values()} == {Relation.NEAR} and len(found) == 4
    assert all(r["equal"] is None for r in found.values())
    row: dict[str, Any] = {"rows": n, "count": n, "distinct": k, "is_coded": False, "type": "string"}
    row |= dict.fromkeys(("alias", "description", "unit", "low", "separator")) | {"shapes": [], "words": []}
    row["names_people"] = False
    shown = Column(A, "production", "OWNER", row, relations=(found["production.OWNER"],)).shown(3)
    assert shown["equals"] == [{"column": "production.DEPTH_M", "one_to_one": True}]


def _declaring(table: pa.Table, column: str, codes: dict[str, str]) -> pa.Table:
    said = json.dumps([{"code": c, "name": n} for c, n in codes.items()])
    at = table.schema.get_field_index(column)
    return table.cast(table.schema.set(at, table.schema.field(at).with_metadata({FIELD_CODES: said})))


def _declared(tmp_path: Path, codes: dict[str, str], said: list[str]) -> list[tuple[str, str]]:
    """What is said of `K`, whose declared codes stand beside `said`, four rows a code."""
    keys = list(codes)
    column = [keys[i % len(keys)] for i in range(N)]
    table = _declaring(pa.table({"K": column, "said": said}), "K", codes)
    rows = relations_of(A, {"t": [write(table, tmp_path / "t.parquet")]}).to_pylist()
    return [(r["column"], r["relation"]) for r in rows if r["relation"] != Relation.NEAR]


@pytest.mark.parametrize("is_wrong", [False, True])
def test_a_code_that_the_publisher_declares_needs_no_name(tmp_path: Path, is_wrong: bool) -> None:
    codes = {str(i): f"Kind {i}" for i in range(12)}
    said = [f"Kind {i % 12}" for i in range(N)]
    if is_wrong:
        said[3] = "Adit"
    assert _declared(tmp_path, codes, said) == ([] if is_wrong else [("K", Relation.CODE_OF)])


@pytest.mark.parametrize(
    "codes",
    [
        {"1": "Yes", "0": "No"},  # too few to tell
        {str(i): f"Kind {i}" for i in range(9)},
        {f"Kind {i}": f"Kind {i}" for i in range(12)},  # each its own label: any column with the same words passes
        {**{f"Kind {i}": f"Kind {i}" for i in range(9)}, **{str(i): f"Other {i}" for i in range(3)}},
    ],
)
def test_declared_codes_that_show_too_little_set_nothing_aside(tmp_path: Path, codes: dict[str, str]) -> None:
    names = list(codes.values())
    assert _declared(tmp_path, codes, [names[i % len(names)] for i in range(N)]) == []


def _coded(rows: int, k: int, code: str = "MINE_CODE", label: str = "MINE") -> dict[str, list[Any]]:
    return {code: [f"C{i % k}x" for i in range(rows)], label: [f"Mine {i % k}" for i in range(rows)]}


def test_a_column_that_tables_are_joined_on_is_no_code(tmp_path: Path) -> None:
    mines = {"CODE": [f"C{i}x" for i in range(30)], "LAT": [-20 - i / 7 for i in range(30)]}
    production = {**_coded(300, 30), "T": [i * 1.5 for i in range(300)]}
    assert _relations(tmp_path, production=production)["production.MINE_CODE"]["relation"] == Relation.CODE_OF
    found = _relations(tmp_path, production=production, mines=mines)
    assert found["production.MINE_CODE"]["relation"] == Relation.NEAR


def test_a_column_with_hardly_two_rows_a_value_is_no_code(tmp_path: Path) -> None:
    """Two to one, over half of its values: the rows are all but named by it."""
    at = [i % 40 for i in range(60)]
    table = {"SITE_CODE": [f"C{i}" for i in at], "SITE_NAME": [f"Name {i}" for i in at]}
    found = _relations(tmp_path, t=table)
    assert {r["relation"] for r in found.values()} == {Relation.NEAR}


@pytest.mark.parametrize(
    ("code", "label", "is_one"),
    [("COMMODITY_CODE_1", "COMMODITY_2", False), ("COMMODITY_CODE_1", "COMMODITY_1", True)],
)
def test_a_number_in_a_name_is_one_of_its_words(tmp_path: Path, code: str, label: str, is_one: bool) -> None:
    found = _relations(tmp_path, t=_coded(N, 12, code, label))
    assert (found[f"t.{code}"]["relation"] == Relation.CODE_OF) is is_one


@pytest.mark.parametrize("step", [3, 10, 100])
def test_numbers_that_go_up_in_steps_are_a_run(tmp_path: Path, step: int) -> None:
    """Two sequences that have nothing to do with each other hold each other's numbers."""
    mines = {"GRID_REF": [step * i + 1 for i in range(N)], "NO": [step * i + 1 for i in range(N)]}
    papers = {"PAPER_NO": [step * i + 1 for i in range(2 * N)], "SHELF_NO": [step * i + 1 for i in range(2 * N)]}
    found = _relations(tmp_path, mines=mines, papers=papers)
    assert not {r["relation"] for r in found.values()} & {Relation.REPEATED, Relation.CODE_OF}


@pytest.mark.parametrize("kind", [int, str])
def test_ids_of_64_bits_are_compared(tmp_path: Path, kind: type) -> None:
    ids = [-(2**63), 2**63 - 1, *(i * 10**17 + i % 3 for i in range(N - 2))]
    _relations(tmp_path, t={"H": [kind(v) for v in ids], "B": list(range(N))})


def test_numbers_that_only_count_rows_join_nothing_and_repeat_nothing(tmp_path: Path) -> None:
    n = N
    mines = {
        "OBJECTID": list(range(1, n + 1)),
        "SITE_NO": list(range(1, n + 1)),
        "NAME": [f"Mine {i * 7 % 61}" for i in range(n)],
    }
    papers: dict[str, list[Any]] = {
        "OBJECTID": list(range(1, 2 * n + 1)),
        "PAPER_NO": [i for i in range(1, 2 * n + 20) if i % 7][: 2 * n],  # some are gone, and most are not
        "TITLE": [f"Paper {i}" for i in range(2 * n)],
    }
    papers["PAPER_NO"] += list(range(9000, 9000 + 2 * n - len(papers["PAPER_NO"])))
    found = _relations(tmp_path, mines=mines, papers=papers)
    assert {r["relation"] for r in found.values()} <= {Relation.NEAR}


@pytest.mark.parametrize(
    ("numbers", "keys"),
    [
        (list(range(100, 100 + N)), [*range(100, 100 + N), *range(5000, 5000 + 9 * N, 9)]),  # the first is a run
        ([7 * i for i in range(1, N + 1)], list(range(1, 7 * N + 1))),  # the second is
    ],
)
def test_no_table_is_joined_on_a_run_though_another_column_would_agree(
    tmp_path: Path, numbers: list[int], keys: list[int]
) -> None:
    """Both tables name the sheet of a row, and the numbers of their rows have nothing to do with each other."""
    sheet = {k: f"Sheet {k % 30}" for k in keys}
    papers = {"paper": keys, "sheet": [sheet[k] for k in keys]}
    found = _relations(tmp_path, mines={"no": numbers, "map": [sheet[n] for n in numbers]}, papers=papers)
    assert "mines.map" not in found


def test_a_run_is_no_repeat_under_a_true_join(tmp_path: Path) -> None:
    years = [1900 + i for i in range(N)]
    found = _relations(tmp_path, mines={**MINES, "opened": years}, yields=_yields(from_year=[*years, *years]))
    assert found["yields.mine_name"]["relation"] == Relation.REPEATED
    assert found["yields.from_year"]["relation"] == Relation.NEAR


def test_a_blank_where_the_other_is_filled_keeps_a_column(tmp_path: Path) -> None:
    """The date of closing of a few mines, beside the last visit of every one."""
    m = 400
    days = [f"{1800 + i % 200}-{i % 12 + 1:02d}-{i % 28 + 1:02d}" for i in range(m)]
    mines = {"no": [1000 + 3 * i + i % 3 for i in range(m)], "last_visit": days, "name": [f"m{i}" for i in range(m)]}
    status = {"mine_no": mines["no"], "closed_on": [d if i < 25 else None for i, d in enumerate(days)]}
    found = _relations(tmp_path, mines=mines, status=status)
    assert found["status.closed_on"]["relation"] == Relation.NEAR
    both = {**mines, "last_visit": status["closed_on"]}
    assert _relations(tmp_path, mines=both, status=status)["status.closed_on"]["relation"] == Relation.REPEATED


def test_nothing_is_set_aside_for_a_column_that_a_reader_added(tmp_path: Path) -> None:
    ours = {name: with_added(pa.table(data), "lat") for name, data in (("mines", MINES), ("yields", _yields()))}
    files = {name: [write(table, tmp_path / f"{name}.parquet")] for name, table in ours.items()}
    rows = relations_of(A, files).to_pylist()
    assert "mine_name" in {r["column"] for r in rows}
    assert not [r for r in rows if "lat" in (r["column"], r["of_column"]) or r["column"] == "y"]


def test_two_equal_columns_of_one_table_are_both_kept(tmp_path: Path) -> None:
    days = [f"2020-01-{i % 28 + 1:02d}" for i in range(N)]
    found = _relations(tmp_path, t={"made": days, "changed": list(days)})
    assert {r["relation"] for r in found.values()} == {Relation.NEAR} and len(found) == 2


def test_of_tables_that_repeat_each_other_the_widest_keeps_its_column(tmp_path: Path) -> None:
    wide = {**MINES, "more": [f"text {i % 7}" for i in range(N)]}
    found = _relations(tmp_path, a=MINES, b=MINES, c=wide)
    said = {k: _of(r) for k, r in found.items() if k.endswith((".mine", ".lat"))}
    assert said == {f"{t}.{c}": (Relation.REPEATED, f"c.{c}") for t in ("a", "b") for c in ("mine", "lat")}


def test_a_repeat_is_not_asked_about_and_is_asked_again_when_it_stops_agreeing(tmp_path: Path) -> None:
    lists, about = present(CATALOG), {A: About("t", None, "XX", None)}
    engine = Engine(tmp_path / "work", "profile")

    def asked(yields: dict[str, list[Any]]) -> tuple[set[str], int]:
        paths = {
            name: [write(pa.table(data), tmp_path / f"{name}.parquet")]
            for name, data in (("mines", MINES), ("yields", yields))
        }
        steps = [relations_step(A, paths, None)]
        steps += [profile_step(A, t, n, p, SETTINGS, None) for n, (t, p) in enumerate(paths.items())]
        measured = profiles({A: (steps, engine)}, lambda _: None)
        first, *_ = Opening(measured.columns, about, lists, SETTINGS, []).questions()
        return {c["name"] for c in first.shown["evidence"]["columns"].values()}, measured.made

    names, made = asked(_yields())
    assert "mine" in names and not {"mine_name", "y"} & names and made == 3
    assert asked(_yields()) == (names, 0)
    changed = list(_yields()["mine_name"])
    changed[0] = "Renamed"
    assert "mine_name" in asked(_yields(mine_name=changed))[0]


def test_a_source_whose_columns_could_not_be_compared_is_not_asked_about(tmp_path: Path) -> None:
    def fails(inputs: Any) -> dict[str, pa.Table]:
        raise MemoryError

    path = write(pa.table(MINES), tmp_path / "mines.parquet")
    broken = replace(relations_step(A, {"mines": [path]}, None), compute=fails)
    steps = [broken, profile_step(A, "mines", 0, [path], SETTINGS, None)]
    measured = profiles({A: (steps, Engine(tmp_path / "work", "profile"))}, lambda _: None)
    assert measured.columns == [] and list(measured.failed) == ["relations xx_example_a#0"]


@pytest.mark.parametrize(("others", "is_code"), [(30, False), (300, True)])
def test_a_run_that_shares_another_tables_unique_run_is_joined_on(tmp_path: Path, others: int, is_code: bool) -> None:
    """Numbers that count may be a key and its reference. A few of a long count are not."""
    at = [i % 30 for i in range(300)]
    production = {"MINE_CODE": [1 + i for i in at], "MINE": [f"Mine {i}" for i in at]}
    mines = {"CODE": list(range(1, others + 1)), "LAT": [-20 - i / 7 for i in range(others)]}
    found = _relations(tmp_path, production=production, mines=mines)
    assert found["production.MINE_CODE"]["relation"] == (Relation.CODE_OF if is_code else Relation.NEAR)


def test_a_number_stored_with_another_rounding_says_the_same(tmp_path: Path) -> None:
    rounded = [round(v, 10) for v in _yields()["y"]]
    assert rounded != _yields()["y"]
    found = _relations(tmp_path, mines=MINES, yields=_yields(y=rounded))
    assert _of(found["yields.y"]) == (Relation.REPEATED, "mines.lat")
