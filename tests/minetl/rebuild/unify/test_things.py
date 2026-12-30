"""`unify` after map (task 2.8b): match, pairs, the join, the buckets, the choice by area and `check`."""

# (pyarrow ships partial types)
# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportMissingTypeStubs=false

from __future__ import annotations

import ast
import json
import os
import shutil
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import ModuleType
from typing import Any

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
import yaml

from minetl.contracts import record_id
from minetl.contracts.errors import ContractError
from minetl.contracts.names import check_partition
from minetl.contracts.types import ChangeOperation, ChangeState, MappingOrigin, UnifyTable
from minetl.unify import areas, matching, steps
from minetl.unify.changes import Change, write
from minetl.unify.link import load_noise, name_keys
from minetl.unify.mapping import load_mapping
from minetl.unify.model import Ontology
from minetl.unify.settings import Settings
from tests.minetl.rebuild.unify.test_steps import (
    CATALOG,
    A,
    B,
    World,
    _sssom,  # pyright: ignore[reportPrivateUsage]
)

pytestmark = pytest.mark.fast

VOCABULARY = """
id: https://example.org/test
name: test
imports: ['linkml:types']
types:
  geometry: {typeof: string}
  name: {typeof: string}
enums:
  kind_of: {permissible_values: {SHAFT: {}, ADIT: {}}}
classes:
  site:
    attributes:
      name: {range: name}
      position: {range: geometry}
      kind: {range: kind_of}
      note: {range: string}
"""
_PLACE = {"name": "name", "lat": {"is": "position", "part": "lat"}, "lon": {"part": "lon", "with": "lat"}}


class Sites(World):
    """A's sites in the country XX and B's in YY, or both in one; records 1 of each have one name and position."""

    def __init__(self, root: Path, ran: list[tuple[str, str]], other: str = "YY") -> None:
        super().__init__(root, ran)
        self.write("unify/minetl.yaml", VOCABULARY)
        self.write("unify/countries.yaml", "XX: [0, 0, 10, 10]\nYY: [0, 0, 10, 10]\n")
        kind = {"is": "kind", "by": "label", "codes": "kinds"}
        record = {"kind": "site", "key_space": A, "key": "id"}
        self.mapping(
            A,
            {
                "one": {
                    "country": "XX",
                    "distance_m": 100,
                    "blocks": [{"record": record, "columns": _PLACE | {"kind": kind}}],
                }
            },
        )
        self.mapping(
            B,
            {
                "data": {
                    "country": other,
                    "distance_m": 100,
                    "blocks": [{"record": record | {"key_space": B}, "columns": _PLACE}],
                }
            },
        )
        self.write(f"mappings/{A}/kinds.sssom.tsv", _sssom({"Shaft": "SHAFT", "Adit": "ADIT"}))
        self.table(
            A, "one", _rows(["Lone Star", "Old Hat", "Far Away"], [1.0, 2.0, 3.0], kind=["Shaft", "Adit", "Adit"])
        )
        self.table(B, "data", _rows(["Lone Star"], [1.0]))

    def out(self, *parts: str) -> Path:
        return self.work.joinpath("unify", *parts)

    def facet(self, facet: str, partition: str = "all") -> Path:
        return self.out("facets", facet, partition, "part-00000.parquet")

    def row(self) -> dict[str, Any]:
        return json.loads(self.out(steps.RUNS).read_text().splitlines()[-1])

    def counts(self) -> dict[str, int]:
        return {step: figures["ran"] for step, figures in self.row()["steps"].items() if figures["ran"]}

    def bytes(self) -> dict[str, bytes]:
        return {str(p.relative_to(self.out())): p.read_bytes() for p in self.out("facets").rglob("*.parquet")}


def _rows(names: list[str], north: list[float], **more: list[str]) -> dict[str, Any]:
    ids = [str(i + 1) for i in range(len(names))]
    return {"id": ids, "name": names, "lat": [str(n) for n in north], "lon": ["5.0"] * len(names), **more}


@pytest.fixture
def sites(tmp_path: Path) -> Sites:
    return Sites(tmp_path, [])


def _run(world: World, *args: str) -> str:
    code, output = world.command(*args)
    assert code == 0, output
    return output


def test_a_run_makes_things_cells_and_tables_by_area_and_its_row(sites: Sites) -> None:
    output = _run(sites)
    assert "2 tables mapped, 2 areas chosen" in output
    assert pq.read_table(sites.facet(UnifyTable.MEMBER)).num_rows == 4
    assert pq.read_table(sites.facet("site", "xx")).num_rows == 3
    assert pq.read_table(sites.facet("site", "yy")).num_rows == 1
    assert pq.read_table(sites.facet(UnifyTable.CELL, "yy")).num_rows == 2
    checks = pq.read_table(sites.facet(UnifyTable.CHECK)).to_pylist()
    assert {(c["name"], c["subject"], c["figure"]) for c in checks} >= {("things", "site", 4.0)}
    assert not [c for c in checks if c["is_met"] is False]
    row = sites.row()
    assert row["status"] == "ok" and row["tables_mapped"] == 2 and row["areas_chosen"] == 2 and not row["failed"]
    assert all(row["steps"][step]["peak_memory_bytes"] > 0 for step in steps.LayerStep)


def test_a_second_run_does_nothing(sites: Sites) -> None:
    _run(sites)
    before = sites.written()
    assert "0 tables mapped, 0 areas chosen" in _run(sites)
    assert sites.counts() == {} and sites.row()["status"] == "unchanged"
    assert sites.written() == before


def test_a_changed_code_row_redoes_its_table_and_its_areas_only(sites: Sites) -> None:
    _run(sites)
    before = sites.bytes()
    sites.edit(f"mappings/{A}/kinds.sssom.tsv", "amaterm:kind_of/ADIT", "amaterm:kind_of/SHAFT")
    _run(sites)
    assert sites.counts() == {"map": 1, "match": 1, "bucket": 1, "choose": 1, "check": 1}
    after = sites.bytes()
    assert {path for path in after if after[path] != before[path]} >= {"facets/site/xx/part-00000.parquet"}
    assert all(after[path] == before[path] for path in after if "/yy/" in path)


def test_two_records_of_one_name_and_place_are_one_thing_of_two_sources(tmp_path: Path) -> None:
    sites = Sites(tmp_path, [], other="XX")
    sites.edit("sources/xx.yaml", "licence: CC-BY-4.0", "licence: CC-BY-NC-4.0\n  licence_conditions: [non-commercial]")
    _run(sites)
    one = record_id("site", A, "1")
    members = {m["id"]: m["thing_id"] for m in pq.read_table(sites.facet(UnifyTable.MEMBER)).to_pylist()}
    assert members[record_id("site", B, "1")] == one
    things = {t["id"]: t for t in pq.read_table(sites.facet("site", "xx")).to_pylist()}
    assert (things[one]["sources"], things[one]["source"], things[one]["licence"]) == ([A, B], None, "CC-BY-NC-4.0")
    alone = things[record_id("site", A, "2")]
    assert (alone["sources"], alone["source"]) == ([A], A)

    # the join over the same statement files, as a trial calls it
    member = matching.members_of(
        {s: [sites.file(s)] for s in (A, B)},
        {s: load_mapping(sites.catalog, s) for s in (A, B)},
        sites.catalog,
        Settings.load(sites.catalog).confidence,
        tmp_path / "again",
        steps.duckdb_config(tmp_path / "spill"),
    )
    assert pq.read_table(member).equals(pq.read_table(sites.facet(UnifyTable.MEMBER)).replace_schema_metadata())


def test_the_same_bytes_with_one_slice_and_with_three(sites: Sites, monkeypatch: pytest.MonkeyPatch) -> None:
    _run(sites)
    one = sites.bytes()
    shutil.rmtree(sites.out())
    monkeypatch.setattr(steps, "SLICE_THINGS", 1)
    _run(sites)
    assert sites.bytes() == one


def _area_of(args: tuple[Any, ...]) -> str:
    return args[0].name  # the folder of an area's slices


def test_a_failed_area_keeps_its_last_files_and_stops_no_other(sites: Sites, monkeypatch: pytest.MonkeyPatch) -> None:
    _run(sites)
    before = sites.bytes()
    sites.table(A, "one", _rows(["Lone Star", "New Hat"], [1.0, 2.0], kind=["Shaft", "Adit"]))
    sites.table(B, "data", _rows(["Lone Moon"], [1.0]))
    real = steps.in_child

    def failing(fn: Callable[..., Any], *args: Any) -> Any:
        if fn is areas.assemble and _area_of(args) == "xx":
            raise areas.StepError("made to fail")
        return real(fn, *args)

    monkeypatch.setattr(steps, "in_child", failing)
    code, output = sites.command()
    assert code == 1 and "choose/xx: made to fail" in output
    assert sites.row()["status"] == "failed" and "choose/xx" in sites.row()["failed"]
    after = sites.bytes()
    assert after["facets/site/xx/part-00000.parquet"] == before["facets/site/xx/part-00000.parquet"]
    assert after["facets/site/yy/part-00000.parquet"] != before["facets/site/yy/part-00000.parquet"]
    monkeypatch.setattr(steps, "in_child", real)
    _run(sites)
    assert sites.counts() == {"choose": 1, "check": 1}
    assert pq.read_table(sites.facet("site", "xx")).num_rows == 2


def _killed(folder: Path, *args: Any) -> None:
    """In place of `assemble`: half a file beside its place, and the process is gone."""
    out: dict[str, Path] = args[4]
    for path in out.values():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.with_name(f"{path.name}.part").write_bytes(b"half")
    os._exit(9)


def test_a_killed_step_leaves_the_last_files_whole(sites: Sites, monkeypatch: pytest.MonkeyPatch) -> None:
    _run(sites)
    before = sites.bytes()
    sites.table(A, "one", _rows(["Lone Star", "New Hat"], [1.0, 2.0], kind=["Shaft", "Adit"]))
    real = steps.assemble
    monkeypatch.setattr(steps, "assemble", _killed)
    code, output = sites.command()
    assert code == 1 and "choose/xx: BrokenProcessPool" in output
    assert {p: b for p, b in sites.bytes().items() if "/site/" in p} == {
        p: b for p, b in before.items() if "/site/" in p
    }
    monkeypatch.setattr(steps, "assemble", real)
    _run(sites)
    assert pq.read_table(sites.facet("site", "xx")).num_rows == 2


def test_an_applied_change_row_is_laid_over_the_mapping_and_the_vocabulary(sites: Sites) -> None:
    sites.table(B, "data", _rows(["Lone Star"], [1.0], extra=["wet"]))
    common: dict[str, Any] = {
        "at": "2026-12-01T00:00:00+00:00",
        "run": "run-1",
        "reason": "A source states it.",
        "evidence": "{}",
        "origin": MappingOrigin.INFERRED,
        "author": "a model",
        "state": ChangeState.APPLIED,
    }
    rows = [
        Change(
            id="1",
            operation=ChangeOperation.ADD,
            subject="classes.site.attributes.remark",
            after='{"range": "string"}',
            **common,
        ),
        Change(id="2", operation=ChangeOperation.MAP, subject=f"{B}:data.extra", after='{"is": "remark"}', **common),
    ]
    write(rows, sites.catalog / steps.CHANGES)
    _run(sites)
    [said] = [r for r in sites.rows(B) if r["property"] == "remark"]
    assert (said["text"], said["mapping_origin"]) == ("wet", MappingOrigin.INFERRED)
    assert pq.read_table(sites.facet("site", "yy")).to_pylist()[0]["remark"] == "wet"


def test_the_fold_of_names_is_made_once_by_cursors_that_work_at_once() -> None:
    noise = load_noise(CATALOG)
    names = pa.table({"name": ["Lone Star"], "lang": ["en"]})
    with duckdb.connect() as con:

        def keys(_: int) -> list[Any]:
            cursor = con.cursor()
            return cursor.sql(name_keys(cursor, names, noise)).fetchall()

        with ThreadPoolExecutor(8) as pool:
            assert len({str(found) for found in pool.map(keys, range(64))}) == 1


@pytest.mark.parametrize("name", ["bbox", "h3", "sources"])
def test_the_names_of_an_areas_columns_are_no_propertys(name: str) -> None:
    said = yaml.safe_load(VOCABULARY)
    said["classes"]["site"]["attributes"][name] = {"range": "string"}
    with pytest.raises(ValueError, match=name):
        Ontology.model_validate(said)


def test_a_country_is_a_partition() -> None:
    assert check_partition("au") == "au"
    with pytest.raises(ContractError):
        check_partition("AU")


@pytest.mark.parametrize("module", [steps, areas, matching])
def test_every_connection_of_a_step_has_its_memory_limit_and_spill_folder(module: ModuleType, tmp_path: Path) -> None:
    source = Path(module.__file__ or "").read_text()
    calls = [
        node
        for node in ast.walk(ast.parse(source))
        if isinstance(node, ast.Call) and ast.unparse(node.func) == "duckdb.connect"
    ]
    # `connect` of `matching` is given the step's config, and so is every other
    assert all([keyword.arg for keyword in call.keywords] == ["config"] for call in calls)
    assert {"memory_limit", "temp_directory"} <= steps.duckdb_config(tmp_path).keys()
