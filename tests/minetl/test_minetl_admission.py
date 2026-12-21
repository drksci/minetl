"""Admission checks: each fires on its own breach and on nothing else (SPEC-PIPELINE 5.2)."""

from __future__ import annotations

from minetl.checks.admission import ADMISSION_CHECKS, AdmissionInputs, breaches, code_of, run_admission
from minetl.core.status import Level

GOOD = AdmissionInputs(
    source_id="au_qld_minocc",
    rows=100,
    reported_rows=100,
    previous_rows=100,
    in_bbox_share=1.0,
    columns={"a": "int64", "b": "string"},
    previous_columns={"a": "int64", "b": "string"},
)


def codes(inputs: AdmissionInputs, level: Level = Level.FAIL) -> set[str]:
    return {code_of(f) for f in run_admission(inputs) if f.level is level}


def test_a_clean_fetch_passes_every_check() -> None:
    findings = run_admission(GOOD)
    assert len(findings) == len(ADMISSION_CHECKS) and all(f.level is Level.PASS for f in findings)
    assert breaches(findings) == []


def test_each_breach_fires_exactly_its_own_check() -> None:
    cases = {
        "count_mismatch": GOOD.model_copy(update={"rows": 99}),
        "row_drop": GOOD.model_copy(update={"rows": 80, "reported_rows": 80}),
        "missing_native_id": GOOD.model_copy(update={"rows_without_native_id": 1}),
        "duplicate_native_id": GOOD.model_copy(update={"duplicate_native_ids": 2}),
        "out_of_bounds": GOOD.model_copy(update={"in_bbox_share": 0.5}),
        "schema_removed_field": GOOD.model_copy(update={"columns": {"a": "int64"}}),
        "schema_retyped": GOOD.model_copy(update={"columns": {"a": "double", "b": "string"}}),
    }
    for code, inputs in cases.items():
        assert codes(inputs) == {code}, code


def test_thresholds_are_the_catalogue_overrides() -> None:
    drop = GOOD.model_copy(update={"rows": 85, "reported_rows": 85})
    assert codes(drop) == {"row_drop"}
    assert codes(drop.model_copy(update={"max_row_drop": 0.2})) == set()
    assert codes(GOOD.model_copy(update={"in_bbox_share": 0.9, "min_in_bbox": 0.8})) == set()


def test_a_written_reason_downgrades_a_count_mismatch_to_a_warning() -> None:
    inputs = GOOD.model_copy(update={"rows": 99, "count_mismatch_reason": "the service counts a withdrawn row"})
    assert codes(inputs) == set() and codes(inputs, Level.WARN) == {"count_mismatch"}


def test_a_first_run_has_nothing_to_compare_with() -> None:
    first = GOOD.model_copy(update={"previous_rows": None, "previous_columns": None})
    assert codes(first) == set() and codes(first, Level.WARN) == set()


def test_a_new_field_is_a_warning_not_a_breach() -> None:
    inputs = GOOD.model_copy(update={"columns": {"a": "int64", "b": "string", "c": "string"}})
    assert codes(inputs) == set() and codes(inputs, Level.WARN) == {"new_fields"}
