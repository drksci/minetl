"""`check`: one cheap pass over a sample of a source that says whether it still works, in plain words.

Every adapter gets it from the three things it implements (list, fetch, parse); none writes its own. An address that
merely answers is not ok: what asks for the change marker must answer, a unit must arrive, it must parse, at least one
record must come out and the columns the mapping reads must still be there. A publisher need not give a change marker;
`check` says when it gives none.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from minetl.contracts import ErrorClass, UnitStatus
from minetl.core.errors import (
    CertificateError,
    ChangedShapeError,
    HtmlAnswerError,
    NotStagedError,
    OptionsError,
    RefusedError,
    TransientError,
    UpstreamError,
)
from minetl.landing.connector import AUX, ext_of
from minetl.landing.ports import PLAIN, Adapter, UnitRecord, Watermark

REASONS = {
    ErrorClass.TRANSIENT: "the publisher did not answer or answered with a temporary error; it will be tried again",
    ErrorClass.REFUSED: "the publisher refused the request; the access ladder (D83) decides the next step",
    ErrorClass.CHANGED_SHAPE: "the publisher's answer no longer has the expected shape",
    ErrorClass.INVALID: "the catalogue entry, a local input or the publisher's answer could not be used",
    ErrorClass.RESOURCE: "a limit on memory, disk, time or body size was reached",
}


def classify(exc: BaseException) -> ErrorClass:
    """The error class of a failure. Only `transient` is retried."""
    # the narrower kinds first: each is a subclass of the error its callers already handle
    if isinstance(exc, HtmlAnswerError):
        return ErrorClass.CHANGED_SHAPE
    if isinstance(exc, (NotStagedError, OptionsError)):
        return ErrorClass.INVALID
    if isinstance(exc, UpstreamError) and exc.status == 413:
        return ErrorClass.RESOURCE
    if isinstance(exc, (TransientError, CertificateError)):
        return ErrorClass.TRANSIENT
    if isinstance(exc, RefusedError):
        return ErrorClass.REFUSED
    if isinstance(exc, (ChangedShapeError, UpstreamError)):
        return ErrorClass.CHANGED_SHAPE
    if isinstance(exc, (MemoryError, OSError, TimeoutError)):
        return ErrorClass.RESOURCE
    return ErrorClass.INVALID


@dataclass(frozen=True)
class CheckResult:
    is_ok: bool
    error_class: str | None = None
    reason: str = "ok"
    watermark: Watermark | None = None
    unit_count: int = 0
    row_count: int = 0
    columns: tuple[str, ...] = ()
    detail: str = ""  # what was raised, for the person running `check`; never kept in a run row


NO_MARKER = "ok; the publisher gives no change marker"

_QUERY = re.compile(r"(https?://[^\s?'\"]*)\?[^\s'\"]*")


def _raised(exc: BaseException) -> str:
    """The type and a short message, URLs without their query strings."""
    message = _QUERY.sub(r"\1", " ".join(str(exc).split()))
    return f"{type(exc).__name__}: {message[:200]}"


def _failed(kind: ErrorClass, note: str = "", **known: object) -> CheckResult:
    reason = REASONS[kind] + (f" ({note})" if note else "")
    return CheckResult(False, kind.value, reason, **known)  # pyright: ignore[reportArgumentType]


def unbuilt(exc: ChangedShapeError) -> CheckResult:
    """The verdict on a source whose catalogue entry no adapter can be made from: the fault is its own text's, not a
    changed answer of the publisher."""
    return _failed(ErrorClass.INVALID, detail=_raised(exc))


async def check(sample: Adapter, *, expect_columns: Sequence[str] = ()) -> CheckResult:
    """Check a source through a sample adapter (one built to read a single page or file). Never raises for a
    failure of the source: the result names the error class."""
    try:
        watermark = await sample.probe()
        bodies: list[tuple[UnitRecord, bytes | Path]] = []
        async for unit in sample.units(PLAIN):
            body = unit.path or b"".join([chunk async for chunk in sample.fetch(unit)])
            bodies.append(
                (
                    UnitRecord(
                        unit.unit_id,
                        "",
                        body.stat().st_size if isinstance(body, Path) else len(body),
                        UnitStatus.LANDED.value,
                        unit.resource,
                        unit.table,
                        unit.media_type,
                        ext_of(unit.media_type),
                        unit.part,
                        unit.index,
                    ),
                    body,
                )
            )
    except Exception as exc:
        return _failed(classify(exc), detail=_raised(exc))
    pages = [u for u, _ in bodies if u.part != AUX]
    if not pages:
        return _failed(ErrorClass.CHANGED_SHAPE, "nothing was listed", watermark=watermark)
    try:
        tables = sample.parse(bodies)
    except Exception as exc:
        kind = classify(exc)
        kind = ErrorClass.INVALID if kind is ErrorClass.TRANSIENT else kind
        return _failed(kind, watermark=watermark, unit_count=len(pages), detail=_raised(exc))
    rows = sum(t.num_rows for t in tables.values())
    columns = tuple(sorted({c for t in tables.values() for c in t.schema.names}))
    known = {"watermark": watermark, "unit_count": len(pages), "row_count": rows, "columns": columns}
    if rows == 0:
        return _failed(ErrorClass.CHANGED_SHAPE, "no record came out", **known)
    missing = sorted(set(expect_columns) - set(columns))
    if missing:
        return _failed(ErrorClass.CHANGED_SHAPE, f"missing columns: {', '.join(missing)}", **known)
    reason = "ok" if watermark.value is not None else NO_MARKER
    return CheckResult(True, None, reason, watermark, len(pages), rows, columns)
