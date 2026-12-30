"""The golden facts and the mappings they are of: both load, every stored column is accounted for, and each fact names
a record and a column that are there; and each fact gives exactly one statement of `map_table`."""

# (pyarrow, pyproj and shapely ship partial types)
# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportMissingTypeStubs=false

from __future__ import annotations

import json
from pathlib import Path
from typing import Any
from urllib.parse import unquote

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
import shapely
from pyproj import Transformer

from minetl.contracts.keys import record_id
from minetl.contracts.metadata import META_CRS, META_FETCHED
from minetl.contracts.statement import Evidence
from minetl.engine.stamp import content_hash, row_hashes
from minetl.unify.map import map_table
from minetl.unify.mapping import check_columns, load_mapping
from minetl.unify.model import load
from minetl.unify.select import open_table
from minetl.unify.steps import MAP
from rebuild.unify.fixtures import CATALOG
from rebuild.unify.golden_facts import SOURCES, Fact, Same, Value, facts_of, stored_of, write_stored

pytestmark = pytest.mark.fast


@pytest.mark.parametrize("source", SOURCES)
def test_the_mapping_accounts_for_every_stored_column(source: str, tmp_path: Path) -> None:
    table = load_mapping(CATALOG, source).tables["data"]
    stored = stored_of(source)
    files = [write_stored(stored, tmp_path / "part.parquet")]
    with open_table(files) as con:
        check_columns(con, table, load_mapping(CATALOG, source).queries, files)


@pytest.mark.parametrize("source", SOURCES)
def test_the_mapping_names_what_the_vocabulary_names(source: str) -> None:
    ontology = load(CATALOG / "unify" / "minetl.yaml")
    for block in load_mapping(CATALOG, source).tables["data"].blocks:
        properties = ontology.classes[block.record.kind].attributes
        said = [name for row in block.columns.values() for name in row.is_]
        assert not [name for name in said if name not in properties]


@pytest.mark.parametrize("source", SOURCES)
def test_each_fact_cites_a_row_and_a_column_that_are_there(source: str) -> None:
    facts = [f for f in facts_of(source) if isinstance(f, Fact)]
    mapping = load_mapping(CATALOG, source).tables["data"]
    stored = stored_of(source)
    assert 15 <= len(facts) <= 25
    key = mapping.blocks[0].record
    records = {f"{key.key_space}/{row[key.key[0]]}" for row in stored.rows}
    assert not [f for f in facts if f.record not in records]
    assert not [f for f in facts if f.column not in stored.columns]
    assert not [f for f in facts if isinstance(mapping.aside, dict) and f.column in mapping.aside]


@pytest.mark.parametrize("source", SOURCES)
def test_each_pair_names_two_stored_columns_and_each_source_has_one_of_each(source: str) -> None:
    pairs = [f for f in facts_of(source) if not isinstance(f, Fact)]
    assert {type(p).__name__ for p in pairs} == {"Same", "Different"}
    for pair in pairs:
        for said in pair.same if isinstance(pair, Same) else pair.different:
            of, column = said.split(".", 1)
            assert column in stored_of(of).columns


CRS = {"au_qld_minocc": "EPSG:4283", "cz_cgs_dulni_dila": "EPSG:5514"}  # as each catalogue entry says


@pytest.fixture(scope="module", params=SOURCES)
def mapped(request: pytest.FixtureRequest, tmp_path_factory: pytest.TempPathFactory) -> tuple[str, list[Any]]:
    source = str(request.param)
    return source, _mapped(source, tmp_path_factory.mktemp(source) / "part.parquet").to_pylist()


def _mapped(source: str, file: Path) -> pa.Table:
    path = write_stored(stored_of(source), file)
    meta = {META_FETCHED: "2026-12-22T00:00:00+00:00", META_CRS: CRS[source]}
    pq.write_table(pq.read_table(path).replace_schema_metadata(meta), path)
    return map_table(
        [path],
        catalog=CATALOG,
        mapping=load_mapping(CATALOG, source),
        table="data",
        ontology=load(CATALOG / "unify" / "minetl.yaml"),
        licence="CC-BY-4.0",
    )


def _is(row: dict[str, Any], value: Value, crs: str) -> bool:
    """Whether a statement holds the value of a fact, in the value's own form."""
    if value.number is not None:
        measured = value.measures is None or row["property"].startswith(value.measures)
        return (row["number"], row["unit"]) == (value.number, value.unit) and measured
    if value.text is not None:
        return row["text"] == value.text
    if value.date is not None:
        return row["starts"] == row["ends"] == value.date.isoformat()
    if value.year is not None:
        return row["starts"] is not None and row["starts"][:4] == str(value.year)
    if value.ref is not None:
        return row["ref_id"] is not None and unquote(row["ref_id"].rsplit("/", 1)[1]) == value.ref
    if value.word is not None:
        if value.term is not None:
            return (row["said"], row["term"]) == (value.word, value.term)
        own = row["term"] is not None and row["term"].endswith(f":{value.word}")
        return row["said"] == value.word and (own or row["text"] == value.word)
    if row["geometry_wkb"] is None:
        return False
    at = shapely.from_wkb(row["geometry_wkb"])
    if value.lat is not None:
        return (at.y, at.x) == pytest.approx((value.lat, value.lon), abs=1e-5) and row["accuracy_m"] == value.accuracy_m
    x, y = Transformer.from_crs("EPSG:4326", value.crs, always_xy=True).transform(at.x, at.y)
    return crs == value.crs and (x, y) == pytest.approx((value.x, value.y), abs=1.0)


def test_each_fact_gives_exactly_one_statement(mapped: tuple[str, list[Any]]) -> None:
    source, statements = mapped
    record = load_mapping(CATALOG, source).tables["data"].blocks[0].record
    wrong: list[str] = []
    for fact in facts_of(source):
        if not isinstance(fact, Fact) or (fact.value is not None and fact.value.by_reader):
            continue  # a reader states it, not the mapping
        of = record_id(record.kind, record.key_space, fact.record.split("/", 1)[1])
        found = [
            r for r in statements if r["record_id"] == of and fact.column in json.loads(r["evidence"])[Evidence.COLUMNS]
        ]
        if fact.value is None:
            if found:
                wrong.append(f"{fact.record} {fact.column}: states {len(found)}")
            continue
        holding = [r for r in found if _is(r, fact.value, CRS[source])]
        if len(holding) != 1 or holding[0]["is_invalid"]:
            wrong.append(f"{fact.record} {fact.column} ({fact.says}): {len(holding)} of {len(found)}")
    assert not wrong


# the rows that the golden tables give under this version of the mapping code
PINNED = (1, "22f54bd5e0640c902038c1cccfa86f6626070185559bb32d8b37e7b0d3b6e07f")


def test_other_rows_of_the_golden_tables_need_a_new_version_of_the_mapping_code(tmp_path: Path) -> None:
    hashes: list[str] = []
    for source in SOURCES:
        found = _mapped(source, tmp_path / f"{source}.parquet")
        hashes += row_hashes(found)
    assert (MAP.version, content_hash(hashes)) == PINNED, (
        "the golden tables give other rows: raise `MAP.version` in `unify/steps.py`, or no stored table is mapped"
        " again, and pin both here (after a change of a mapping or of the vocabulary alone, pin the hash)"
    )
