"""The names, columns and record ids of the unify layer's tables (change `unify-layer`, task 2.0).

The first three tests are the scenarios of the change's `naming-and-contracts` delta, as far as a name can hold them:
that the mapping and the choice give these values is what tasks 2.1c and 2.7a prove.
"""

from __future__ import annotations

import json
from typing import Any
from urllib.parse import unquote

import pytest

from minetl.contracts import (
    COMMON_COLUMNS,
    ChangeOperation,
    ChangeState,
    MappingOrigin,
    Missing,
    Origin,
    UnifyTable,
    record_id,
    unify_id,
)
from minetl.contracts.keys import UNIFY_KEYS
from minetl.contracts.records import SCHEMA_FOLDER
from minetl.contracts.rows import row_faults
from minetl.runner import docs_json

pytestmark = pytest.mark.fast

# `statement` has no schema yet: the facet of that name that is published today has other columns (task 3.7 removes it)
TABLES = [t for t in UnifyTable if t is not UnifyTable.STATEMENT]
SITE = record_id("site", "au_qld_minocc", "36271")


def _columns(table: str) -> dict[str, Any]:
    return json.loads((SCHEMA_FOLDER / f"{table}.json").read_text())["properties"]


def _row(table: str, **own: Any) -> dict[str, Any]:
    """A whole row of a table: what is given, the columns every row has, and nothing else filled."""
    common = {
        "row_hash": "a" * 64,
        "origin": "curated",
        "producer": "unify",
        "producer_version": 1,
        "input_hash": "b" * 64,
    }
    row = dict.fromkeys(_columns(table)) | common | own
    if table in UNIFY_KEYS:
        row["id"] = unify_id(table, row)
    return row


def _faults(table: str, **own: Any) -> list[str]:
    row = _row(table, **own)
    return row_faults(table, list(row), [row])


def _cell(**changed: Any) -> list[str]:
    own = {"thing_id": SITE, "property": "depth_m", "confidence": 1.0, "said_count": 1, "value_count": 1}
    return _faults(UnifyTable.CELL, **own | changed)


def test_a_corrections_origin_is_curated() -> None:
    assert _cell(origin=Origin.CURATED.value) == []
    assert _cell(origin="corrected")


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


def test_a_computed_or_read_value_has_no_statement_or_column_mapping() -> None:
    assert _cell(said_count=0, statement_id=None, mapping_origin=None) == []


def test_each_of_several_shown_values_has_its_own_cell() -> None:
    one = _row(UnifyTable.CELL, thing_id=SITE, property="commodity", statement_id="s1")
    two = _row(UnifyTable.CELL, thing_id=SITE, property="commodity", statement_id="s2")
    assert one["id"] != two["id"]


def test_two_references_that_find_no_record_are_two_links() -> None:
    own = {"from_id": SITE, "relation": "about", "method": "stated", "confidence": 1.0, "used": False}
    assert _faults(UnifyTable.LINK, **own, reference="Lady Jane", link_level="field") == []
    assert _faults(UnifyTable.LINK, **own, link_level="county")
    one, two = (_row(UnifyTable.LINK, **own, reference=r) for r in ("Lady Jane", "Lady Jane North"))
    assert one["id"] != two["id"]


def test_a_member_row_is_the_records() -> None:
    record = record_id("site", "au_qld_minocc", "36272")
    assert _faults(UnifyTable.MEMBER, id=record, thing_id=SITE, method="place") == []


def test_a_mapping_row_holds_a_column_a_block_or_a_constant() -> None:
    column = {"subject_id": "s:t.c", "object_id": "depth_m", "block": 0, "order": 1, "pinned": True, "repeats": "u.d"}
    block = {"subject_id": "s:t", "block": 0, "kind": "site", "key_space": "s", "key": ["SITE_NO"], "lang": "en"}
    constant = {"subject_id": "s:t", "block": 0, "object_id": "event_type", "constant": "PRODUCTION"}
    for row in (column, block, constant):
        assert _faults(UnifyTable.MAPPING, **row) == []


def test_a_computed_property_names_its_inputs() -> None:
    assert {"from", "expression", "filled_share"} <= set(_columns(UnifyTable.PROPERTY))
    assert "filled_share" in _columns(UnifyTable.TERM)


def test_a_changes_operation_and_state_are_the_enumerations() -> None:
    columns = _columns(UnifyTable.CHANGE)
    assert columns["operation"]["enum"] == list(ChangeOperation)
    assert columns["state"]["enum"] == list(ChangeState)


@pytest.mark.parametrize("key", ["a:b", "a/b", "100%", "%2F", "a#b", "a?b", "No. 2 shaft", "Č\u3000金山", "a|b"])
def test_a_key_comes_back_from_its_record_id(key: str) -> None:
    found = record_id("site", "au_qld_minocc", key, "x").rsplit("/", 1)[1]
    assert [unquote(part) for part in found.split("|")] == [key, "x"]


def _nothing(_: object) -> list[docs_json.Row]:
    return []


def test_the_schema_of_a_table_that_is_not_built_is_not_published(monkeypatch: pytest.MonkeyPatch) -> None:
    unbuilt = {t.value for t in UnifyTable}
    assert not unbuilt & {r["name"] for r in docs_json.records()}
    for name in ("_datasets", "_facets", "_sources", "_connectors"):
        monkeypatch.setattr(docs_json, name, _nothing)
    published = docs_json.documents("drksci/minetl-facets", {})
    assert "schemas/manifest.json" in published
    assert not {f"schemas/{t}.json" for t in unbuilt} & set(published)
    monkeypatch.setattr(docs_json, "BUILT", frozenset({UnifyTable.LINK}))
    assert "schemas/link.json" in docs_json.documents("drksci/minetl-facets", {})
    assert "link" in {r["name"] for r in docs_json.records()}


def test_a_column_that_says_two_parts_of_one_property_has_two_mapping_rows():
    row = {
        "subject_id": "au_qld_minocc/sites/DEPTH",
        "block": 0,
        "predicate_id": "skos:exactMatch",
        "object_id": "depth",
    }
    ids = {unify_id(UnifyTable.MAPPING, row | own) for own in ({}, {"part": "from"}, {"part": "to"}, {"of": "SHAFT"})}
    assert len(ids) == 4
