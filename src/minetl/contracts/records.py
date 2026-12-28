"""Records that are published as rows. Field names are the column names."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

SCHEMA_FOLDER = Path(__file__).parent / "schemas"  # `<record>.json`, the JSON Schema of each record that has one
ERRATUM = "erratum"  # the record `Erratum`, as its schema and an entry's `row_schema` name it


@dataclass(frozen=True)
class About:
    """What a connector can say of one table it parsed, beside its rows."""

    geometry: str | None = None  # the column of its geometry
    crs: str | None = None  # of that geometry, in any form pyproj reads; None: not known, or not one for all rows
    key_column: str | None = None  # the column the service keeps unique
    may_have_key: bool = True  # False: the table is a part of one, and says nothing of the whole
    fields: Mapping[str, Mapping[str, str]] = field(default_factory=lambda: {})  # column -> what is said of it


@dataclass(frozen=True)
class RunRow:
    """One row per source per run or check: the run history, kept as data (table `run`, published from S2).

    The pipeline reads it for two things only: a circuit breaker's next-try time, and `watermark`, so that a source
    that has not changed is not fetched (without it, everything is fetched). `message` is the plain reason of an error
    class, never a raw response, but for a hold on a changed licence text, which quotes it (the published table has
    words of our own in its place). No row holds a secret, a token or a signed URL.
    """

    source: str
    run: str  # urn:minetl:run:<id>
    kind: str  # `states.RowKind`
    started_at: str
    ended_at: str
    status: str  # `states.RunStatus`
    error_class: str | None = None
    message: str | None = None
    unit_count: int = 0
    changed_unit_count: int = 0
    held_unit_count: int = 0
    row_count: int = 0
    byte_count: int = 0
    request_count: int = 0
    retry_count: int = 0
    cpu_seconds: float | None = None  # None: not measured (sources worked side by side share the process's time)
    peak_memory_bytes: int = 0  # the whole process's peak by the end of this source
    token_count: int = 0
    cost_usd: float = 0.0
    snapshot_id: str | None = None
    edition: str | None = None
    # `value`, `is_strong`, `request` (a hash of what was asked), `state` (an ETag), `is_fetched` and `licences` (the
    # licence texts the publisher's answers stated); of an attempt that was held or failed, `hold`: what it found, or
    # what a person had accepted (`runner.fill.Hold`)
    watermark: Mapping[str, Any] | None = None
    # files of a collection asked for and not got: the next slices ask for them last
    failed_units: Sequence[str] = ()


@dataclass(frozen=True)
class Erratum:
    """One row of the list of errata (`paths.ERRATA`): a correction to one record. Its schema is `erratum.json`."""

    id: str
    source: str
    table: str
    key_column: str
    key: str
    column: str | None  # for `link` and `unlink`, a `types.ErratumRelation`
    op: str  # `types.ErratumOp`
    match_column: str | None  # None: `column`
    match_value: str | None  # None: the cell was empty
    value: str | None
    reason: str
    evidence: str
    author: str
    written_on: str
