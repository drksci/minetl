"""Outcomes and verdicts that cross abstraction boundaries."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field

from minetl.core.ids import Urn


class Outcome(StrEnum):
    """How a Job run ended. `held` means an edition was built but never became current."""

    OK = "ok"
    DEGRADED = "degraded"
    HELD = "held"
    FAILED = "failed"


class Level(StrEnum):
    PASS = "pass"
    WARN = "warn"
    FAIL = "fail"


class Destination(StrEnum):
    PUBLIC = "public"
    WITHHELD = "withheld"
    LINK_ONLY = "link_only"


class Finding(BaseModel):
    """One result of a Check about one subject."""

    model_config = ConfigDict(frozen=True)

    check: Urn
    subject: Urn
    level: Level
    message: str = ""


class SourceState(StrEnum):
    """How one source ended in a run (PIPELINE 5.3)."""

    OK = "ok"  # fetched and changed
    UNCHANGED = "unchanged"  # the probe was fresh, or the fetch was identical
    FAILED = "failed"  # could not be fetched; last good kept
    QUARANTINED = "quarantined"  # fetched and refused by an admission check; last good kept
    SKIPPED = "skipped"


class SourceStatus(BaseModel):
    """One row per source per run: what was fetched and what it cost. Never carries a row of data."""

    model_config = ConfigDict(frozen=True)

    source_id: str
    connector_kind: str
    state: SourceState
    reason_code: str | None = None  # a check's code, or timeout, http_5xx, refused, changed_shape, ...
    detail: str = ""  # one line
    attempted_at: datetime
    rows: int | None = None
    rows_previous: int | None = None
    reported_rows: int | None = None
    fields: int | None = None
    content_sha256: str | None = None
    changed: bool | None = None
    requests: int = 0
    bytes: int = 0
    retries: int = 0
    seconds: float = 0.0
    new_fields: tuple[str, ...] = ()
    findings: tuple[Finding, ...] = ()


class RunRecord(BaseModel):
    """One per Job run: the outcome and, per source, how it went."""

    model_config = ConfigDict(frozen=True)

    job: Urn
    started_at: datetime
    finished_at: datetime
    outcome: Outcome
    edition: Urn | None = None
    sources: dict[str, Outcome] = Field(default_factory=dict)
    statuses: tuple[SourceStatus, ...] = ()
    sampled: int | None = None  # rows per table when the run read only a sample: such a run is never published


class FacetState(StrEnum):
    """How one facet ended in a run."""

    OK = "ok"  # ran and wrote its output
    UNCHANGED = "unchanged"  # inputs, version and model unchanged: nothing ran
    FAILED = "failed"  # no output; last good kept
    PENDING = "pending"  # waiting for answers to `ai/requests.jsonl`; no output yet
    SKIPPED = "skipped"  # a dependency did not end well


class FacetStatus(BaseModel):
    """One row per facet per run. Never carries a row of data."""

    model_config = ConfigDict(frozen=True)

    facet: str  # group/name
    version: str
    state: FacetState
    reason: str = ""
    scope: str = "all"
    rows: int | None = None
    by_executor: dict[str, int] = Field(default_factory=lambda: {})
    inputs_id: str | None = None
    output_sha256: str | None = None
    seconds: float = 0.0
    cost: dict[str, float] = Field(default_factory=lambda: {})  # budget level -> spend in its unit


class FacetRunRecord(BaseModel):
    model_config = ConfigDict(frozen=True)

    started_at: datetime
    finished_at: datetime
    outcome: Outcome
    scope: str
    statuses: tuple[FacetStatus, ...] = ()
