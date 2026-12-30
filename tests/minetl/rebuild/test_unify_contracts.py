"""The names, columns and record ids of the unify layer's tables (change `unify-layer`, task 2.0).

The first three tests are the scenarios of the change's `naming-and-contracts` delta, as far as a name can hold them:
that the mapping and the choice give these values is what tasks 2.1c and 2.7a prove.
"""

from __future__ import annotations

import json
from typing import Any

import pytest

from minetl.contracts import COMMON_COLUMNS, MappingOrigin, Missing, Origin, UnifyTable, record_id
from minetl.contracts.records import SCHEMA_FOLDER
from minetl.contracts.rows import row_faults

pytestmark = pytest.mark.fast

# `statement` has no schema yet: the facet of that name that is published today has other columns (task 3.7 removes it)
TABLES = [t for t in UnifyTable if t is not UnifyTable.STATEMENT]
SITE = record_id("site", "au_qld_minocc", "36271")


def _columns(table: str) -> dict[str, Any]:
    return json.loads((SCHEMA_FOLDER / f"{table}.json").read_text())["properties"]


def _cell(**changed: Any) -> dict[str, Any]:
    return {
        "id": SITE,
        "property": "depth_m",
        "of": None,
        "statement_id": "s",
        "origin": Origin.CURATED.value,
        "mapping_origin": MappingOrigin.CURATED.value,
        "confidence": 1.0,
        "said_count": 1,
        "value_count": 1,
        "row_hash": "a" * 64,
        "source": None,
        "licence": None,
        "producer": "choose",
        "producer_version": 1,
        "input_hash": "b" * 64,
    } | changed


def test_a_corrections_origin_is_curated() -> None:
    row = _cell()
    assert row_faults(UnifyTable.CELL, list(row), [row]) == []
    assert row_faults(UnifyTable.CELL, list(row), [_cell(origin="corrected")])


def test_unknown_is_a_reason_of_its_own() -> None:
    assert Missing("unknown") is Missing.UNKNOWN


def test_not_applicable_is_a_reason_of_its_own() -> None:
    assert Missing("not_applicable") is Missing.NOT_APPLICABLE


@pytest.mark.parametrize("table", TABLES)
def test_a_table_has_the_columns_of_every_facet_row(table: UnifyTable) -> None:
    assert set(COMMON_COLUMNS) <= set(_columns(table))


@pytest.mark.parametrize("table", TABLES)
def test_a_tables_origins_are_the_enumerations(table: UnifyTable) -> None:
    columns = _columns(table)
    # `change` and `mapping` say who gave a meaning; every other table, who said a value
    meanings = table in (UnifyTable.CHANGE, UnifyTable.MAPPING)
    assert columns["origin"]["enum"] == list(MappingOrigin if meanings else Origin)
    if "mapping_origin" in columns:
        assert columns["mapping_origin"]["enum"] == list(MappingOrigin)


def test_two_records_never_share_an_id() -> None:
    assert record_id("working", "a/b", "c") != record_id("working", "a", "b/c")
    assert record_id("event", "a", "1|2") != record_id("event", "a", "1", "2")
    assert record_id("site", "a", "%2F") != record_id("site", "a", "/")
