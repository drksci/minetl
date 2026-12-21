"""Tracing and usage, as thin wrappers over OpenTelemetry (ARCHITECTURE section 14).

Every request is a trace; handler steps, upstream HTTP calls and model calls are spans named and attributed by
the OpenTelemetry semantic conventions (`http.*`, `gen_ai.*`). With no SDK configured the API is a no-op, so
library code may always call `span()` and `emit()`.

`emit()` records one usage event (a meter and a quantity) against whatever scope is current: the sink, and the
attribution (request, consumer, targets, source, handler, facet, edition, artifact), are set by the executor with
`usage_scope()`. Nothing here prices anything: the ledger does, from the versioned price book.
"""

from __future__ import annotations

import contextvars
import uuid
from collections.abc import Generator
from contextlib import contextmanager
from datetime import UTC, datetime
from typing import Any, Protocol

from opentelemetry import trace
from opentelemetry.trace import Span, SpanContext, TraceFlags
from pydantic import BaseModel, ConfigDict, Field

tracer = trace.get_tracer("minetl")


class Attribution(BaseModel):
    """Who and what a usage event is for. `request` is the innermost request, `root_request` the one a person
    or consumer submitted, so a roll-up of the root includes its sub-requests."""

    model_config = ConfigDict(frozen=True)

    request: str | None = None
    root_request: str | None = None
    consumer: str | None = None
    targets: tuple[str, ...] = ()
    source_id: str | None = None
    handler: str | None = None
    facet: str | None = None
    edition: str | None = None
    artifact: str | None = None
    cache: str | None = None  # "hit" or "miss"


class UsageEvent(BaseModel):
    """One immutable line of the usage ledger. `cost` is filled in by the ledger from the price book."""

    model_config = ConfigDict(frozen=True)

    event_id: str
    at: datetime
    trace_id: str | None
    span_id: str | None
    meter: str  # http.request, http.bytes, ai.input_tokens, ai.output_tokens, ai.cache_read_tokens, job.cpu_seconds ...
    quantity: float
    unit: str
    model: str | None = None  # the model name of a gen_ai meter, or the hardware of a job meter
    attribution: Attribution = Field(default_factory=Attribution)
    price_book: str | None = None
    cost: str | None = None  # a decimal as text; None when the price book has no price for the meter
    currency: str | None = None


class UsageSink(Protocol):
    def record(self, event: UsageEvent) -> None: ...


class Budget(Protocol):
    """Authorises spend before and during work, from the ledger's totals (`usage/budget.py`). Contract: `authorise`
    returns
    when `estimate` (in the level's unit) fits what is left, and raises `HeldError` with the figure when it does not."""

    def authorise(
        self, level: str, estimate: float, *, consumer: str | None = None, request: str | None = None
    ) -> None: ...


_SINK: contextvars.ContextVar[UsageSink | None] = contextvars.ContextVar("minetl_usage_sink", default=None)
_ATTR: contextvars.ContextVar[Attribution] = contextvars.ContextVar(
    "minetl_attribution",
    default=Attribution(),  # noqa: B039 (frozen)
)


@contextmanager
def usage_scope(sink: UsageSink | None, attribution: Attribution | None = None) -> Generator[None]:
    """Make `sink` and `attribution` current for the code inside, including threads that copy the context."""
    t1 = _SINK.set(sink if sink is not None else _SINK.get())
    t2 = _ATTR.set(attribution if attribution is not None else _ATTR.get())
    try:
        yield
    finally:
        _ATTR.reset(t2)
        _SINK.reset(t1)


def current_attribution() -> Attribution:
    return _ATTR.get()


def ids_of(span: Span | None = None) -> tuple[str | None, str | None]:
    ctx = (span or trace.get_current_span()).get_span_context()
    if not ctx.is_valid:
        return None, None
    return format(ctx.trace_id, "032x"), format(ctx.span_id, "016x")


def traceparent() -> str | None:
    """The W3C `traceparent` of the current span, to hand to a sub-request, a Job or the Worker."""
    ctx = trace.get_current_span().get_span_context()
    if not ctx.is_valid:
        return None
    return f"00-{ctx.trace_id:032x}-{ctx.span_id:016x}-{int(ctx.trace_flags):02x}"


def parse_traceparent(value: str | None) -> trace.SpanContext | None:
    """A valid W3C traceparent as a remote span context; anything else (including all-zero ids) is None."""
    if not value:
        return None
    parts = value.strip().split("-")
    if len(parts) != 4 or parts[0] != "00" or len(parts[1]) != 32 or len(parts[2]) != 16 or len(parts[3]) != 2:
        return None
    try:
        trace_id, span_id, flags = int(parts[1], 16), int(parts[2], 16), int(parts[3], 16)
    except ValueError:
        return None
    if trace_id == 0 or span_id == 0:
        return None
    return SpanContext(trace_id, span_id, True, TraceFlags(flags))


@contextmanager
def span(name: str, parent: str | None = None, **attributes: Any) -> Generator[Span]:
    """A span, optionally continuing the trace named by a `traceparent`."""
    context = None
    remote = parse_traceparent(parent)
    if remote is not None:
        context = trace.set_span_in_context(trace.NonRecordingSpan(remote))
    with tracer.start_as_current_span(name, context=context, attributes=attributes or None) as s:
        yield s


def emit(meter: str, quantity: float, unit: str, *, model: str | None = None, **overrides: Any) -> None:
    """Record usage against the current scope. A no-op without a sink, so library code needs no checks."""
    sink = _SINK.get()
    if sink is None or quantity == 0:
        return
    attribution = _ATTR.get()
    if overrides:
        attribution = attribution.model_copy(update=overrides)
    trace_id, span_id = ids_of()
    now = datetime.now(UTC)
    sink.record(
        UsageEvent(
            event_id=uuid.uuid4().hex,
            at=now,
            trace_id=trace_id,
            span_id=span_id,
            meter=meter,
            quantity=quantity,
            unit=unit,
            model=model,
            attribution=attribution,
        )
    )
