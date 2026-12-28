"""A column that says again what another says is found by a join, and set aside only when every row agrees."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from typing import Any

import pyarrow as pa
import pytest

from minetl.engine.app import Engine
from minetl.unify.ask import profiles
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
    "no": list(range(500, 500 + N)),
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
    yields["mine_no"][7] = 99999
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
        "code": [f"C{i % 12}" for i in range(N)],
        "label": [f"A long label {i % 12}" for i in range(N)],
        "other": [f"C{(i * i) % 13}" for i in range(N)],
    }
    found = _relations(tmp_path, t=table)
    assert _of(found["t.code"]) == (Relation.CODE_OF, "t.label") and found.keys() == {"t.code"}


def test_two_equal_columns_of_one_table_are_both_kept(tmp_path: Path) -> None:
    days = [f"2020-01-{i % 28 + 1:02d}" for i in range(N)]
    found = _relations(tmp_path, t={"made": days, "changed": list(days)})
    assert {r["relation"] for r in found.values()} == {Relation.NEAR} and len(found) == 2


def test_of_tables_that_repeat_each_other_one_column_is_kept(tmp_path: Path) -> None:
    found = _relations(tmp_path, a=MINES, b=MINES, c=MINES)
    said = {k: _of(r) for k, r in found.items() if k.endswith((".mine", ".lat"))}
    assert said == {f"{t}.{c}": (Relation.REPEATED, f"a.{c}") for t in ("b", "c") for c in ("mine", "lat")}


def test_a_repeat_is_not_asked_about_and_is_asked_again_when_it_stops_agreeing(tmp_path: Path) -> None:
    lists, about = present(CATALOG), {A: About("t", None, "XX", None)}
    engine = Engine(tmp_path / "work", "profile")

    def asked(yields: dict[str, list[Any]]) -> tuple[set[str], int]:
        paths = {
            name: [write(pa.table(data), tmp_path / f"{name}.parquet")]
            for name, data in (("mines", MINES), ("yields", yields))
        }
        steps = [relations_step(A, paths, None)]
        steps += [profile_step(A, t, n, p, [], SETTINGS, None) for n, (t, p) in enumerate(paths.items())]
        measured = profiles({A: (steps, engine)}, lambda _: None)
        first, *_ = Opening(measured.columns, about, lists, SETTINGS, []).questions()
        return {c["name"] for c in first.shown["evidence"]["columns"].values()}, measured.made

    names, made = asked(_yields())
    assert "mine" in names and not {"mine_name", "y"} & names and made == 3
    assert asked(_yields()) == (names, 0)
    changed = list(_yields()["mine_name"])
    changed[0] = "Renamed"
    assert "mine_name" in asked(_yields(mine_name=changed))[0]


def test_asking_about_one_source_keeps_the_profiles_of_the_others(tmp_path: Path) -> None:
    def steps(source: str) -> dict[str, Any]:
        paths = {"mines": [write(pa.table(MINES), tmp_path / source / "mines.parquet")]}
        made = [
            relations_step(source, paths, None),
            profile_step(source, "mines", 0, paths["mines"], [], SETTINGS, None),
        ]
        return {source: (made, Engine(tmp_path / "work" / source, "profile"))}

    assert profiles({**steps(A), **steps(B)}, lambda _: None).made == 4
    assert profiles(steps(A), lambda _: None).made == 0
    assert profiles({**steps(A), **steps(B)}, lambda _: None).made == 0


def test_a_source_whose_columns_could_not_be_compared_is_not_asked_about(tmp_path: Path) -> None:
    def fails(inputs: Any) -> dict[str, pa.Table]:
        raise MemoryError

    path = write(pa.table(MINES), tmp_path / "mines.parquet")
    broken = replace(relations_step(A, {"mines": [path]}, None), compute=fails)
    steps = [broken, profile_step(A, "mines", 0, [path], [], SETTINGS, None)]
    measured = profiles({A: (steps, Engine(tmp_path / "work", "profile"))}, lambda _: None)
    assert measured.columns == [] and list(measured.failed) == ["relations xx_example_a#0"]
