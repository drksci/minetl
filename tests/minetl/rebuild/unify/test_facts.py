"""The bounds on a table's facts and on its proposer (design section 5), each passing and failing."""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import replace
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
import shapely

from minetl.contracts.columns import SOURCE_ROW_HASH
from minetl.contracts.keys import record_id
from minetl.contracts.metadata import META_CRS, META_FETCHED
from minetl.contracts.statement import STATEMENT_SCHEMA, Evidence, Invalid
from minetl.contracts.types import ChangeState, MappingOrigin
from minetl.unify import facts
from minetl.unify.facts import FactBound, misses
from minetl.unify.map import map_table
from minetl.unify.mapping import SourceMapping, TableMapping
from minetl.unify.model import load
from minetl.unify.trial import Bound, Inputs, Table
from rebuild.unify.fixtures import CATALOG
from rebuild.unify.test_trial import SOURCE, column, failed, inputs, names, proposal, run

pytestmark = pytest.mark.fast

SITES = "xx_sites"  # another source, whose numbering the key space is
COUNTRY = "XX"


def _stored(path: Path, columns: Mapping[str, list[Any]]) -> Path:
    rows = len(next(iter(columns.values())))
    stored = pa.table({**columns, SOURCE_ROW_HASH: [f"{path.stem}{i}" for i in range(rows)]})
    pq.write_table(stored.replace_schema_metadata({META_FETCHED: "2026-12-01T00:00:00+00:00"}), path)
    return path


def _statements(path: Path, rows: list[dict[str, Any]]) -> Path:
    pq.write_table(pa.Table.from_pylist(rows, STATEMENT_SCHEMA), path)
    return path


def _catalog(root: Path, **said: str) -> Path:
    """A catalogue with `key_spaces.yaml` where `said` gives its lines, and a box for `COUNTRY`."""
    catalog = root / "catalog"
    catalog.mkdir(exist_ok=True)
    if said:
        lines = "".join(f"- {{key_space: {space}, source: {source}}}\n" for space, source in said.items())
        (catalog / "key_spaces.yaml").write_text(lines)
    (catalog / "countries.yaml").write_text(f"{COUNTRY}: {{name: X, bbox: [0, 0, 10, 10]}}\n")
    (catalog / "sources").mkdir(exist_ok=True)
    (catalog / "sources" / "xx.yaml").write_text(f"{SOURCE}: {{country: {COUNTRY}, language: en}}\n")
    return catalog


def _facts(key_space: str = SOURCE, columns: dict[str, Any] | None = None, **said: Any) -> dict[str, Any]:
    block = {"record": {"kind": "site", "key_space": key_space, "key": "ID"}, "columns": columns or {}}
    return {"blocks": [block], **said}


def _misses(
    root: Path,
    said: dict[str, Any],
    stored: Mapping[str, list[Any]],
    statements: list[dict[str, Any]] | None = None,
    theirs: list[dict[str, Any]] | None = None,
    **more: Any,
) -> list[FactBound]:
    files = {"data": [_stored(root / "data.parquet", stored)]}
    of = {(SOURCE, "data"): _statements(root / "statement.parquet", statements or [])}
    if theirs is not None:
        of[SITES, "data"] = _statements(root / "theirs.parquet", theirs)
    mapping = SourceMapping(SOURCE, {"data": TableMapping.model_validate(said)}, {}, {})
    found = misses(
        catalog=_catalog(root, **more.pop("spaces", {})),
        source=SOURCE,
        table="data",
        mapping=mapping,
        files=files,
        statements=of,
        **more,
    )
    return [m.bound for m in found]


def _keys(n: int) -> dict[str, list[Any]]:
    return {"ID": [str(i) for i in range(n)]}


# ---- key


@pytest.mark.parametrize(("blank", "found"), [(1, []), (2, [FactBound.KEY])])
def test_the_key_is_filled_on_nearly_every_row(tmp_path: Path, blank: int, found: list[FactBound]) -> None:
    keys = [None] * blank + [str(i) for i in range(1000 - blank)]
    assert _misses(tmp_path, _facts(), {"ID": keys}) == found


def test_a_key_that_two_rows_share_fails(tmp_path: Path) -> None:
    assert _misses(tmp_path, _facts(), {"ID": ["1", "1", "2"]}) == [FactBound.KEY]


def test_a_table_whose_rows_speak_of_another_record_is_not_called_keyless(tmp_path: Path) -> None:
    said = _facts(SITES)
    theirs = [{"record_id": record_id("site", SITES, k), "property": "name", "text": "A"} for k in ("1", "2")]
    found = _misses(tmp_path, said, {"ID": ["1", "1", "2"]}, [theirs[0]], theirs, spaces={SITES: SITES})
    assert found == []


def test_nor_is_one_beside_the_table_that_holds_its_own_sources_records(tmp_path: Path) -> None:
    files = {
        "data": [_stored(tmp_path / "data.parquet", {"ID": ["1", "1"]})],
        "sites": [_stored(tmp_path / "sites.parquet", {"ID": ["1", "2"]})],
    }
    tables = {name: TableMapping.model_validate(_facts()) for name in files}
    mapping = SourceMapping(SOURCE, tables, {}, {})
    assert facts.key_misses(SOURCE, "data", mapping, files, None) == []
    assert facts.key_misses(SOURCE, "data", mapping, {"data": files["data"]}, None) != []


@pytest.mark.parametrize(("keys", "kept"), [(["1", "2"], "ID"), (["1", "1"], "_row")])
def test_a_key_that_fails_is_replaced_by_the_rows_own_hash(tmp_path: Path, keys: list[str], kept: str) -> None:
    given = inputs(tmp_path, {"NAME": names(2)})
    given.tables[0].files[0].unlink()
    _stored(given.tables[0].files[0], {"ID": keys, "NAME": names(2)})
    done = run(given, [proposal(f"{SOURCE}:data", _facts()), column("NAME", "name")])
    assert {r.state for r in done.rows} == {ChangeState.APPLIED}
    [row] = [r for r in done.rows if r.subject.endswith(":data")]
    assert json.loads(row.after or "")["blocks"][0]["record"]["key"] in (kept, [kept])


# ---- points, language, country, distance


@pytest.mark.parametrize(("outside", "found"), [(2, []), (3, [FactBound.POINTS])])
def test_the_points_lie_in_the_stated_country(tmp_path: Path, outside: int, found: list[FactBound]) -> None:
    point = shapely.to_wkb(shapely.Point(1, 1))
    bad = {"geometry_wkb": point, "evidence": json.dumps({Evidence.INVALID: Invalid.OUTSIDE_COUNTRY})}
    rows = [bad] * outside + [{"geometry_wkb": point, "evidence": "{}"}] * (100 - outside)
    assert _misses(tmp_path, _facts(country=COUNTRY), _keys(1), rows) == found


@pytest.mark.parametrize(
    ("said", "found"),
    [
        ({"lang": "en-AU", "country": "xx-a", "distance_m": 250, "copied_m": 250}, []),
        ({"lang": "cs"}, [FactBound.LANGUAGE]),
        ({"country": "ZZ"}, [FactBound.COUNTRY, FactBound.COUNTRY]),
        ({"distance_m": 251}, [FactBound.DISTANCE]),
        ({"distance_m": 10, "copied_m": 11}, [FactBound.DISTANCE]),
    ],
)
def test_the_language_country_and_distance_stated(tmp_path: Path, said: dict[str, Any], found: list[FactBound]) -> None:
    assert _misses(tmp_path, _facts(**said), _keys(1)) == found


# ---- names and kind


@pytest.mark.parametrize(
    ("values", "found"),
    [
        (names(20), []),
        (["A mine", "B"] * 10, [FactBound.NAMES]),  # one character
        (["Gold mine", "Tin mine"] * 10, [FactBound.NAMES]),  # a list, not names
        ([str(i + 100) for i in range(20)], [FactBound.NAMES]),  # numbers, not text
        ([*names(19), "x" * 121], [FactBound.NAMES]),
    ],
)
def test_what_is_taken_as_name_reads_as_names(tmp_path: Path, values: list[str], found: list[FactBound]) -> None:
    said = _facts(columns={"NAME": "name"})
    assert _misses(tmp_path, said, _keys(len(values)) | {"NAME": values}) == found


@pytest.mark.parametrize(("other", "found"), [("site.depth", []), ("working.depth_m", [FactBound.KIND])])
def test_most_of_what_the_columns_mean_is_of_the_kind(tmp_path: Path, other: str, found: list[FactBound]) -> None:
    said = _facts(columns={"A": "note", "B": "remark", "C": "note"})
    meant = {"A": ["site.note"], "B": [other], "C": [other]}
    stored = _keys(1) | {name: ["x"] for name in "ABC"}
    assert _misses(tmp_path, said, stored, meant=meant) == found


# ---- key spaces


def test_a_key_space_that_is_not_listed_is_a_gap(tmp_path: Path) -> None:
    assert _misses(tmp_path, _facts(), _keys(1), spaces={"other": SOURCE}) == [FactBound.UNLISTED]
    assert _misses(tmp_path, _facts(), _keys(1), spaces={SOURCE: SOURCE}) == []


@pytest.mark.parametrize(
    ("there", "called", "found"),
    [(9, "Mine", []), (8, "Mine", [FactBound.KEY_SPACE]), (10, "Else", [FactBound.KEY_SPACE])],
)
def test_a_key_space_said_to_be_an_existing_one_is(
    tmp_path: Path, there: int, called: str, found: list[FactBound]
) -> None:
    mine = [
        {"record_id": record_id("site", SITES, str(i)), "property": "name", "text": f"Mine {i}", "is_invalid": False}
        for i in range(10)
    ]
    theirs = [r | {"text": f"{called} {i}"} for i, r in enumerate(mine[:there])]
    got = _misses(tmp_path, _facts(SITES), _keys(10), mine, theirs, spaces={SITES: SITES})
    assert got == found


# ---- the proposer's bar


@pytest.mark.parametrize(("measured", "state"), [(0.95, ChangeState.APPLIED), (0.949, ChangeState.WAITING)])
def test_what_a_proposer_below_the_bar_proposes_waits(tmp_path: Path, measured: float, state: ChangeState) -> None:
    given = inputs(tmp_path, {"NOTE": ["x"]}, precision={"a model": measured})
    done = run(given, [proposal(f"{SOURCE}:data", _facts()), column("NOTE", "note")])
    assert {r.state for r in done.rows} == {state}
    assert failed(done, ".NOTE") == ([] if state is ChangeState.APPLIED else [Bound.BELOW_BAR])


def test_it_comes_back_when_its_proposer_reaches_the_bar_and_a_person_has_no_bar(tmp_path: Path) -> None:
    given = inputs(tmp_path, {"NOTE": ["x"]}, precision={})
    rows = [proposal(f"{SOURCE}:data", _facts()), column("NOTE", "note")]
    first = run(given, rows)
    assert run(given, rows, first, "run-2").rows == ()
    reached = run(replace(given, precision={"a model": 1.0}), rows, first, "run-2")
    assert {r.state for r in reached.rows} == {ChangeState.APPLIED}
    rows = [proposal(f"{SOURCE}:data", _facts()), column("NOTE", "note")]
    by_hand = [r.model_copy(update={"origin": MappingOrigin.CURATED, "author": "Alex Example"}) for r in rows]
    assert {r.state for r in run(given, by_hand).rows} == {ChangeState.APPLIED}


def test_a_failed_bound_holds_the_facts_back_in_a_trial(tmp_path: Path) -> None:
    given: Inputs = inputs(tmp_path, {"NAME": ["a", "b"]})
    done = run(given, [proposal(f"{SOURCE}:data", _facts()), column("NAME", "name")])
    assert failed(done, ".NAME") == [FactBound.NAMES]
    assert isinstance(given.tables[0], Table)


# ---- what the review found


def test_a_table_that_says_it_lists_a_key_space_is_still_held_to_it(tmp_path: Path) -> None:
    said = _facts(SITES)
    said["blocks"][0]["record"]["lists"] = True
    theirs = [{"record_id": record_id("site", SITES, "99"), "property": "name", "text": "A"}]
    mine = [{"record_id": record_id("site", SITES, "1"), "property": "name", "text": "A"}]
    assert _misses(tmp_path, said, _keys(2), mine, theirs, spaces={SITES: SITES}) == [FactBound.KEY_SPACE]


def _rows(n: int, **said: Any) -> list[dict[str, Any]]:
    return [{"record_id": record_id("site", SITES, str(i)), **said} for i in range(n)]


def test_keys_that_nothing_can_be_compared_by_need_a_sibling_that_agrees(tmp_path: Path) -> None:
    keys_only = _rows(10, property="note", text="x")
    theirs = _rows(10, property="name", text="Mine")
    got = _misses(tmp_path, _facts(SITES), _keys(10), keys_only, theirs, spaces={SITES: SITES})
    assert got == [FactBound.KEY_SPACE]
    files = {n: [_stored(tmp_path / f"{n}.parquet", _keys(10))] for n in ("data", "other")}
    statements = {
        (SOURCE, "data"): _statements(tmp_path / "s-data.parquet", keys_only),
        (SOURCE, "other"): _statements(tmp_path / "s-other.parquet", theirs),
        (SITES, "data"): _statements(tmp_path / "s-theirs.parquet", theirs),
    }
    tables = {n: TableMapping.model_validate(_facts(SITES)) for n in files}
    found = misses(
        catalog=_catalog(tmp_path, **{SITES: SITES}),
        source=SOURCE,
        table="data",
        mapping=SourceMapping(SOURCE, tables, {}, {}),
        files=files,
        statements=statements,
    )
    assert found == []


def test_a_table_with_points_and_no_country_fails(tmp_path: Path) -> None:
    point = shapely.to_wkb(shapely.Point(1, 1))
    assert _misses(tmp_path, _facts(), _keys(1), [{"geometry_wkb": point, "evidence": "{}"}]) == [FactBound.POINTS]


@pytest.mark.parametrize("measured", [float("nan"), 0.5])
def test_the_bar_holds_for_every_row_that_no_person_wrote(tmp_path: Path, measured: float) -> None:
    given = inputs(tmp_path, {"NOTE": ["x"]}, precision={"a model": measured})
    rows = [proposal(f"{SOURCE}:data", _facts()), column("NOTE", "note")]
    derived = [r.model_copy(update={"origin": MappingOrigin.DERIVED}) for r in rows]
    for said in (rows, derived):
        assert {r.state for r in run(given, said).rows} == {ChangeState.WAITING}


def test_a_register_and_its_detail_that_arrive_together_keep_their_keys(tmp_path: Path) -> None:
    given = inputs(tmp_path, {"NAME": names(2)})
    detail = given.tables[0].files[0]
    detail.unlink()
    _stored(detail, {"ID": ["1", "1"], "NAME": names(2)})
    register = _stored(tmp_path / "register.parquet", {"ID": ["1", "2"], "NAME": names(2)})
    given = replace(given, tables=(*given.tables, Table(SOURCE, "sites", (register,), "CC-BY-4.0")))
    done = run(given, [proposal(f"{SOURCE}:data", _facts()), proposal(f"{SOURCE}:sites", _facts())])
    [row] = [r for r in done.rows if r.subject.endswith(":data")]
    assert "_row" not in (row.after or "")


# ---- coordinates that are not what they are said to be, by way of `map_table`

POSITION = {
    "Y": {"is": "position", "part": "lat"},
    "X": {"part": "lon", "with": "Y"},
}


def _placed(
    root: Path, columns: Mapping[str, list[Any]], crs: str | None, mapped: dict[str, Any], country: str
) -> list[FactBound]:
    """What `misses` says of the statements that `map_table` gives of a table of points."""
    part = _stored(root / "data.parquet", columns)
    stored = pq.read_table(part)
    metadata = dict(stored.schema.metadata or {}) | ({META_CRS.encode(): crs.encode()} if crs else {})
    pq.write_table(stored.replace_schema_metadata(metadata), part)
    said = TableMapping.model_validate(_facts(columns=mapped, country=country))
    mapping = SourceMapping(SOURCE, {"data": said}, {}, {})
    made = map_table(
        [part],
        catalog=CATALOG,
        mapping=mapping,
        table="data",
        ontology=load(CATALOG / "unify" / "minetl.yaml"),
        licence="CC-BY-4.0",
    )
    pq.write_table(made, root / "statement.parquet")
    found = misses(
        catalog=CATALOG,
        source=SOURCE,
        table="data",
        mapping=mapping,
        files={"data": [part]},
        statements={(SOURCE, "data"): root / "statement.parquet"},
    )
    # the source of these fixtures has no line in the real `key_spaces.yaml`, which is not what they ask about
    return [m.bound for m in found if m.bound is not FactBound.UNLISTED]


@pytest.mark.parametrize(
    ("lat", "lon", "country"),
    [
        (15.0, 50.0, "cz"),  # swapped: a Czech point, read as one in Yemen
        (135.0, -25.0, "au"),  # swapped: off the globe
        (-740000.0, -1040000.0, "cz"),  # metres of S-JTSK given as degrees
        (7000000.0, 500000.0, "au"),  # a grid's northing and easting
    ],
)
def test_coordinates_that_are_swapped_or_of_a_grid_fail(tmp_path: Path, lat: float, lon: float, country: str) -> None:
    columns = {"ID": ["1"], "Y": [lat], "X": [lon]}
    assert _placed(tmp_path, columns, "EPSG:4326", POSITION, country) == [FactBound.POINTS]


@pytest.mark.parametrize("crs", [None, "EPSG:4326"])
def test_a_geometry_in_a_grid_whose_system_is_not_the_stated_one_fails(tmp_path: Path, crs: str | None) -> None:
    grid = shapely.to_wkb(shapely.Point(-740000, -1040000))
    columns = {"ID": ["1"], "SHAPE": [grid]}
    assert _placed(tmp_path, columns, crs, {"SHAPE": "position"}, "cz") == [FactBound.POINTS]


def test_a_shift_of_a_datum_within_the_country_is_not_seen(tmp_path: Path) -> None:
    columns = {"ID": ["1"], "Y": [-25.0], "X": [135.0]}
    assert _placed(tmp_path, columns, "EPSG:4202", POSITION, "au") == []  # AGD66, some 200 m from WGS 84
