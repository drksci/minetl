"""`map_table`: codes, units, `applies`, and a check of every value by its type and by what its property states."""

# (shapely and pyarrow ship partial types)
# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportMissingTypeStubs=false

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
import shapely

from minetl.contracts.columns import COMMON_COLUMNS
from minetl.contracts.keys import record_id
from minetl.contracts.metadata import META_CRS, META_FETCHED, META_GEO
from minetl.contracts.records import SCHEMA_FOLDER
from minetl.contracts.rows import row_faults
from minetl.contracts.statement import STATEMENT_SCHEMA, Evidence, Gap, Invalid
from minetl.sources.catalogue import country_bbox
from minetl.unify.choose import rules
from minetl.unify.held import stated
from minetl.unify.map import map_table
from minetl.unify.mapping import CodeRow, MappingError, SourceMapping, TableMapping, load_mapping
from minetl.unify.model import Ontology, load
from rebuild.unify.fixtures import CATALOG

pytestmark = pytest.mark.fast

SOURCE = "xx_example_a"
FETCHED = "2026-05-01T00:00:00+00:00"
RECORD = {"kind": "site", "key_space": SOURCE, "key": "id"}
VOCABULARY = """
id: https://example.org/test
name: test
imports: ['linkml:types']
types:
  geometry: {typeof: string}
  name: {typeof: string}
  year: {typeof: integer}
enums:
  kind_of: {permissible_values: {SHAFT: {}, ADIT: {}, OTHER: {}}}
  metal: {permissible_values: {AU: {}, CU: {}}}
  size: {permissible_values: {SMALL: {}, LARGE: {}}}
classes:
  place: {}
  site:
    attributes:
      name: {range: name, pattern: '^[A-Z]'}
      note: {range: string}
      code: {range: string, pattern: '[0-9]{3}'}
      kind: {range: kind_of}
      depth_m: {range: float, unit: {ucum_code: m}, minimum_value: 0, annotations: {applies: "kind = 'SHAFT'"}}
      length_m: {range: float, unit: {ucum_code: m}, minimum_value: 0, annotations: {applies: "kind = 'ADIT'"}}
      extent_m: {range: float, unit: {ucum_code: m}}
      mass: {range: float, unit: {ucum_code: t}}
      area: {range: float, unit: {ucum_code: m2}}
      amount: {range: float}
      bearing: {range: float, unit: {ucum_code: deg}, minimum_value: 0, maximum_value: 360}
      grade: {range: float, minimum_value: 0}
      working_count: {range: integer, unit: {ucum_code: '1'}, minimum_value: 0, annotations: {of: kind_of}}
      working_presence: {range: boolean, annotations: {of: kind_of}}
      flag: {range: boolean}
      found_year: {range: year, minimum_value: 1500, annotations: {past: true}}
      updated: {range: date, annotations: {past: true}}
      period: {range: date}
      title: {range: name}
      ahead_year: {range: year}
      metal: {range: metal}
      metal_size: {range: size, annotations: {of: metal}}
      position: {range: geometry}
      outline: {range: geometry}
      within: {range: place}
"""


@pytest.fixture(scope="module")
def ontology(tmp_path_factory: pytest.TempPathFactory) -> Ontology:
    file = tmp_path_factory.mktemp("vocabulary") / "test.yaml"
    file.write_text(VOCABULARY)
    return load(file)


def stored(path: Path, columns: dict[str, Any], crs: str | None = None, fetched: str = FETCHED) -> Path:
    rows = len(next(iter(columns.values())))
    table = pa.table({**columns, "minetl_row_hash": [f"row-{n}" for n in range(rows)]})
    meta = {META_FETCHED: fetched} | ({META_CRS: crs} if crs else {})
    pq.write_table(table.replace_schema_metadata(meta), path)
    return path


class Mapped:
    """One table of invented columns, mapped."""

    def __init__(self, tmp_path: Path, ontology: Ontology) -> None:
        self.tmp_path, self.ontology = tmp_path, ontology

    def __call__(
        self,
        columns: dict[str, Any],
        rows: dict[str, Any],
        *,
        codes: Mapping[str, Sequence[tuple[str, str | None]]] | None = None,
        vocabulary: dict[str, str] | None = None,
        blocks: list[dict[str, Any]] | None = None,
        queries: dict[str, str] | None = None,
        country: str | None = None,
        crs: str | None = None,
        aside: Sequence[str] = (),
    ) -> list[dict[str, Any]]:
        """`codes` is file -> (word, term) with the list of each file in `vocabulary`; a column that no row and no
        key names is set aside by `aside`."""
        files = [stored(self.tmp_path / "part.parquet", {"id": columns.pop("id", None) or [1], **columns}, crs)]
        made = blocks or [{"record": RECORD, "columns": rows}]
        table = TableMapping.model_validate(
            {"blocks": made, "aside": dict.fromkeys(aside, "system"), "country": country}
        )
        said = {
            stem: tuple(CodeRow(w, t, None if t is None else (vocabulary or {})[stem], 1.0) for w, t in pairs)
            for stem, pairs in (codes or {}).items()
        }
        found = map_table(
            files,
            catalog=CATALOG,
            mapping=SourceMapping(SOURCE, {"data": table}, queries or {}, said),
            table="data",
            ontology=self.ontology,
            licence="CC-BY-4.0",
        )
        assert found.schema == STATEMENT_SCHEMA
        return found.to_pylist()


@pytest.fixture
def mapped(tmp_path: Path, ontology: Ontology) -> Mapped:
    return Mapped(tmp_path, ontology)


def why(row: dict[str, Any]) -> str | None:
    return json.loads(row["evidence"]).get(Evidence.INVALID)


def one(rows: list[dict[str, Any]]) -> tuple[str | None, bool]:
    (row,) = rows
    assert row["is_invalid"] == (why(row) is not None)
    return why(row), row["is_invalid"]


# ---- every value type, and every kind of bound: a right and a wrong value

VALUES: list[tuple[str, Any, dict[str, Any], Invalid | None]] = [
    # a text and a name keep to a pattern, which is searched for
    ("note", "anything", {}, None),
    ("name", "Lady Jane", {}, None),
    ("name", "lady jane", {}, Invalid.NOT_THE_PATTERN),
    ("code", "no 123", {}, None),
    ("code", "no 12", {}, Invalid.NOT_THE_PATTERN),
    # a number: its form, its bounds
    ("extent_m", "4", {"unit": "m"}, None),
    ("extent_m", "-4", {"unit": "m"}, None),  # no bound is stated
    ("extent_m", "deep", {"unit": "m"}, Invalid.NOT_A_NUMBER),
    ("extent_m", float("nan"), {"unit": "m"}, Invalid.NOT_FINITE),
    ("extent_m", float("inf"), {"unit": "m"}, Invalid.NOT_FINITE),
    ("mass", "0", {"unit": "t"}, None),
    ("bearing", "0", {"unit": "deg"}, None),
    ("bearing", "360", {"unit": "deg"}, None),
    ("bearing", "-1", {"unit": "deg"}, Invalid.BELOW_MINIMUM),
    ("bearing", "361", {"unit": "deg"}, Invalid.ABOVE_MAXIMUM),
    # a unit
    ("extent_m", "5 m", {}, None),
    ("extent_m", "5 zz", {"unit": "m"}, Invalid.NOT_A_UNIT),
    ("extent_m", "10-20", {"unit": "m"}, Invalid.NOT_A_UNIT),
    ("amount", "5", {"unit": "kg"}, None),
    # a share keeps to what its unit allows
    ("grade", "100", {"unit": "%"}, None),
    ("grade", "101", {"unit": "%"}, Invalid.ABOVE_MAXIMUM),
    ("grade", "101", {"unit": "g/t"}, None),
    ("grade", "2000000", {"unit": "g/t"}, Invalid.ABOVE_MAXIMUM),
    ("grade", "-1", {"unit": "%"}, Invalid.BELOW_MINIMUM),
    # a count is whole, and its unit is one
    ("working_count", "3", {}, None),
    ("working_count", "2.5", {}, Invalid.NOT_A_WHOLE_NUMBER),
    ("working_count", "-1", {}, Invalid.BELOW_MINIMUM),
    # a flag
    ("flag", "TRUE", {}, None),
    ("flag", "maybe", {}, Invalid.NOT_A_FLAG),
    # a year and a date are a day of the calendar, not after the fetch
    ("found_year", "1996", {}, None),
    ("found_year", "2026", {}, None),
    ("found_year", "2027", {}, Invalid.AFTER_THE_FETCH),
    ("found_year", "1499", {}, Invalid.BELOW_MINIMUM),
    ("found_year", "5", {}, Invalid.NOT_A_DATE),
    ("updated", "2016-08-16", {}, None),
    ("updated", "2016-02-30", {}, Invalid.NOT_A_DATE),
    ("updated", "16/08/2016", {}, Invalid.NOT_A_DATE),
    ("updated", "2099-01-01", {}, Invalid.AFTER_THE_FETCH),
    # the day, where it is stated; a day of grace for the publisher's time zone
    ("updated", "2026-05-02", {}, None),
    ("updated", "2026-05-03", {}, Invalid.AFTER_THE_FETCH),
    ("updated", "2026-12", {}, Invalid.AFTER_THE_FETCH),
    # what does not record the past may lie ahead
    ("period", "2099-01-01", {}, None),
    ("ahead_year", "2099", {}, None),
    # a geometry is one
    ("outline", "a field", {}, Invalid.NOT_A_GEOMETRY),
]


@pytest.mark.parametrize(("prop", "value", "more", "fault"), VALUES, ids=[f"{v[0]}-{v[1]}" for v in VALUES])
def test_a_value_is_checked_by_its_type_and_its_property(
    mapped: Mapped, prop: str, value: Any, more: dict[str, Any], fault: Invalid | None
) -> None:
    (row,) = mapped({"v": [value]}, {"v": {"is": prop, **more}})
    assert row["property"] == prop
    assert (why(row), row["is_invalid"]) == (fault, fault is not None)
    assert row["said"] is not None  # what fails is kept as stated


def test_a_value_that_fails_is_kept_as_stated(mapped: Mapped) -> None:
    (row,) = mapped({"v": [-4.0]}, {"v": {"is": "depth_m", "unit": "m"}})
    assert (row["number"], row["said"], row["unit"], why(row)) == (-4.0, "-4", "m", Invalid.BELOW_MINIMUM)


def test_minus_zero_is_written_as_zero(mapped: Mapped) -> None:
    (row,) = mapped({"v": [-0.0]}, {"v": {"is": "extent_m", "unit": "m"}})
    assert str(row["number"]) == "0.0"


def test_empty_text_is_never_stated(mapped: Mapped) -> None:
    assert mapped({"v": ["  "]}, {"v": "note"}) == []


def test_a_unit_is_converted_and_the_publishers_text_is_kept(mapped: Mapped) -> None:
    (row,) = mapped({"v": ["1,000"]}, {"v": {"is": "extent_m", "unit": "[ft_i]"}})
    assert (row["number"], row["unit"], row["said"]) == (pytest.approx(304.8), "m", "1,000")
    assert json.loads(row["evidence"])[Evidence.AS_SERVED] == 1000.0
    (row,) = mapped({"v": ["999 metres"]}, {"v": "extent_m"})
    assert (row["number"], row["unit"], row["said"], row["is_invalid"]) == (999.0, "m", "999 metres", False)


def test_the_unit_of_a_column_is_read_through_its_codes(mapped: Mapped) -> None:
    codes = {"u": [("KM", "km")]}
    rows = {"v": "extent_m", "u": {"part": "unit", "with": "v", "codes": "u"}}
    (row,) = mapped({"v": [2], "u": ["kM"]}, rows, codes=codes, vocabulary={"u": "unit"})
    assert (row["number"], row["unit"], row["is_invalid"]) == (2000.0, "m", False)


# ---- positions


@pytest.mark.parametrize(
    ("lat", "lon", "country", "fault"),
    [
        (-23.5, 148.0, "au-qld", None),
        (91.0, 148.0, None, Invalid.OFF_THE_GLOBE),
        (-23.5, 190.0, None, Invalid.OFF_THE_GLOBE),
        (50.0, 15.0, "CZ", None),
        (-23.5, 148.0, "CZ", Invalid.OUTSIDE_COUNTRY),
        (0.0, 0.0, "AU", Invalid.OUTSIDE_COUNTRY),
        (-23.5, 148.0, "AR", None),  # a country with no box in the catalogue is not checked
    ],
)
def test_a_point_is_on_the_globe_and_in_the_country(
    mapped: Mapped, lat: float, lon: float, country: str | None, fault: Invalid | None
) -> None:
    rows = {"y": {"is": "position", "part": "lat"}, "x": {"part": "lon", "with": "y"}}
    (row,) = mapped({"y": [lat], "x": [lon]}, rows, country=country)
    assert why(row) == fault
    point = shapely.from_wkb(row["geometry_wkb"])
    assert (point.x, point.y) == (lon, lat)


@pytest.mark.parametrize(("metres", "fault"), [(10, None), (-10, Invalid.NEGATIVE_ACCURACY)])
def test_an_accuracy_is_not_below_zero(mapped: Mapped, metres: int, fault: Invalid | None) -> None:
    rows = {
        "y": {"is": "position", "part": "lat"},
        "x": {"part": "lon", "with": "y"},
        "a": {"part": "accuracy", "with": "y"},
    }
    (row,) = mapped({"y": [-23.5], "x": [148.0], "a": [metres]}, rows)
    assert (row["accuracy_m"], why(row)) == (float(metres), fault)


def _wkb(shape: Any) -> bytes:
    return bytes(shapely.to_wkb(shape, byte_order=1))


def test_a_geometry_is_brought_from_the_tables_crs_to_longitude_and_latitude(mapped: Mapped) -> None:
    point = _wkb(shapely.Point(-623235.0, -1005520.0))  # S-JTSK, as the Czech survey serves
    (row,) = mapped({"g": pa.array([point], pa.binary())}, {"g": "position"}, crs="EPSG:5514", country="CZ")
    at = shapely.from_wkb(row["geometry_wkb"])
    assert (at.x, at.y, why(row)) == (pytest.approx(16.2, abs=0.5), pytest.approx(50.5, abs=0.5), None)


@pytest.mark.parametrize(
    ("geometry", "crs", "fault"),
    [
        (_wkb(shapely.Point(148.0, -23.5)), "EPSG:4283", None),
        (_wkb(shapely.box(147.0, -24.0, 149.0, -23.0)), "EPSG:4326", None),
        (_wkb(shapely.Point()), "EPSG:4326", Invalid.EMPTY_GEOMETRY),
        (b"\x01\x02", "EPSG:4326", Invalid.NOT_A_GEOMETRY),
        (_wkb(shapely.Point(148.0, -23.5)), None, Invalid.NO_CRS),
        (_wkb(shapely.Point(float("inf"), 0.0)), "EPSG:4326", Invalid.NOT_FINITE),
        (_wkb(shapely.Point(500000.0, 7000000.0)), "EPSG:4326", Invalid.OFF_THE_GLOBE),
    ],
)
def test_a_geometry_is_checked(mapped: Mapped, geometry: bytes, crs: str | None, fault: Invalid | None) -> None:
    (row,) = mapped({"g": pa.array([geometry], pa.binary())}, {"g": "outline"}, crs=crs)
    assert why(row) == fault
    assert row["geometry_wkb"] is not None


def test_a_geometry_that_the_file_says_is_geoparquet_is_read_as_its_wkb(tmp_path: Path, ontology: Ontology) -> None:
    point = pa.array([_wkb(shapely.Point(148.0, -23.5))], pa.binary())
    table = pa.table({"id": [1], "g": point, "minetl_row_hash": ["h"]})
    geo = {"version": "1.1.0", "primary_column": "g", "columns": {"g": {"encoding": "WKB", "geometry_types": []}}}
    meta = {META_FETCHED: FETCHED, META_CRS: "EPSG:4283", META_GEO: json.dumps(geo)}
    pq.write_table(table.replace_schema_metadata(meta), tmp_path / "a.parquet")
    mapping = TableMapping.model_validate({"blocks": [{"record": RECORD, "columns": {"g": "position"}}]})
    found = map_table(
        [tmp_path / "a.parquet"],
        catalog=CATALOG,
        mapping=SourceMapping(SOURCE, {"data": mapping}, {}, {}),
        table="data",
        ontology=ontology,
        licence="CC-BY-4.0",
    )
    assert found["is_invalid"].to_pylist() == [False]


# ---- terms


def test_a_term_is_in_its_list_or_kept_as_the_publishers_own(mapped: Mapped) -> None:
    codes = {"k": [("Shaft", "SHAFT"), ("Well", "WELL"), ("Other", None)]}
    rows = {"k": {"is": "kind", "by": "label", "codes": "k"}}
    columns = {"id": [1, 2, 3, 4], "k": ["shaft", "Well", "Sump", "Other"]}
    found = {r["said"]: r for r in mapped(columns, rows, codes=codes, vocabulary={"k": "kind_of"})}
    assert (found["shaft"]["term"], why(found["shaft"])) == ("SHAFT", None)
    assert (found["Well"]["term"], why(found["Well"])) == ("WELL", Invalid.NOT_A_TERM)
    assert (found["Sump"]["term"], why(found["Sump"])) == (f"{SOURCE}:Sump", None)  # not judged
    judged = found["Other"]  # judged to name nothing of the list
    assert (judged["property"], judged["term"], judged["text"], why(judged)) == ("kind_raw", None, "Other", None)


def test_a_term_property_with_no_codes_keeps_the_publishers_word_as_its_own_term(mapped: Mapped) -> None:
    (row,) = mapped({"k": ["Sump"]}, {"k": "kind"})
    assert (row["term"], row["text"], row["is_invalid"]) == (f"{SOURCE}:Sump", None, False)


def test_codes_are_matched_exactly_only_where_two_differ_by_case_alone(mapped: Mapped) -> None:
    codes = {"k": [("S", "SHAFT"), ("s", "ADIT"), ("o", "OTHER")]}
    rows = {"k": {"is": "kind", "by": "code", "codes": "k"}}
    found = mapped({"id": [1, 2, 3], "k": ["S", "s", "O"]}, rows, codes=codes, vocabulary={"k": "kind_of"})
    assert {r["said"]: r["term"] for r in found} == {"S": "SHAFT", "s": "ADIT", "O": "OTHER"}


def test_codes_of_another_list_than_the_property_takes_are_refused(mapped: Mapped) -> None:
    rows = {"k": {"is": "kind", "by": "code", "codes": "m"}}
    with pytest.raises(MappingError, match="codes are of"):
        mapped({"k": ["au"]}, rows, codes={"m": [("au", "AU")]}, vocabulary={"m": "metal"})


def test_one_column_may_name_two_files_of_codes(mapped: Mapped) -> None:
    codes = {"a": [("au", "AU")], "b": [("cu", "CU")]}
    rows = {"m": {"is": "metal", "by": "code", "codes": ["a", "b"]}}
    found = mapped({"id": [1, 2], "m": ["au", "cu"]}, rows, codes=codes, vocabulary={"a": "metal", "b": "metal"})
    assert {r["term"] for r in found} == {"AU", "CU"}


def test_of_is_the_term_of_the_other_column_and_a_judged_word_is_never_one(mapped: Mapped) -> None:
    codes = {"s": [("big", "LARGE")], "m": [("au", "AU"), ("xx", None)]}
    vocabulary = {"s": "size", "m": "metal"}
    rows = {
        "m": {"by": "code", "codes": "m"},
        "s": {"is": "metal_size", "of": "m", "by": "label", "codes": "s"},
    }
    columns = {"id": [1, 2, 3], "m": ["au", "xx", "Zz"], "s": ["big", "big", "big"]}
    found = mapped(columns, rows, codes=codes, vocabulary=vocabulary)
    sizes = {r["record_id"][-1]: r["of"] for r in found if r["property"] == "metal_size"}
    assert sizes == {"1": "AU", "2": None, "3": f"{SOURCE}:Zz"}
    (kept,) = [r for r in found if r["property"] == "metal_raw"]  # only `of` names that column
    assert (kept["record_id"][-1], kept["text"], kept["said"]) == ("2", "xx", "xx")


def test_an_of_term_outside_its_list_is_marked(mapped: Mapped) -> None:
    codes = {"m": [("zn", "ZN")]}
    rows = {"m": {"by": "code", "codes": "m"}, "s": {"is": "metal_size", "of": "m"}}
    found = mapped({"m": ["zn"], "s": ["big"]}, rows, codes=codes, vocabulary={"m": "metal"})
    assert [why(r) for r in found] == [Invalid.NOT_A_TERM]


def test_no_presence_or_count_is_stated_of_a_word_without_a_term(mapped: Mapped) -> None:
    codes = {"t": [("SHAFTS", "SHAFT"), ("DREDGING", None)]}
    rows = {
        "t": {"by": "label", "codes": "t"},
        "p": {"is": "working_presence", "of": "t"},
        "n": {"is": "working_count", "of": "t"},
    }
    columns = {"id": [1, 2, 3], "t": ["SHAFTS", "DREDGING", "PANNING"], "p": ["true"] * 3, "n": [2] * 3}
    found = mapped(columns, rows, codes=codes, vocabulary={"t": "kind_of"})
    said = sorted((r["record_id"][-1], r["property"], r["of"], r["term"], r["text"]) for r in found)
    assert said == [
        ("1", "working_count", "SHAFT", None, None),
        ("1", "working_presence", "SHAFT", "true", None),
        ("2", "kind_of_raw", None, None, "DREDGING"),
        ("3", "kind_of_raw", None, f"{SOURCE}:PANNING", None),
    ]


# ---- applies


def test_the_value_goes_to_the_first_property_that_applies(mapped: Mapped) -> None:
    codes = {"k": [("s", "SHAFT"), ("a", "ADIT"), ("o", "OTHER")]}
    rows = {
        "k": {"is": "kind", "by": "code", "codes": "k"},
        "d": {"is": ["depth_m", "length_m", "extent_m"], "unit": "m"},
    }
    columns = {"id": [1, 2, 3, 4], "k": ["s", "a", "o", None], "d": [1, 2, 3, 4]}
    found = mapped(columns, rows, codes=codes, vocabulary={"k": "kind_of"})
    by = {r["record_id"][-1]: r["property"] for r in found if r["number"] is not None}
    assert by == {"1": "depth_m", "2": "length_m", "3": "extent_m", "4": "extent_m"}


def test_the_record_s_terms_are_those_of_every_block(mapped: Mapped) -> None:
    blocks = [
        {"record": RECORD, "columns": {"d": {"is": ["depth_m", "extent_m"], "unit": "m"}}},
        {"record": RECORD, "columns": {"k": "kind"}, "constant": {"kind": "SHAFT"}},
    ]
    found = mapped({"d": [1], "k": ["x"]}, {}, blocks=blocks)
    assert {r["property"] for r in found if r["number"] is not None} == {"depth_m"}


def test_a_value_of_a_property_that_does_not_apply_is_kept_and_said_to_be(mapped: Mapped) -> None:
    codes = {"k": [("a", "ADIT")]}
    rows = {"d": {"is": "depth_m", "unit": "m"}, "k": {"is": "kind", "by": "code", "codes": "k"}}
    found = mapped({"d": [1], "k": ["a"]}, rows, codes=codes, vocabulary={"k": "kind_of"})
    (depth,) = [r for r in found if r["property"] == "depth_m"]
    assert (json.loads(depth["evidence"])[Evidence.APPLIES], depth["is_invalid"]) == (False, False)


# ---- the rows


def test_a_statement_says_who_said_it_and_where_it_was_read(mapped: Mapped) -> None:
    (row,) = mapped({"id": [7], "n": ["Lady Jane"]}, {"n": "name"})
    assert (row["record_id"], row["kind"]) == (record_id("site", SOURCE, "7"), "site")
    assert (row["origin"], row["mapping_origin"], row["confidence"]) == ("source", "curated", 1.0)
    assert (row["source"], row["licence"], row["as_at"], row["mapping_id"]) == (
        SOURCE,
        "CC-BY-4.0",
        FETCHED,
        f"{SOURCE}:data.n",
    )
    assert json.loads(row["evidence"]) == {"table": "data", "key": ["7"], "columns": ["n"]}


def test_a_relation_is_the_id_of_the_record(mapped: Mapped) -> None:
    to = {"kind": "place", "key_space": "xx_places"}
    (row,) = mapped({"p": [12.0]}, {"p": {"is": "within", "to": to}})
    assert row["ref_id"] == record_id("place", "xx_places", "12")


def test_two_statements_with_one_id_are_refused(mapped: Mapped) -> None:
    block = {"record": RECORD, "query": "q.sql", "columns": {"a": "note"}}
    sql = "SELECT id, _row, unnest(['x', 'y']) AS a FROM T"  # two values and no item
    with pytest.raises(MappingError, match="id of another"):
        mapped({}, {}, blocks=[block], queries={"q.sql": sql})


def test_a_column_nothing_reads_is_refused_by_name(mapped: Mapped) -> None:
    with pytest.raises(MappingError, match="'left'"):
        mapped({"left": [1], "n": ["a"]}, {"n": "name"})


def test_a_property_or_a_term_that_is_not_in_the_vocabulary_is_refused(mapped: Mapped) -> None:
    with pytest.raises(MappingError, match="no property"):
        mapped({"n": ["a"]}, {"n": "nothing_of_the_kind"})
    with pytest.raises(MappingError, match="no term"):
        mapped({"n": ["a"]}, {"n": {"is": "note", "of": "metal.PB"}})


# ---- the vocabulary and the schema


@pytest.mark.parametrize(
    ("property_", "why_not"),
    [
        ("{range: string, minimum_value: 0}", "no number or year"),
        ("{range: float, minimum_value: 2, maximum_value: 1}", "above maximum_value"),
        ("{range: float, pattern: x}", "a pattern, and no text"),
        ("{range: string, pattern: '('}", "no regular expression"),
    ],
)
def test_a_bound_that_cannot_bound_is_refused(tmp_path: Path, property_: str, why_not: str) -> None:
    file = tmp_path / "v.yaml"
    file.write_text(
        f"id: x\nname: x\nimports: ['linkml:types']\nclasses:\n  site:\n    attributes:\n      p: {property_}\n"
    )
    with pytest.raises(ValueError, match=why_not):
        load(file)


def test_the_vocabulary_states_no_depth_length_count_or_area_below_zero() -> None:
    ontology = load(CATALOG / "unify" / "minetl.yaml")
    unbounded = [
        f"{kind}.{name}"
        for kind, holder in ontology.classes.items()
        for name, said in holder.attributes.items()
        if name.startswith(("depth", "length", "area_m2", "width", "extent_m")) or name.endswith("_count")
        if said.minimum_value != 0
    ]
    assert unbounded == []


def test_the_schema_of_statement_has_its_columns_and_those_of_every_row(mapped: Mapped) -> None:
    said = json.loads((SCHEMA_FOLDER / "statement.json").read_text())["properties"]
    assert set(said) == set(STATEMENT_SCHEMA.names) | set(COMMON_COLUMNS)
    (row,) = mapped({"v": [-4]}, {"v": {"is": "depth_m", "unit": "m"}})
    engine = {"row_hash": "a" * 64, "producer": "unify", "producer_version": 1, "input_hash": "b" * 64}
    whole = {**row, **engine, "geometry_wkb": None}
    assert row_faults("statement", list(whole), [whole]) == []


def test_the_mappings_of_both_sources_name_their_codes() -> None:
    for source in ("au_qld_minocc", "cz_cgs_dulni_dila"):
        assert load_mapping(CATALOG, source).codes


# ---- what the column of a property can hold

SHAPES: dict[str, tuple[Any, dict[str, Any]]] = {
    "text": ("Lady Jane", {}),
    "term": ("Sump", {"by": "label"}),
    "quantity": ("3", {"unit": "m"}),
    "time": ("1996", {}),
    "geometry": (_wkb(shapely.Point(148.0, -23.5)), {}),
    "relation": ("12", {"to": {"kind": "place", "key_space": "xx_places"}}),
}
HELD_AS = ("title", "note", "kind", "extent_m", "working_count", "flag", "ahead_year", "updated", "outline", "within")


@pytest.mark.parametrize("shape", SHAPES)
@pytest.mark.parametrize("prop", HELD_AS)
def test_a_value_is_valid_exactly_where_its_column_can_hold_it(
    mapped: Mapped, ontology: Ontology, prop: str, shape: str
) -> None:
    value, more = SHAPES[shape]
    column = pa.array([value], pa.binary()) if isinstance(value, bytes) else [value]
    found = mapped({"v": column}, {"v": {"is": prop, **more}}, crs="EPSG:4326")
    with duckdb.connect() as con:
        con.register("s", pa.Table.from_pylist(found, STATEMENT_SCHEMA))
        con.register("r", rules(ontology))
        forms = ", ".join(f"CAST(({form}) AS VARCHAR)" for form in stated("r"))
        query = f"SELECT coalesce({forms}) IS NOT NULL FROM s JOIN r USING (kind, property)"
        held = con.execute(query).fetchall()
    for row, (can,) in zip(found, held, strict=True):
        gap = json.loads(row["evidence"]).get(Evidence.GAP)
        assert row["is_invalid"] == (not can and gap is None), (why(row), gap)


@pytest.mark.parametrize(
    ("value", "more", "prop", "gap"),
    [
        ("5", {}, "extent_m", Gap.NO_UNIT),
        ("-5", {}, "amount", Gap.NO_UNIT),
        ("5", {"unit": "[lb_av]"}, "mass", Gap.UNIT_NOT_CONVERTED),
        ("500", {"unit": "km2"}, "bearing", Gap.UNIT_NOT_CONVERTED),
    ],
)
def test_a_unit_the_mapping_lacks_or_we_do_not_convert_is_a_gap_and_no_fault(
    mapped: Mapped, ontology: Ontology, value: str, more: dict[str, Any], prop: str, gap: Gap
) -> None:
    (row,) = mapped({"v": [value]}, {"v": {"is": prop, **more}})
    assert (json.loads(row["evidence"]).get(Evidence.GAP), why(row), row["is_invalid"]) == (gap, None, False)
    if ontology.classes["site"].attributes[prop].unit is not None:  # kept out of a column of another unit
        with duckdb.connect() as con:
            con.register("s", pa.Table.from_pylist([row], STATEMENT_SCHEMA))
            con.register("r", rules(ontology))
            query = f"SELECT {stated('r')[1]} FROM s JOIN r USING (kind, property)"
            assert con.execute(query).fetchall() == [(None,)]


def test_a_names_row_that_names_no_property_is_refused(mapped: Mapped) -> None:
    rows = {"w": {"names": "v", "codes": "n"}, "v": {"by": "label"}}
    with pytest.raises(MappingError, match="no property"):
        mapped({"w": ["Depth"], "v": ["3"]}, rows, codes={"n": [("Depth", "nothing")]}, vocabulary={"n": "property"})


def test_a_word_with_two_terms_of_one_list_is_refused(mapped: Mapped) -> None:
    with pytest.raises(MappingError, match="two terms"):
        mapped(
            {"k": ["Hole"]},
            {"k": {"is": "kind", "by": "label", "codes": ["k", "j"]}},
            codes={"k": [("Hole", "SHAFT")], "j": [("Hole", "ADIT")]},
            vocabulary={"k": "kind_of", "j": "kind_of"},
        )


def test_a_block_put_before_others_changes_no_id(mapped: Mapped) -> None:
    note = {"record": RECORD, "columns": {"n": "note"}}
    name = {"record": RECORD, "columns": {"m": "name"}}
    was = mapped({"n": ["a"], "m": ["B"]}, {}, blocks=[note, name])
    now = mapped({"n": ["a"], "m": ["B"]}, {}, blocks=[name, note])
    assert {r["id"] for r in was} == {r["id"] for r in now}


def test_the_frozen_pipeline_reads_no_box_that_unify_added() -> None:
    assert country_bbox(CATALOG, "CZ") is None
    assert country_bbox(CATALOG, "AU") == (96.0, -55.0, 168.0, -8.0)


@pytest.mark.parametrize(
    ("angle", "bounds"),
    [("dip", (-90, 90)), ("plunge", (-90, 90)), ("dip_azimuth", (0, 360)), ("strike", (0, 360))],
)
def test_each_angle_has_its_own_bounds(angle: str, bounds: tuple[int, int]) -> None:
    said = load(CATALOG / "unify" / "minetl.yaml").classes["site"].attributes[angle]
    assert (said.minimum_value, said.maximum_value) == bounds


def test_the_properties_that_record_the_past_are_marked() -> None:
    ontology = load(CATALOG / "unify" / "minetl.yaml")
    past = {f"{k}.{n}" for k, h in ontology.classes.items() for n, p in h.attributes.items() if p.annotations.past}
    assert {"site.record_updated", "site.last_worked_year", "event.as_at_year"} <= past
    assert not {"event.period", "working.rehabilitation_year"} & past


@pytest.mark.parametrize(
    ("value", "unit", "prop", "number"),
    [("5000", "kg", "mass", 5.0), ("2", "km2", "area", 2e6), ("3", "har", "area", 3e4), ("7 ha", None, "area", 7e4)],
)
def test_a_unit_of_the_table_of_factors_is_converted(
    mapped: Mapped, value: str, unit: str | None, prop: str, number: float
) -> None:
    (row,) = mapped({"v": [value]}, {"v": {"is": prop} | ({"unit": unit} if unit else {})})
    assert (row["number"], row["is_invalid"]) == (number, False)


def test_two_blocks_of_one_query_and_record_may_not_state_a_column_as_one_property_twice() -> None:
    block = {"record": RECORD, "columns": {"n": "note"}}
    with pytest.raises(ValueError, match="said twice"):
        TableMapping.model_validate({"blocks": [block, block]})


def test_a_crs_that_differs_by_row_is_refused(mapped: Mapped) -> None:
    point = _wkb(shapely.Point(148.0, -23.5))
    columns = {"id": [1, 2], "g": pa.array([point, point], pa.binary()), "crs": ["EPSG:4326", "EPSG:5514"]}
    with pytest.raises(MappingError, match="CRS"):
        mapped(columns, {"g": "position"}, aside=["crs"])


def test_a_predicate_that_fails_on_a_publishers_word_stops_nothing(tmp_path: Path) -> None:
    file = tmp_path / "test.yaml"
    file.write_text(VOCABULARY.replace("applies: \"kind = 'SHAFT'\"", 'applies: "CAST(kind AS INTEGER) > 0"'))
    rows = Mapped(tmp_path, load(file))(
        {"k": ["Shaft"], "v": ["5"]},
        {"k": {"is": "kind", "by": "label", "codes": "kinds"}, "v": {"is": ["depth_m", "length_m"], "unit": "m"}},
        codes={"kinds": [("Shaft", "SHAFT")]},
        vocabulary={"kinds": "kind_of"},
    )
    (depth,) = [r for r in rows if r["property"] != "kind"]
    assert depth["property"] == "length_m"  # not true of the record, so the next that applies
