"""The golden facts and the mappings they are of: both load, every stored column is accounted for, and each fact names
a record and a column that are there. The facts against `map_table` wait for it (task 2.1c)."""

from __future__ import annotations

from pathlib import Path

import pytest

from minetl.unify.mapping import check_columns, load_mapping
from minetl.unify.model import load
from minetl.unify.select import open_table
from rebuild.unify.fixtures import CATALOG
from rebuild.unify.golden_facts import SOURCES, Fact, Same, facts_of, stored_of, write_stored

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
