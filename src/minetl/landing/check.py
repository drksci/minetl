"""`check`: one cheap pass over a sample of a source that says whether it still works, in plain words.

Every adapter gets it from the three things it implements (list, fetch, parse); none writes its own. An address that
merely answers is not ok: the change marker must be readable, a unit must arrive, it must parse, at least one record
must come out and the columns the mapping reads must still be there.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from minetl.contracts import ErrorClass
from minetl.core.errors import ChangedShapeError, RefusedError, TransientError, UpstreamError
from minetl.landing.connector import AUX, ext_of
from minetl.landing.ports import Adapter, UnitRecord, Watermark

REASONS = {
    ErrorClass.TRANSIENT: "the publisher did not answer or answered with a temporary error; it will be tried again",
    ErrorClass.REFUSED: "the publisher refused the request; the access ladder (D83) decides the next step",
    ErrorClass.CHANGED_SHAPE: "the publisher's answer no longer has the expected shape",
    ErrorClass.INVALID: "the publisher answered, but the answer could not be read as records",
    ErrorClass.RESOURCE: "this machine ran out of a resource (memory, disk or time)",
}


def classify(exc: BaseException) -> ErrorClass:
    """The error class of a failure. Only `transient` is retried."""
    if isinstance(exc, TransientError):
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


def _failed(kind: ErrorClass, detail: str = "", **known: object) -> CheckResult:
    reason = REASONS[kind] + (f" ({detail})" if detail else "")
    return CheckResult(False, kind.value, reason, **known)  # pyright: ignore[reportArgumentType]


async def check(sample: Adapter, *, expect_columns: Sequence[str] = ()) -> CheckResult:
    """Check a source through a sample adapter (one built to read a single page or file). Never raises for a
    failure of the source: the result names the error class."""
    try:
        watermark = await sample.probe()
        bodies: list[tuple[UnitRecord, bytes]] = []
        async for unit in sample.units():
            body = b"".join([chunk async for chunk in sample.fetch(unit)])
            bodies.append(
                (
                    UnitRecord(
                        unit.unit_id,
                        "",
                        len(body),
                        "landed",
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
        return _failed(classify(exc))
    pages = [u for u, _ in bodies if u.part != AUX]
    if not pages:
        return _failed(ErrorClass.CHANGED_SHAPE, "nothing was listed", watermark=watermark)
    try:
        tables = sample.parse(bodies)
    except Exception as exc:
        kind = classify(exc)
        return _failed(
            ErrorClass.INVALID if kind is ErrorClass.TRANSIENT else kind, watermark=watermark, unit_count=len(pages)
        )
    rows = sum(t.num_rows for t in tables.values())
    columns = tuple(sorted({c for t in tables.values() for c in t.schema.names}))
    known = {"watermark": watermark, "unit_count": len(pages), "row_count": rows, "columns": columns}
    if rows == 0:
        return _failed(ErrorClass.CHANGED_SHAPE, "no record came out", **known)
    missing = sorted(set(expect_columns) - set(columns))
    if missing:
        return _failed(ErrorClass.CHANGED_SHAPE, f"missing columns: {', '.join(missing)}", **known)
    if watermark.value is None:
        return _failed(ErrorClass.CHANGED_SHAPE, "the change marker could not be read", **known)
    return CheckResult(True, None, "ok", watermark, len(pages), rows, columns)
