"""The admission checks of the harmonised layer: each one passes on good data and fails on the fault it names."""

# pyright: basic
from __future__ import annotations

from collections import Counter
from dataclasses import replace
from typing import Any

import pyarrow as pa
import pytest
from test_registry import REGISTER, both, location_row, service_row

from minetl.checks.harmonise import HarmoniseInputs, run_harmonise_checks
from minetl.core.keys import site_id
from minetl.core.status import Level
from minetl.jobs.harmonise import listed_records
from minetl.registry.sites import build_registry

STATUSES = frozenset({"OPERATING", "ABANDONED", "UNDEVELOPED", "CARE_MAINTENANCE", "CLOSED", "OTHER", "UNKNOWN"})


def inputs(
    service: list[dict[str, Any]] | None = None, location: list[dict[str, Any]] | None = None, **kw: Any
) -> HarmoniseInputs:
    service = service if service is not None else [service_row(1), service_row(2)]
    location = location if location is not None else [location_row(1), location_row(3)]
    st = both(service, location)
    reg = build_registry(st, REGISTER, previous_sites=kw.pop("previous_sites", None))
    return HarmoniseInputs(
        statements=st,
        sites=reg.sites,
        conflicts=reg.conflicts,
        aliases=reg.aliases,
        members=reg.members,
        status_codes=STATUSES,
        listed=listed_records(st, REGISTER),
        retired_unaliased=reg.retired_unaliased,
        **kw,
    )


def levels(i: HarmoniseInputs) -> dict[str, Level]:
    return {f.check.id.split("/")[1]: f.level for f in run_harmonise_checks(i)}


def test_clean_input_passes_everything() -> None:
    got = levels(inputs())
    assert {k: v for k, v in got.items() if v is not Level.PASS} == {}


def test_status_outside_the_vocabulary_fails() -> None:
    i = inputs()
    assert levels(replace(i, status_codes=frozenset({"OPERATING"})))["status-vocabulary"] is Level.FAIL


def test_a_status_statement_of_another_vocabulary_fails() -> None:
    i = inputs()
    col = i.statements["v_term_vocab"].to_pylist()
    attr = i.statements["attribute"].to_pylist()
    col[attr.index("status")] = "occurrence_status"
    bad = i.statements.set_column(
        i.statements.schema.get_field_index("v_term_vocab"), "v_term_vocab", pa.array(col, pa.string())
    )
    assert levels(replace(i, statements=bad))["status-vocabulary"] is Level.FAIL


def test_a_value_without_provenance_fails() -> None:
    i = inputs()
    idx = i.statements.schema.get_field_index("basis")
    blank = pa.array([None, *i.statements["basis"].to_pylist()[1:]], pa.string())
    assert levels(replace(i, statements=i.statements.set_column(idx, "basis", blank)))["provenance"] is Level.FAIL
    idx = i.statements.schema.get_field_index("confidence")
    wild = pa.array([1.5, *i.statements["confidence"].to_pylist()[1:]], pa.float64())
    assert levels(replace(i, statements=i.statements.set_column(idx, "confidence", wild)))["provenance"] is Level.FAIL


def test_a_site_listed_but_missing_from_the_registry_fails() -> None:
    i = inputs()
    listed = i.listed | {"au_qld_minocc:au_qld_minocc:99"}
    assert levels(replace(i, listed=listed))["register-complete"] is Level.FAIL


def test_a_join_without_its_basis_fails() -> None:
    i = inputs()
    basis = ["guess" if b == "key" else b for b in i.members["basis"].to_pylist()]
    bad = i.members.set_column(i.members.schema.get_field_index("basis"), "basis", pa.array(basis, pa.string()))
    assert levels(replace(i, members=bad))["joins-recorded"] is Level.FAIL


def test_a_record_in_two_sites_fails() -> None:
    i = inputs()
    doubled = pa.concat_tables([i.members, i.members.slice(0, 1).set_column(0, "site_id", pa.array(["AMA-X"]))])
    assert levels(replace(i, members=doubled))["register-complete"] is Level.FAIL


def test_two_records_for_one_site_fail() -> None:
    i = inputs()
    doubled = pa.concat_tables([i.sites, i.sites.slice(0, 1)])
    assert levels(replace(i, sites=doubled))["one-record-per-site"] is Level.FAIL


def test_a_conflict_that_names_a_missing_statement_fails() -> None:
    i = inputs(service=[service_row(1, occur_name="A")], location=[location_row(1, **{"Mine Name": "B"})])
    assert i.conflicts.num_rows == 1
    ids = i.conflicts.to_pylist()[0]["statement_ids"]
    keep = pa.array([s not in ids[:1] for s in i.statements["statement_id"].to_pylist()])
    assert levels(replace(i, statements=i.statements.filter(keep)))["disagreements-kept"] is Level.FAIL


def test_unaliased_retirement_fails() -> None:
    first = inputs()
    gone = inputs(service=[service_row(1)], location=[location_row(1), location_row(3)], previous_sites=first.sites)
    assert gone.retired_unaliased == [site_id("au_qld_minocc:2")]
    assert levels(gone)["retirement-aliased"] is Level.FAIL
    assert levels(replace(first, previous_site_ids=frozenset({"AMA-ZZZZZZZZZZ"})))["retirement-aliased"] is Level.FAIL


def test_unmapped_values_warn_and_do_not_fail() -> None:
    got = levels(inputs(drift={"au_qld_minocc.mine_status": Counter({"X": 2})}))
    assert got["unmapped-values"] is Level.WARN
    assert Level.FAIL not in got.values()


def test_a_mapped_column_missing_from_the_data_fails() -> None:
    assert (
        levels(inputs(absent_columns={"au_qld_minocc": ["data.loc_accuracy"]}))["mapping-columns-present"] is Level.FAIL
    )


def test_a_legacy_flag_anywhere_fails() -> None:
    i = inputs()
    flagged = i.sites.append_column("is_legacy", pa.array([False] * i.sites.num_rows))
    assert levels(replace(i, sites=flagged))["no-legacy-flag"] is Level.FAIL


@pytest.mark.parametrize("n", [1])
def test_findings_name_their_check_by_urn(n: int) -> None:
    fs = run_harmonise_checks(inputs())
    assert len(fs) >= 12 and all(str(f.check).startswith("urn:minetl:check:harmonise/") for f in fs)
