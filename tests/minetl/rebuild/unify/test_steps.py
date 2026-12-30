"""`unify`: map is a step for each stored table, memoised on what its rows depend on, and `statement/<source>` is
written whole from the tables' rows."""

# (pyarrow ships partial types)
# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportMissingTypeStubs=false

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import time
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
import yaml
from typer.testing import CliRunner

from minetl.contracts.metadata import META_CONTENT, META_FETCHED
from minetl.contracts.statement import STATEMENT_SCHEMA, Evidence
from minetl.core.arrow import parquet_bytes
from minetl.engine.app import Engine
from minetl.engine.stamp import hashed
from minetl.producers.spec import ProducerSpec
from minetl.runner import __main__ as command
from minetl.runner.catalogue import Catalogue
from minetl.unify import steps
from minetl.unify.select import time_limited

pytestmark = pytest.mark.fast

CATALOG = Path(__file__).resolve().parents[4] / "catalog"
A, B = "xx_example_a", "xx_example_b"
TABLES = {(A, "one"), (A, "two"), (B, "data")}
FETCHED = "2026-05-01T00:00:00+00:00"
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
      kind: {range: kind_of}
      depth_m: {range: float, unit: {ucum_code: m}, minimum_value: 0}
      note: {range: string}
      unused_m: {range: float, unit: {ucum_code: m}}
"""


def _sssom(rows: dict[str, str]) -> str:
    lines = ["subject_label\tpredicate_id\tobject_id\tconfidence"]
    lines += [f"{word}\tskos:exactMatch\tamaterm:kind_of/{term}\t1.0" for word, term in rows.items()]
    return "\n".join(lines) + "\n"


def _block(source: str, columns: dict[str, Any], **more: Any) -> dict[str, Any]:
    return {"record": {"kind": "site", "key_space": source, "key": "id"}, "columns": columns, **more}


ONE = {
    "country": "XX",
    "blocks": [
        _block(A, {"kind": {"is": "kind", "by": "label", "codes": "kinds"}, "depth": {"is": "depth_m", "unit": "m"}})
    ],
}
TWO = {"blocks": [_block(A, {"note": "note"}, query="notes.sql")]}
DATA = {
    "blocks": [
        _block(B, {"kind": {"is": "kind", "by": "label", "codes": "others"}, "depth": {"is": "depth_m", "unit": "m"}})
    ]
}


class World:
    """A catalogue of two invented sources, three stored tables, and the runs over them."""

    def __init__(self, root: Path, ran: list[tuple[str, str]]) -> None:
        self.root, self.ran = root, ran
        self.catalog, self.store, self.work = root / "catalog", root / "store", root / "work"
        self.write("unify/minetl.yaml", VOCABULARY)
        self.write("unify/countries.yaml", "XX: [0, 0, 10, 10]\n")
        for name in ("unify.yaml", "unify/name_noise.yaml"):  # what the steps after map read
            self.write(name, (CATALOG / name).read_text())
        self.write("key_spaces.yaml", yaml.safe_dump([{"key_space": s, "source": s} for s in (A, B)]))
        entries = {
            s: {"kind": "file", "url": "https://example.org/a.csv", "country": "XX", "licence": "CC-BY-4.0"}
            for s in (A, B)
        }
        self.write("sources/xx.yaml", yaml.safe_dump(entries))
        self.mapping(A, {"one": ONE, "two": TWO})
        self.mapping(B, {"data": DATA})
        self.write(f"mappings/{A}/kinds.sssom.tsv", _sssom({"Shaft": "SHAFT", "Adit": "ADIT"}))
        self.write(f"mappings/{B}/others.sssom.tsv", _sssom({"Shaft": "SHAFT"}))
        self.write(f"mappings/{A}/notes.sql", "SELECT _row, id, note FROM T\n")
        self.table(A, "one", {"id": ["1", "2"], "kind": ["Shaft", "Adit"], "depth": ["3", "4"]})
        self.table(A, "two", {"id": ["1", "2"], "note": ["wet", "dry"]})
        self.table(B, "data", {"id": ["1"], "kind": ["Shaft"], "depth": ["5"]})

    def write(self, name: str, text: str) -> None:
        path = self.catalog / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)

    def edit(self, name: str, old: str, new: str) -> None:
        text = (self.catalog / name).read_text()
        assert old in text
        self.write(name, text.replace(old, new, 1))

    def mapping(self, source: str, tables: dict[str, Any]) -> None:
        self.write(f"mappings/{source}/mapping.yaml", yaml.safe_dump(tables, sort_keys=False))

    def table(self, source: str, name: str, columns: dict[str, Any], fetched: str = FETCHED) -> None:
        table, content = hashed(pa.table(columns))
        path = self.store / "tables" / source / name / "part-00000.parquet"
        path.parent.mkdir(parents=True, exist_ok=True)
        pq.write_table(table.replace_schema_metadata({META_CONTENT: content, META_FETCHED: fetched}), path)

    def command(self, *args: str) -> tuple[int, str]:
        where = ["--store", self.store.as_uri(), "--catalog", str(self.catalog), "--work", str(self.work)]
        found = CliRunner().invoke(command.app, ["unify", *args, *where])
        if found.exception is not None and not isinstance(found.exception, SystemExit):
            raise found.exception
        return found.exit_code, found.output

    def run(self, *args: str) -> set[tuple[str, str]]:
        """A run that must succeed; the tables whose map ran."""
        self.ran.clear()
        code, output = self.command(*args)
        assert code == 0, output
        assert f"{len(self.ran)} tables mapped" in output
        return set(self.ran)

    def file(self, source: str) -> Path:
        return self.work / "unify" / steps.statement_path(source)

    def rows(self, source: str) -> list[dict[str, Any]]:
        return pq.read_table(self.file(source)).to_pylist()

    def of(self, source: str, table: str) -> list[dict[str, Any]]:
        return [r for r in self.rows(source) if json.loads(r["evidence"])[Evidence.TABLE] == table]

    def written(self) -> dict[Path, int]:
        return {p: p.stat().st_mtime_ns for p in (self.work / "unify").rglob("*.parquet")}

    def mapped_files(self) -> dict[str, int]:
        """The statement files, which alone are the maps'."""
        return {s: self.file(s).stat().st_mtime_ns for s in (A, B) if self.file(s).exists()}


@pytest.fixture
def world(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> World:
    ran: list[tuple[str, str]] = []
    real = steps.map_table

    def seen(files: Sequence[Path], **given: Any) -> pa.Table:
        ran.append((given["mapping"].source, given["table"]))
        return real(files, **given)

    monkeypatch.setattr(steps, "map_table", seen)
    return World(tmp_path, ran)


def test_the_file_of_a_source_is_whole_and_sorted_and_a_second_run_maps_nothing(world: World) -> None:
    assert world.run() == TABLES
    rows = world.rows(A)
    assert [(r["record_id"], r["property"], r["id"]) for r in rows] == sorted(
        (r["record_id"], r["property"], r["id"]) for r in rows
    )
    assert len(world.of(A, "one")) == 4 and len(world.of(A, "two")) == 2
    schema = pq.read_schema(world.file(A))
    assert schema.names[: len(STATEMENT_SCHEMA)] == STATEMENT_SCHEMA.names
    assert {"row_hash", "producer", "input_hash"} <= set(schema.names)
    before = world.written()
    assert world.run() == set()
    assert world.written() == before
    assert not (world.store / command.SPILL).exists()
    assert not (world.store / "facets").exists()  # the rebuild's own facets are not touched


@pytest.mark.parametrize("given", [("--only", A, B), ("--only", f"{A},{B}"), ("--only", A, "--only", B)])
def test_only_names_the_sources(world: World, given: tuple[str, ...]) -> None:
    assert world.run(*given) == TABLES


def test_only_leaves_the_other_sources_alone(world: World) -> None:
    assert world.run("--only", B) == {(B, "data")}
    assert not world.file(A).exists()


def test_a_source_with_no_mapping_folder_is_refused(world: World) -> None:
    code, output = world.command("--only", "xx_example_c")
    assert code == 2 and "xx_example_c" in output


def _code_row(world: World) -> None:
    world.edit(f"mappings/{A}/kinds.sssom.tsv", "amaterm:kind_of/ADIT", "amaterm:kind_of/SHAFT")


def _stored_part(world: World) -> None:
    world.table(A, "two", {"id": ["1", "2"], "note": ["wet", "flooded"]})


def _fetched(world: World) -> None:
    world.table(A, "two", {"id": ["1", "2"], "note": ["wet", "dry"]}, fetched="2026-06-01T00:00:00+00:00")


def _mapping(world: World) -> None:
    world.edit(f"mappings/{A}/mapping.yaml", "unit: m", "unit: '[ft_i]'")


def _query(world: World) -> None:
    world.edit(f"mappings/{A}/notes.sql", "note FROM", "upper(note) AS note FROM")


def _vocabulary(world: World) -> None:
    world.edit(
        "unify/minetl.yaml",
        "kind_of: {permissible_values: {SHAFT: {}, ADIT: {}}}",
        "kind_of: {permissible_values: {SHAFT: {}, ADIT: {}, PIT: {}}}",
    )


def _bound(world: World) -> None:
    world.edit("unify/minetl.yaml", "minimum_value: 0", "minimum_value: 4")


def _box(world: World) -> None:
    world.edit("unify/countries.yaml", "10, 10", "20, 10")


def _licence(world: World) -> None:
    world.edit("sources/xx.yaml", "CC-BY-4.0", "CC0-1.0")  # the first entry is A's


def test_a_changed_code_row_changes_the_rows_of_its_table(world: World) -> None:
    world.run()
    assert {r["term"] for r in world.of(A, "one") if r["property"] == "kind"} == {"SHAFT", "ADIT"}
    others = world.of(A, "two")
    _code_row(world)
    assert world.run() == {(A, "one")}
    assert {r["term"] for r in world.of(A, "one") if r["property"] == "kind"} == {"SHAFT"}
    assert world.of(A, "two") == others


@pytest.mark.parametrize(
    ("change", "redone"),
    [
        (_code_row, {(A, "one")}),
        (_stored_part, {(A, "two")}),
        (_fetched, {(A, "two")}),
        (_mapping, {(A, "one")}),
        (_query, {(A, "two")}),
        (_vocabulary, {(A, "one"), (B, "data")}),  # the tables that state a term of the list
        (_bound, {(A, "one"), (B, "data")}),  # and those that state the property
        (_box, {(A, "one")}),  # the one that names a country
        (_licence, {(A, "one"), (A, "two")}),
    ],
    ids=lambda x: getattr(x, "__name__", ""),
)
def test_a_table_is_mapped_again_when_what_its_rows_depend_on_changes(
    world: World, change: Any, redone: set[tuple[str, str]]
) -> None:
    world.run()
    change(world)
    assert world.run() == redone
    assert world.run() == set()


def test_a_new_version_of_the_mapping_code_redoes_every_table(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    world.run()
    monkeypatch.setattr(steps, "MAP", ProducerSpec(id="map", version=steps.MAP.version + 1, outputs=(steps.STATEMENT,)))
    assert world.run() == TABLES


@pytest.mark.parametrize(
    ("name", "old", "new"),
    [
        (f"mappings/{A}/mapping.yaml", "one:", "# a comment\none:"),
        (f"mappings/{A}/kinds.sssom.tsv", "subject_label", "# a comment\nsubject_label"),
        (f"mappings/{A}/notes.sql", "SELECT _row,", "-- a comment\nSELECT /* and another */ _row,"),
        ("unify/minetl.yaml", "classes:", "# a comment\nclasses:"),
        ("unify/minetl.yaml", "note: {range: string}", "note: {range: string, description: A remark.}"),
        ("unify/minetl.yaml", "unused_m: {range: float", "unused_m: {range: integer"),
        ("unify/countries.yaml", "XX:", "YY: [1, 1, 2, 2]\nXX:"),
    ],
    ids=[
        "mapping comment",
        "code comment",
        "query comment",
        "vocabulary comment",
        "description",
        "unused",
        "box of another",
    ],
)
def test_what_no_row_depends_on_maps_nothing(world: World, name: str, old: str, new: str) -> None:
    world.run()
    before = world.mapped_files()
    world.edit(name, old, new)
    assert world.run() == set()
    assert world.mapped_files() == before


def test_another_sources_mapping_redoes_only_its_own(world: World) -> None:
    world.run()
    before = world.file(A).read_bytes()
    world.edit(f"mappings/{B}/mapping.yaml", "unit: m", "unit: '[ft_i]'")
    assert world.run() == {(B, "data")}
    assert world.file(A).read_bytes() == before


def test_a_failed_table_keeps_its_last_rows_and_stops_no_other(world: World) -> None:
    world.run()
    kept = world.of(A, "one")
    world.edit(f"mappings/{A}/notes.sql", "note FROM", "upper(note) AS note FROM")
    world.table(A, "one", {"id": ["1", "2"], "kind": ["Shaft", "Adit"], "depth": ["3", "4"], "new": ["x", "y"]})
    code, output = world.command()
    assert code == 1
    assert f"{A}/one: columns with no row" in output
    assert world.of(A, "one") == kept
    assert {r["text"] for r in world.of(A, "two")} == {"WET", "DRY"}
    before = world.written()
    assert world.command()[0] == 1  # still named, and nothing is written again
    assert world.written()[world.file(A)] == before[world.file(A)]
    world.table(A, "one", {"id": ["1", "2"], "kind": ["Shaft", "Adit"], "depth": ["3", "4"]})
    world.run()
    assert world.of(A, "one") == kept


def test_a_table_that_fails_while_it_is_mapped_keeps_its_last_rows(world: World) -> None:
    world.run()
    kept = world.of(A, "one")
    sssom = f"mappings/{A}/kinds.sssom.tsv"
    said = (world.catalog / sssom).read_text()
    world.write(sssom, said + "Shaft\tskos:exactMatch\tamaterm:kind_of/ADIT\t1.0\n")  # one word, two terms
    code, output = world.command()
    assert code == 1 and f"{A}/one: " in output and "two terms" in output
    assert world.of(A, "one") == kept and len(world.of(A, "two")) == 2
    _query(world)  # another table's change is written beside the rows that stay
    assert world.command()[0] == 1
    assert world.of(A, "one") == kept
    world.write(sssom, said)
    world.run()
    assert world.of(A, "one") == kept


def test_a_table_that_was_never_written_and_fails_leaves_no_file(world: World) -> None:
    world.mapping(B, {"data": DATA, "gone": DATA})
    code, output = world.command()
    assert code == 1 and f"{B}/gone: not stored" in output
    assert len(world.rows(B)) == 2
    world.mapping(B, {"gone": DATA})
    world.file(B).unlink()
    assert world.command("--only", B)[0] == 1
    assert not world.file(B).exists()


def test_a_table_without_row_hashes_is_named(world: World) -> None:
    path = world.store / "tables" / B / "data" / "part-00000.parquet"
    pq.write_table(pa.table({"id": ["1"], "kind": ["Shaft"], "depth": ["5"]}), path)
    code, output = world.command()
    assert code == 1 and f"{B}/data: decoded by an older version" in output
    assert len(world.of(A, "one")) == 4


def test_a_table_that_leaves_the_mapping_loses_its_rows(world: World) -> None:
    world.run()
    world.mapping(A, {"one": ONE})
    assert world.run() == set()
    assert world.of(A, "two") == [] and len(world.of(A, "one")) == 4
    world.mapping(A, {"one": {"blocks": []}})
    world.run()
    assert not world.file(A).exists()  # a source that says nothing has no file


def test_a_source_that_leaves_the_mappings_loses_its_file(world: World) -> None:
    world.run()
    for path in (world.catalog / "mappings" / A).iterdir():
        path.unlink()
    staged = world.work / "unify" / "steps" / A
    other = world.work / "unify" / "other.txt"
    other.write_text("not of this step")
    assert staged.is_dir()
    assert world.run("--only", B) == set()
    assert not world.file(A).exists() and not staged.exists()  # on every run
    assert other.exists()


def test_a_withdrawn_source_loses_its_file_and_its_staged_rows_on_every_run(world: World) -> None:
    world.run()
    world.edit(
        "sources/xx.yaml", "licence: CC-BY-4.0", "licence: CC-BY-4.0\n  not_filled: terms\n  redistribute: false"
    )
    assert world.run("--only", B) == set()
    assert not world.file(A).exists() and not (world.work / "unify" / "steps" / A).exists()
    assert world.file(B).exists() and (world.work / "unify" / "steps" / B).is_dir()


KILLED = """
import sys, time
from pathlib import Path
from minetl.runner import __main__ as command
from minetl.unify import steps

real, calls, marker = steps.map_table, [], Path(sys.argv[1])

def waits(files, **given):
    calls.append(1)
    if len(calls) == 2:
        marker.touch()
        time.sleep(600)
    return real(files, **given)

steps.map_table = waits
command.app(sys.argv[2:])
"""


def test_a_killed_run_is_made_good_by_the_next(world: World, tmp_path: Path) -> None:
    marker = tmp_path / "marker"
    where = ["--store", world.store.as_uri(), "--catalog", str(world.catalog), "--work", str(world.work)]
    env = os.environ | {"PYTHONPATH": os.pathsep.join(sys.path)}
    process = subprocess.Popen(
        [sys.executable, "-c", KILLED, str(marker), "unify", *where],
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    )
    deadline = time.monotonic() + 60
    while not marker.exists() and process.poll() is None and time.monotonic() < deadline:
        time.sleep(0.02)
    process.send_signal(signal.SIGKILL)
    out, _ = process.communicate(timeout=60)
    assert marker.exists(), out[-4000:]
    assert not world.file(A).exists()
    assert world.run() == TABLES - {(A, "one")}  # what was mapped before the kill is not mapped again
    assert len(world.of(A, "one")) == 4 and len(world.of(A, "two")) == 2 and len(world.rows(B)) == 2


def test_the_steps_have_a_memory_limit_two_threads_and_a_spill_folder(tmp_path: Path) -> None:
    with duckdb.connect(config=steps.duckdb_config(tmp_path / "spill")) as con:
        found = con.execute(
            "SELECT current_setting('memory_limit'), current_setting('threads'), current_setting('temp_directory')"
        ).fetchall()
    assert found == [("953.6 MiB", 2, str(tmp_path / "spill"))]


def test_a_query_is_interrupted_after_its_time() -> None:
    with duckdb.connect() as con, pytest.raises(duckdb.InterruptException), time_limited(con, 0.2):
        con.execute("SELECT count(*) FROM range(100000000) a, range(100000000) b WHERE a.range + b.range = -1")


def test_a_mapping_folders_key_spaces_are_listed(world: World) -> None:
    world.write("key_spaces.yaml", f"- {{key_space: {A}, source: {A}}}\n")
    with pytest.raises(Exception, match=f"mapping {B}: the key space {B} has no line"):
        _ = Catalogue(world.catalog).key_spaces
    world.write("key_spaces.yaml", f"- {{key_space: {A}, source: {A}}}\n- {{key_space: {B}, source: {B}}}\n")
    assert [s.name for s in Catalogue(world.catalog).key_spaces] == [A, B]


def test_a_version_raised_while_a_table_fails_still_writes_it_later(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    world.run()
    mapped = steps.map_table
    broken = [True]

    def newer(files: Sequence[Path], **given: Any) -> pa.Table:
        if broken and given["table"] == "one":
            raise OSError("for the moment")
        found = mapped(files, **given)
        return found.set_column(found.schema.get_field_index("said"), "said", pa.array(["new"] * found.num_rows))

    monkeypatch.setattr(steps, "map_table", newer)
    monkeypatch.setattr(steps, "MAP", ProducerSpec(id="map", version=steps.MAP.version + 1, outputs=(steps.STATEMENT,)))
    assert world.command()[0] == 1
    assert {r["said"] for r in world.of(A, "one")} != {"new"}
    broken.clear()
    assert world.command()[0] == 0
    assert {r["said"] for r in world.of(A, "one")} == {"new"}


def test_an_error_of_the_engine_fails_its_source_and_stops_no_other(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    world.run()
    kept = world.rows(A)
    update = Engine.update

    def broken(engine: Engine, *args: Any, **kwargs: Any) -> Any:
        if engine.work.name == A:
            raise RuntimeError("Alex Example")
        return update(engine, *args, **kwargs)

    monkeypatch.setattr(Engine, "update", broken)
    world.edit(f"mappings/{B}/mapping.yaml", "unit: m", "unit: '[ft_i]'")
    code, output = world.command()
    assert code == 1
    assert f"{A}/one: RuntimeError; last rows kept" in output and f"{A}/two: RuntimeError" in output
    assert "Alex" not in output
    assert world.rows(A) == kept
    assert world.rows(B)[0]["source"] == B and "1 tables mapped" in output


def test_a_failed_component_is_logged_by_its_name_and_the_class_of_its_error(
    world: World, monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str], caplog: pytest.LogCaptureFixture
) -> None:
    def quotes(files: Sequence[Path], **given: Any) -> pa.Table:
        raise ValueError(f"Alex Example in {files[0]}")

    monkeypatch.setattr(steps, "map_table", quotes)
    code, output = world.command("--only", B)
    said = output + caplog.text + "".join(capfd.readouterr())
    assert code == 1
    assert "Alex" not in said and "Traceback" not in said and "part-00000" not in said
    assert any(
        B in r.getMessage() and "data" in r.getMessage() and "ValueError" in r.getMessage() for r in caplog.records
    )


def test_last_rows_kept_is_said_only_where_they_are(world: World) -> None:
    world.mapping(B, {"data": DATA, "gone": DATA})
    code, output = world.command()
    assert code == 1 and f"{B}/gone: not stored\n" in output
    assert "last rows kept" not in output
    pq.write_table(pa.table({"id": ["1"]}), world.store / "tables" / B / "data" / "part-00000.parquet")
    code, output = world.command()
    line = next(x for x in output.splitlines() if f"{B}/data: " in x)
    assert line.endswith("; last rows kept")


@pytest.mark.parametrize(("key", "value"), [("lang", "en"), ("distance_m", 25), ("copied_m", 5)])
def test_what_only_matching_reads_maps_nothing(world: World, key: str, value: object) -> None:
    world.run()
    before = world.mapped_files()
    world.mapping(A, {"one": {**ONE, key: value}, "two": TWO})
    assert world.run() == set()
    assert world.mapped_files() == before


def test_the_file_is_written_as_a_stream_with_the_bytes_of_the_whole_table(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    def whole(*_: object, **__: object) -> bytes:
        raise AssertionError("the whole table was held as bytes")

    monkeypatch.setattr(steps, "parquet_bytes", whole, raising=False)
    monkeypatch.setattr(steps, "ROW_GROUP", 3)
    n = 3000
    world.table(B, "data", {"id": [str(i) for i in range(n)], "kind": ["Shaft"] * n, "depth": ["5"] * n})
    world.run("--only", B)
    found = pq.read_table(world.file(B))
    assert pq.read_metadata(world.file(B)).num_row_groups == -(-found.num_rows // 3)
    meta = {k.decode(): v.decode() for k, v in (found.schema.metadata or {}).items() if not k.startswith(b"ARROW")}
    assert world.file(B).read_bytes() == parquet_bytes(found, meta, row_group_size=3)


@pytest.mark.filterwarnings("error:Arrow output on a DB-API result")
def test_the_rows_of_a_source_are_read_without_a_copy_of_them_all(world: World) -> None:
    world.run()
