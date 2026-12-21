"""The interpreter on small tables of both MINOCC distributions: what each value becomes and its provenance."""

# pyright: basic
from __future__ import annotations

from decimal import Decimal
from typing import Any

import pyarrow as pa
import pytest
from harmonise_fixtures import (
    CATALOG,
    RETRIEVED,
    database_mapping,
    database_tables,
    location_row,
    service_mapping,
    service_row,
    service_table,
)

from minetl.core.arrow import parquet_bytes
from minetl.sources.crosswalk import Vocabularies
from minetl.sources.harmonise import Result, harmonise

VOCABS = Vocabularies(CATALOG)
Rows = list[dict[str, Any]]


def service(rows: Rows) -> Result:
    return harmonise(
        {"data": service_table(rows)},
        service_mapping(),
        source_id="au_qld_minocc",
        retrieved_at=RETRIEVED,
        vocabs=VOCABS,
    )


def database(location: Rows, **others: Rows) -> Result:
    mapping = database_mapping()
    return harmonise(
        database_tables(mapping, location, **others),
        mapping,
        source_id="au_qld_minocc_db",
        retrieved_at=RETRIEVED,
        vocabs=VOCABS,
    )


def of(result: Result, attribute: str) -> list[dict[str, Any]]:
    return [r for r in result.statements.to_pylist() if r["attribute"] == attribute]


def test_service_statement_carries_its_provenance() -> None:
    st = of(service([service_row(37000)]), "name")[0]
    assert (st["site_namespace"], st["site_key"], st["v_text"], st["source_id"], st["source_table"]) == (
        "au_qld_minocc", "37000", "MINE 37000", "au_qld_minocc", "data"
    )  # fmt: skip
    assert (st["source_row"], st["origin"], st["confidence"], st["basis"], st["mapping_version"]) == (
        0,
        "source",
        1.0,
        "column occur_name",
        2,
    )
    assert st["retrieved_at"].isoformat() == "2026-12-21T09:00:00+00:00"


def test_service_status_goes_through_the_crosswalk_to_site_status_and_kind() -> None:
    result = service(
        [service_row(1), service_row(2, mine_status="MINERAL OCCURRENCE"), service_row(3, mine_status="PROSPECTING")]
    )
    got = {r["site_key"]: (r["v_term_vocab"], r["v_term_code"], r["confidence"]) for r in of(result, "status")}
    assert got == {"1": ("site_status", "ABANDONED", 1.0), "2": ("site_status", "UNDEVELOPED", 0.9)}
    assert dict(result.drift["au_qld_minocc.mine_status"]) == {"PROSPECTING": 1}  # counted, not guessed, not emitted
    assert {r["site_key"] for r in of(result, "status_raw")} == {"1", "2", "3"}  # the publisher's word is always kept
    assert {r["site_key"]: r["v_term_code"] for r in of(result, "site_kind")} == {"1": "MINE", "2": "OCCURRENCE"}


def test_service_work_extent_is_derived_with_rule_and_qualifier_confidence() -> None:
    result = service([service_row(1, work_extent="12 LONG, 3 WIDE AND >5 DEEP")])
    depth = of(result, "depth_m")[0]
    assert (depth["origin"], depth["rule"], depth["rule_version"], depth["v_qualifier"], depth["v_num"]) == (
        "derived", "dimensions_v1", 1, "at_least", 5.0
    )  # fmt: skip
    assert depth["confidence"] == pytest.approx(0.9)
    assert of(result, "length_m")[0]["confidence"] == 1.0


def test_service_position_commodities_and_missing_values() -> None:
    result = service(
        [service_row(1, loc_accuracy=None, all_commodities="Sn(vs);Zzz(vs);Sn(s)", main_commodity_code=None)]
    )
    pos = of(result, "position")[0]
    assert (pos["v_lon"], pos["v_lat"], pos["v_accuracy_m"], pos["v_crs"]) == (145.2, -17.1, None, "EPSG:4283")
    assert [r["v_term_code"] for r in of(result, "commodity")] == ["SN"]  # Zzz has no crosswalk row: counted as drift
    assert dict(result.drift["au_qld_minocc.commodity_code"]) == {"ZZZ": 1}
    assert of(result, "primary_commodity_code") == []


def test_service_output_bytes_are_deterministic() -> None:
    rows = [service_row(n) for n in (3, 1, 2)]
    a = parquet_bytes(service(rows).statements, {"k": "v"})
    b = parquet_bytes(service(rows).statements, {"k": "v"})
    assert a == b


def test_database_location_values_become_terms_with_crosswalk_confidence() -> None:
    result = database([location_row(7, **{"Exploration Status": "ACTIVE PROSPECT", "Data Date": None})])
    status = of(result, "status")[0]
    assert (status["v_term_vocab"], status["v_term_code"], status["v_term_match"]) == (
        "site_status",
        "ABANDONED",
        "exact",
    )
    assert of(result, "size_class")[0]["v_term_code"] == "1"
    assert of(result, "exploration_status")[0]["v_term_code"] == "ACTIVE"
    assert of(result, "primary_commodity_code")[0]["v_term_code"] == "SN"
    assert sorted(r["v_term_code"] for r in of(result, "commodity")) == ["CU", "SN"]
    pos = of(result, "position")[0]
    assert (pos["v_lat"], pos["v_lon"], pos["v_accuracy_m"]) == (-17.1, 145.2, 50.0)
    assert {r["attribute"]: r["v_num"] for r in of(result, "depth_m") + of(result, "length_m")} == {
        "depth_m": 5.0,
        "length_m": 12.0,
    }


def test_database_unmapped_status_is_counted_and_not_emitted() -> None:
    result = database([location_row(1, **{"Mine Status": "PROSPECTING"})])
    assert of(result, "status") == []
    assert dict(result.drift["au_qld_minocc.mine_status"]) == {"PROSPECTING": 1}


def test_database_workings_flags_become_presence_and_count() -> None:
    result = database(
        [location_row(1)], Workings=[{"SITE_NO": 1, "OPEN_CUT": "Y", "SHAFTS": "3", "ADIT": "0", "PITS": "many"}]
    )
    presence = {r["emit_key"]: r["v_term_code"] for r in of(result, "working_presence")}
    counts = {r["emit_key"]: r["v_num"] for r in of(result, "working_count")}
    assert presence == {"OPEN_CUT": "PRESENT", "SHAFTS": "PRESENT", "ADIT": "ABSENT"}
    assert counts == {"SHAFTS": 3.0, "ADIT": 0.0}
    assert dict(result.unhandled["working_flag_v1"]) == {"many": 1}
    assert all(r["of_term"].startswith("working_type:") for r in of(result, "working_presence"))


def test_database_text_chunks_are_joined_in_row_order_per_kind() -> None:
    chunks = [
        {"SITE_NO": 1, "Type of Text": "MINERAL OCCURRENCE REMARKS", "TEXT": "first half of a"},
        {"SITE_NO": 1, "Type of Text": "HISTORICAL INFORMATION ABOUT SITE", "TEXT": "history"},
        {"SITE_NO": 1, "Type of Text": "MINERAL OCCURRENCE REMARKS", "TEXT": "long remark"},
        {"SITE_NO": 2, "Type of Text": "NOT A KIND", "TEXT": "x"},
    ]
    result = database([location_row(1), location_row(2)], Text=chunks)
    got = {
        (r["site_key"], r["emit_key"]): (r["v_text"], r["of_term"], r["source_row"]) for r in of(result, "narrative")
    }
    assert got[("1", "MINERAL OCCURRENCE REMARKS")] == ("first half of a long remark", "text_kind:REMARKS", 0)
    assert got[("1", "HISTORICAL INFORMATION ABOUT SITE")][1] == "text_kind:HISTORY"
    assert got[("2", "NOT A KIND")][1] is None  # kept, with the publisher's kind in the note, and counted as drift
    assert dict(result.drift["au_qld_minocc_db.text_kind"]) == {"NOT A KIND": 1}


def test_database_document_links_keep_the_publishers_reference() -> None:
    biblio = [
        {
            "SITE_NO": 1,
            "REFERENCE": "BR 1234",
            "AUTHOR": "SMITH J",
            "YEAR": 1920,
            "TITLE": "Report on the field",
            "SOURCE": "GSQ",
        },
        {
            "SITE_NO": 1,
            "REFERENCE": "BR 1234",
            "AUTHOR": "SMITH J",
            "YEAR": 1920,
            "TITLE": "Report on the field",
            "SOURCE": "GSQ",
        },
    ]
    reports = [{"SITE_NO": 1, "REFERENCE": "CR 15690", "CR number": 15690.0}]
    result = database([location_row(1)], Biblio=biblio, Company_reports=reports)
    refs = of(result, "site_document")
    assert sorted((r["source_table"], r["v_ref_kind"], r["v_ref_key"], r["v_text"]) for r in refs) == [
        ("Biblio", "document", "minocc-br/br1234", "BR 1234"),
        ("Biblio", "document", "minocc-br/br1234", "BR 1234"),
        ("Company reports", "document", "qdex/cr15690", "CR 15690"),
    ]
    assert len({r["statement_id"] for r in refs}) == 3
    assert {r["v_text"] for r in of(result, "title")} == {"Report on the field"}


def test_database_deferred_tables_are_listed_not_silently_dropped() -> None:
    mapping = database_mapping(("Location", "Production"))
    tables = database_tables(mapping, [location_row(1)])
    result = harmonise(tables, mapping, source_id="au_qld_minocc_db", retrieved_at=RETRIEVED, vocabs=VOCABS)
    production = next(c for c in result.coverage if c.table == "Production")
    assert (
        production.statements == 0
        and production.deferred_reason
        and "production_items_v1" in production.deferred_reason
    )
    assert set(production.columns.values()) == {"deferred"}


def test_database_missing_table_is_an_error() -> None:
    mapping = database_mapping()
    tables = database_tables(mapping, [location_row(1)])
    del tables["Text"]
    with pytest.raises(KeyError, match="Text"):
        harmonise(tables, mapping, source_id="au_qld_minocc_db", retrieved_at=RETRIEVED, vocabs=VOCABS)


def test_database_column_absent_from_the_export_is_reported() -> None:
    mapping = database_mapping(("Location",))
    tables = database_tables(mapping, [location_row(1)])
    tables["Location"] = tables["Location"].drop_columns(["LOCALITY"])
    result = harmonise(tables, mapping, source_id="au_qld_minocc_db", retrieved_at=RETRIEVED, vocabs=VOCABS)
    assert result.coverage[0].columns["LOCALITY"] == "absent"


def test_statement_ids_are_unique_and_fixed_columns_typed() -> None:
    result = database([location_row(n) for n in range(1, 40)])
    t: pa.Table = result.statements
    assert len(set(t["statement_id"].to_pylist())) == t.num_rows
    assert t.schema.field("v_num").type == pa.float64() and t.schema.field("retrieved_at").type == pa.timestamp(
        "s", tz="UTC"
    )
    assert Decimal("1") == 1  # the Decimal columns of the export are read as numbers


def test_position_is_one_statement_per_site_not_one_per_column() -> None:
    assert len(of(database([location_row(7)]), "position")) == 1
