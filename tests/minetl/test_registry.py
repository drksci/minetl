"""The registry: one record per occurrence number, the outranking value shown, every disagreement kept."""

# pyright: basic
from __future__ import annotations

from typing import Any

import pyarrow as pa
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

from minetl.core.keys import site_id
from minetl.registry.sites import RegisterSource, build_registry
from minetl.sources.crosswalk import Vocabularies
from minetl.sources.harmonise import harmonise_database, harmonise_service

VOCABS = Vocabularies(CATALOG)
REGISTER = [
    RegisterSource("au_qld_minocc", "data", 20, "service"),
    RegisterSource("au_qld_minocc_db", "Location", 22, "database"),
]


def both(service: list[dict[str, Any]], location: list[dict[str, Any]], **others: list[dict[str, Any]]) -> pa.Table:
    s = harmonise_service(
        service_table(service),
        service_mapping(),
        source_id="au_qld_minocc",
        native_id="site_no",
        retrieved_at=RETRIEVED,
        vocabs=VOCABS,
    )
    mapping = database_mapping()
    d = harmonise_database(
        database_tables(mapping, location, **others),
        mapping,
        source_id="au_qld_minocc_db",
        retrieved_at=RETRIEVED,
        vocabs=VOCABS,
    )
    return pa.concat_tables([s.statements, d.statements])


def row(table: pa.Table, key: str) -> dict[str, Any]:
    return next(r for r in table.to_pylist() if r["site_key"] == key)


def test_one_record_per_site_joined_on_the_occurrence_number() -> None:
    st = both([service_row(36271), service_row(5)], [location_row("036271"), location_row("9")])
    reg = build_registry(st, REGISTER)
    assert sorted(map(str, reg.sites["site_key"].to_pylist())) == ["36271", "5", "9"]
    assert reg.summary["in_both"] == 1 and reg.summary["only_in"] == {"au_qld_minocc": 1, "au_qld_minocc_db": 1}
    both_site = row(reg.sites, "36271")
    assert both_site["in_service"] and both_site["in_database"]
    assert both_site["sources"] == ["au_qld_minocc", "au_qld_minocc_db"]
    assert both_site["site_id"] == site_id("au_qld_minocc:36271")


def test_database_only_site_is_present_and_anchored_on_the_database() -> None:
    reg = build_registry(both([service_row(1)], [location_row(1), location_row(2)]), REGISTER)
    only = row(reg.sites, "2")
    assert (only["in_service"], only["in_database"], only["anchor_uid"]) == (False, True, "au_qld_minocc_db:2")
    assert only["site_id"] == site_id("au_qld_minocc_db:2")
    assert only["name__source_id"] == "au_qld_minocc_db"
    aliases = {(a["alias_id"], a["alias_kind"]): a["site_id"] for a in reg.aliases.to_pylist()}
    assert (
        aliases[("au_qld_minocc:2", "future")] == only["site_id"]
    )  # the id the site would have if the service listed it


def test_disagreement_is_kept_as_two_statements_and_the_service_outranks_in_the_view() -> None:
    st = both(
        [service_row(1, occur_name="OLD NAME", mine_status="ABANDONED MINE")],
        [location_row(1, **{"Mine Name": "NEW NAME", "Mine Status": "OPERATING MINE"})],
    )
    reg = build_registry(st, REGISTER)
    site = row(reg.sites, "1")
    assert (site["name"], site["name__source_id"], site["name__n_values"]) == ("OLD NAME", "au_qld_minocc", 2)
    assert (site["status"], site["status__source_id"]) == ("ABANDONED", "au_qld_minocc")
    conflicts = {c["attribute"]: c for c in reg.conflicts.to_pylist()}
    assert set(conflicts) == {"name", "status"}
    assert sorted(conflicts["name"]["values"]) == ["NEW NAME", "OLD NAME"]
    assert conflicts["name"]["cross_source"] and conflicts["name"]["sources"] == ["au_qld_minocc", "au_qld_minocc_db"]
    assert site["conflict_attributes"] == ["name", "status"] and site["n_conflicts"] == 2
    ids = set(st["statement_id"].to_pylist())
    assert set(conflicts["name"]["statement_ids"]) <= ids and len(conflicts["name"]["statement_ids"]) == 2
    names = [r for r in st.to_pylist() if r["attribute"] == "name"]
    assert sorted(r["v_text"] for r in names) == ["NEW NAME", "OLD NAME"]  # nothing overwritten in the statements


def test_agreement_is_not_a_conflict_and_case_and_spacing_do_not_count() -> None:
    st = both([service_row(1, occur_name="Mine  One")], [location_row(1, **{"Mine Name": "MINE ONE"})])
    reg = build_registry(st, REGISTER)
    assert "name" not in set(reg.conflicts["attribute"].to_pylist())


def test_positions_within_ten_metres_agree_and_further_apart_conflict() -> None:
    near = both([service_row(1)], [location_row(1, LAT94=-17.10003)])  # about 3 m
    far = both([service_row(1)], [location_row(1, LAT94=-17.1005)])  # about 55 m
    assert "position" not in set(build_registry(near, REGISTER).conflicts["attribute"].to_pylist())
    reg = build_registry(far, REGISTER)
    assert "position" in set(reg.conflicts["attribute"].to_pylist())
    assert row(reg.sites, "1")["lat"] == -17.1  # the service's


def test_value_only_the_database_has_still_shows_with_its_source() -> None:
    st = both([service_row(1)], [location_row(1, LOCALITY="4 KM NORTH OF IRVINEBANK")])
    site = row(build_registry(st, REGISTER).sites, "1")
    assert (site["locality"], site["locality__source_id"], site["locality__confidence"]) == (
        "4 KM NORTH OF IRVINEBANK",
        "au_qld_minocc_db",
        1.0,
    )


def test_commodities_are_the_union_of_both_distributions() -> None:
    st = both([service_row(1, all_commodities="Sn(vs)")], [location_row(1, **{"All Commodities": "SN AU"})])
    assert row(build_registry(st, REGISTER).sites, "1")["commodity_codes"] == ["AU", "SN"]


def test_counts_of_documents_and_narratives() -> None:
    st = both(
        [service_row(1)],
        [location_row(1)],
        Biblio=[
            {"SITE_NO": 1, "REFERENCE": "BR 1"},
            {"SITE_NO": 1, "REFERENCE": "BR 1"},
            {"SITE_NO": 1, "REFERENCE": "BR 2"},
        ],
        Company_reports=[{"SITE_NO": 1, "REFERENCE": "CR 5", "CR number": 5.0}],
        Text=[{"SITE_NO": 1, "Type of Text": "MINERAL OCCURRENCE REMARKS", "TEXT": "a"}],
    )
    site = row(build_registry(st, REGISTER).sites, "1")
    assert (site["n_documents"], site["n_narratives"]) == (3, 1)  # BR 1, BR 2, CR 5: a document cited twice counts once


def test_the_view_has_no_legacy_flag() -> None:
    reg = build_registry(both([service_row(1)], [location_row(1)]), REGISTER)
    assert not [n for n in reg.sites.column_names if "legacy" in n]


def test_site_that_moves_from_database_to_service_keeps_its_old_id_as_an_alias() -> None:
    first = build_registry(both([], [location_row(2)]), REGISTER)
    old_id = site_id("au_qld_minocc_db:2")
    assert first.sites["site_id"].to_pylist() == [old_id]
    second = build_registry(
        both([service_row(2)], [location_row(2)]), REGISTER, previous_sites=first.sites, previous_aliases=first.aliases
    )
    new_id = site_id("au_qld_minocc:2")
    assert second.sites["site_id"].to_pylist() == [new_id] and new_id != old_id
    retired = [a for a in second.aliases.to_pylist() if a["alias_kind"] == "retired"]
    assert [(a["alias_id"], a["site_id"]) for a in retired] == [(old_id, new_id)]
    assert second.retired_unaliased == []
    third = build_registry(
        both([service_row(2)], [location_row(2)]),
        REGISTER,
        previous_sites=second.sites,
        previous_aliases=second.aliases,
    )
    assert [(a["alias_id"], a["site_id"]) for a in third.aliases.to_pylist() if a["alias_kind"] == "retired"] == [
        (old_id, new_id)
    ]


def test_a_site_that_vanishes_is_an_unaliased_retirement() -> None:
    first = build_registry(both([service_row(1), service_row(2)], [location_row(1)]), REGISTER)
    second = build_registry(
        both([service_row(1)], [location_row(1)]), REGISTER, previous_sites=first.sites, previous_aliases=first.aliases
    )
    assert second.retired_unaliased == [site_id("au_qld_minocc:2")]


def test_output_is_deterministic() -> None:
    st = both([service_row(n) for n in (3, 1, 2)], [location_row(n, **{"Mine Name": "X"}) for n in (2, 3, 1)])
    a, b = build_registry(st, REGISTER), build_registry(st, REGISTER)
    assert a.sites.equals(b.sites) and a.conflicts.equals(b.conflicts) and a.aliases.equals(b.aliases)
