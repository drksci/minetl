"""Admission checks (PIPELINE 5.2): run on what was fetched, before any file of the source is written.

A source that fails one is quarantined: its candidate goes aside with a report and its last good data
stays. The checks that need a mapping (`schema_removed_field` against what the mapping reads,
`unmapped_values`) arrive with the mappings, S1.4; here schema drift is measured against the last good file.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from pydantic import BaseModel, ConfigDict, Field

from minetl.core.ids import Kind, Urn, to_urn
from minetl.core.status import Finding, Level


class AdmissionInputs(BaseModel):
    """Aggregates of one fetch, computed by the extractor from the candidate table. No row travels here."""

    model_config = ConfigDict(frozen=True)

    source_id: str
    rows: int
    reported_rows: int | None = None  # the service's own count
    previous_rows: int | None = None  # the last good fetch; None on a first run
    rows_without_native_id: int = 0
    duplicate_native_ids: int = 0  # rows that repeat an object id
    repeated_native_ids: int = 0  # rows that repeat the publisher's own key, within a table or across the tables
    rows_without_geometry: int | None = None  # None when the layer has no geometry; a count the server withheld
    in_bbox_share: float | None = None  # share of rows inside the country box; None when no box is known
    columns: dict[str, str] = Field(default_factory=dict)  # name -> type of the candidate
    previous_columns: dict[str, str] | None = None  # the same for the last good file
    # catalogue overrides
    max_row_drop: float = 0.10
    min_in_bbox: float = 0.99
    count_mismatch_reason: str | None = None
    repeated_native_ids_reason: str | None = None  # why the publisher serves one key on more than one row


def code_of(finding: Finding) -> str:
    """`urn:minetl:check:admission/row-drop` -> `row_drop`: the reason code on the status row."""
    return finding.check.id.rsplit("/", 1)[-1].replace("-", "_")


@dataclass(frozen=True)
class AdmissionCheck:
    """A check built from a function of the inputs that returns (level, message)."""

    urn: Urn
    rule: Callable[[AdmissionInputs], tuple[Level, str]]

    def run(self, inputs: AdmissionInputs) -> list[Finding]:
        level, message = self.rule(inputs)
        subject = to_urn(Kind.SOURCE, inputs.source_id)
        return [Finding(check=self.urn, subject=subject, level=level, message=message)]


def _count_mismatch(i: AdmissionInputs) -> tuple[Level, str]:
    if i.reported_rows is None or i.rows == i.reported_rows:
        return Level.PASS, ""
    if i.count_mismatch_reason:
        return Level.WARN, f"{i.rows} rows for a reported {i.reported_rows}; accepted: {i.count_mismatch_reason}"
    return Level.FAIL, f"{i.rows} rows fetched, the service reports {i.reported_rows}"


def _row_drop(i: AdmissionInputs) -> tuple[Level, str]:
    if not i.previous_rows or i.rows >= i.previous_rows * (1 - i.max_row_drop):
        return Level.PASS, ""
    return Level.FAIL, f"{i.rows} rows, down from {i.previous_rows} (more than {i.max_row_drop:.0%})"


def _missing_native_id(i: AdmissionInputs) -> tuple[Level, str]:
    if i.rows_without_native_id == 0:
        return Level.PASS, ""
    return Level.FAIL, f"{i.rows_without_native_id} rows have no native id"


def _duplicate_native_id(i: AdmissionInputs) -> tuple[Level, str]:
    if i.duplicate_native_ids == 0:
        return Level.PASS, ""
    return Level.FAIL, f"{i.duplicate_native_ids} rows repeat an object id; paging was not stable"


def _repeated_native_id(i: AdmissionInputs) -> tuple[Level, str]:
    if i.repeated_native_ids == 0:
        return Level.PASS, ""
    if i.repeated_native_ids_reason:
        return Level.WARN, f"{i.repeated_native_ids} rows repeat a native id; accepted: {i.repeated_native_ids_reason}"
    return Level.FAIL, f"{i.repeated_native_ids} rows repeat a native id the catalogue says is unique"


def _geometry_gap(i: AdmissionInputs) -> tuple[Level, str]:
    """Rows without a position are kept, never given one; the count is on the status row so a change is seen."""
    if not i.rows_without_geometry:
        return Level.PASS, ""
    return Level.WARN, f"{i.rows_without_geometry} of {i.rows} rows have no geometry"


def _schema_removed_field(i: AdmissionInputs) -> tuple[Level, str]:
    if i.previous_columns is None:
        return Level.PASS, ""
    gone = sorted(set(i.previous_columns) - set(i.columns))
    return (Level.FAIL, f"fields no longer served: {', '.join(gone)}") if gone else (Level.PASS, "")


def _schema_retyped(i: AdmissionInputs) -> tuple[Level, str]:
    if i.previous_columns is None:
        return Level.PASS, ""
    changed = sorted(n for n, t in i.columns.items() if n in i.previous_columns and i.previous_columns[n] != t)
    return (Level.FAIL, f"fields changed type: {', '.join(changed)}") if changed else (Level.PASS, "")


def _out_of_bounds(i: AdmissionInputs) -> tuple[Level, str]:
    if i.in_bbox_share is None or i.in_bbox_share >= i.min_in_bbox:
        return Level.PASS, ""
    return Level.FAIL, f"{i.in_bbox_share:.2%} of rows inside the country box, at least {i.min_in_bbox:.0%} needed"


def _new_fields(i: AdmissionInputs) -> tuple[Level, str]:
    if i.previous_columns is None:
        return Level.PASS, ""
    new = sorted(set(i.columns) - set(i.previous_columns))
    return (Level.WARN, f"new fields: {', '.join(new)}") if new else (Level.PASS, "")


def _check(name: str, rule: Callable[[AdmissionInputs], tuple[Level, str]]) -> AdmissionCheck:
    return AdmissionCheck(urn=Urn(kind=Kind.CHECK, id=f"admission/{name}"), rule=rule)


ADMISSION_CHECKS: tuple[AdmissionCheck, ...] = (
    _check("count-mismatch", _count_mismatch),
    _check("row-drop", _row_drop),
    _check("missing-native-id", _missing_native_id),
    _check("duplicate-native-id", _duplicate_native_id),
    _check("repeated-native-id", _repeated_native_id),
    _check("geometry-gap", _geometry_gap),
    _check("schema-removed-field", _schema_removed_field),
    _check("schema-retyped", _schema_retyped),
    _check("out-of-bounds", _out_of_bounds),
    _check("new-fields", _new_fields),
)


def run_admission(inputs: AdmissionInputs) -> list[Finding]:
    return [f for check in ADMISSION_CHECKS for f in check.run(inputs)]


def breaches(findings: list[Finding]) -> list[Finding]:
    return [f for f in findings if f.level is Level.FAIL]
