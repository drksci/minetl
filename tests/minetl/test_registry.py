"""The registry: which records are one site and why, the outranking value shown, every disagreement kept."""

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
from minetl.registry.sites import MatchRule, RegisterSource, build_registry, name_key
from minetl.sources.crosswalk import Vocabularies
from minetl.sources.harmonise import harmonise

VOCABS = Vocabularies(CATALOG)
REGISTER = [
    RegisterSource("au_qld_minocc", 20, ("data",), ("au_qld_minocc",)),
    RegisterSource("au_qld_minocc_db", 22, ("Location",), ("au_qld_minocc",)),
]


def both(service: list[dict[str, Any]], location: list[dict[str, Any]], **others: list[dict[str, Any]]) -> pa.Table:
    s = harmonise(
        {"data": service_table(service)},
        service_mapping(),
        source_id="au_qld_minocc",
        retrieved_at=RETRIEVED,
        vocabs=VOCABS,
    )
    mapping = database_mapping()
    d = harmonise(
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
    assert reg.summary["records_by_source"] == {"au_qld_minocc": 2, "au_qld_minocc_db": 2}
    both_site = row(reg.sites, "36271")
    assert both_site["sources"] == ["au_qld_minocc", "au_qld_minocc_db"] and both_site["n_members"] == 2
    assert both_site["site_id"] == site_id("au_qld_minocc:36271")
    members = [m for m in reg.members.to_pylist() if m["site_id"] == both_site["site_id"]]
    assert sorted((m["record_uid"], m["basis"]) for m in members) == [
        ("au_qld_minocc:36271", "anchor"),
        ("au_qld_minocc_db:36271", "key"),
    ]


def test_database_only_site_is_present_and_anchored_on_the_database() -> None:
    reg = build_registry(both([service_row(1)], [location_row(1), location_row(2)]), REGISTER)
    only = row(reg.sites, "2")
    assert (only["sources"], only["anchor_uid"]) == (["au_qld_minocc_db"], "au_qld_minocc_db:2")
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


# -- identity across sources: declared keys and the position-and-name rule


def statements(*rows: tuple[str, str, str, str, dict[str, Any]]) -> pa.Table:
    """(source, table, namespace, key, values): one record with its name, position and any `same_as`."""
    from minetl.sources.statements import StatementBuilder

    out = []
    for source, table, ns, key, v in rows:
        b = StatementBuilder(source, 1, RETRIEVED)
        common = {"site_namespace": ns, "site_key": key, "table": table, "row": 0}
        b.emit(**common, column="name", attribute="name", value_type="text", text=v["name"])
        if "at" in v:
            lon, lat = v["at"]
            b.emit(**common, column="pos", attribute="position", value_type="position", lon=lon, lat=lat)
        for other in v.get("same_as", ()):
            b.emit(**common, column="uri", attribute="same_as", value_type="ref", ref_kind="site", ref_key=other)
        out.append(b.table())
    return pa.concat_tables(out)


STATE = RegisterSource("st", 40, ("t",), ("st",))
STATE_OCC = RegisterSource("st_occ", 41, ("t",), ("st_occ_no",))
NATIONAL = RegisterSource("nat", 90, ("t",), ("nat",), match=MatchRule(within_m=1000.0, copied_within_m=10.0))


def site_of(reg, record: str) -> str:
    return next(m["site_id"] for m in reg.members.to_pylist() if m["record_uid"] == record)


def test_records_that_state_the_same_key_are_one_site_with_the_basis_recorded() -> None:
    st = statements(
        ("st", "t", "st", "1", {"name": "Big Mine", "same_as": ["st_occ_no:7"]}),
        ("st_occ", "t", "st_occ_no", "7", {"name": "BIG MINE DEPOSIT"}),
        ("st_occ", "t", "st_occ_no", "8", {"name": "Other"}),
    )
    reg = build_registry(st, [STATE, STATE_OCC])
    assert reg.sites.num_rows == 2
    assert site_of(reg, "st:1") == site_of(reg, "st_occ:7") == site_id("st:1")
    joined = next(m for m in reg.members.to_pylist() if m["record_uid"] == "st_occ:7")
    assert (joined["basis"], joined["linked_to"]) == ("same_as", "st:1")
    assert joined["evidence"] in set(st["statement_id"].to_pylist())


def test_a_compiled_record_joins_the_nearest_site_of_the_same_name_and_never_bridges_two() -> None:
    st = statements(
        ("st", "t", "st", "1", {"name": "Mount Morgan Mine", "at": (150.0, -23.0)}),
        ("st", "t", "st", "2", {"name": "Mt Morgan", "at": (150.003, -23.0)}),  # about 300 m east
        ("nat", "t", "nat", "50", {"name": "MT MORGAN", "at": (150.001, -23.0)}),  # 100 m from 1, 200 m from 2
        ("nat", "t", "nat", "51", {"name": "Lonely", "at": (151.0, -23.0)}),
        ("nat", "t", "nat", "52", {"name": "Unnamed", "at": (150.00005, -23.0)}),  # 5 m from 1: a copied position
    )
    reg = build_registry(st, [STATE, NATIONAL])
    assert site_of(reg, "nat:50") == site_of(reg, "st:1") != site_of(reg, "st:2")  # the nearest; 1 and 2 stay apart
    assert site_of(reg, "nat:51") == site_id("nat:51")  # nothing near: a site of its own
    assert site_of(reg, "nat:52") == site_of(reg, "st:1")
    basis = {m["record_uid"]: (m["basis"], m["distance_m"]) for m in reg.members.to_pylist()}
    assert basis["nat:50"][0] == "position_name" and 90 < basis["nat:50"][1] < 110
    assert basis["nat:52"][0] == "position" and basis["nat:52"][1] < 10
    assert reg.summary["attached"] == {"position": 1, "position_name": 1, "standalone": 1}


def test_a_compiled_source_never_moves_the_anchor() -> None:
    early = RegisterSource("nat", 5, ("t",), ("nat",), match=MatchRule(within_m=1000.0))
    st = statements(
        ("st", "t", "st", "1", {"name": "Hill End", "at": (149.4, -33.0)}),
        ("nat", "t", "nat", "9", {"name": "Hill End", "at": (149.4, -33.0)}),
    )
    reg = build_registry(st, [STATE, early])
    assert reg.sites["anchor_uid"].to_pylist() == ["st:1"]


def test_names_compare_without_noise_words_and_unnamed_is_no_name() -> None:
    assert name_key("Mount Morgan Mine") == name_key("MT. MORGAN") == "mt morgan"
    assert name_key("Unnamed") is None and name_key("Mine") is None
