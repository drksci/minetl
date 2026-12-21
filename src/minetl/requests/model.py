"""The request: one record for any work outside a source's or facet's scheduled scope (ARCHITECTURE section 13).

Shaped after Google AIP-151 long-running operations: a request is created once, identified by what it asks
(so the same ask is the same request), moves through a small state machine, and ends with results that are
artifacts or values written back, each with provenance. Delivery is HTTP 202 Accepted with a `Location` to the
request, RFC 7240 `Prefer: respond-async` and `Prefer: wait=N`, polling, server-sent events, or a signed webhook.
"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, HttpUrl

from minetl.core.canon import digest
from minetl.core.errors import MinetlError
from minetl.core.ids import Kind, Urn
from minetl.core.results import Result


class State(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    HELD = (
        "held"  # budget, licence or approval: it waits for a person or a changed budget, and is never retried by itself
    )
    CANCELLED = "cancelled"


TERMINAL = frozenset({State.SUCCEEDED, State.FAILED, State.CANCELLED})
# from -> to. `held` and `failed` return to `queued` when the same request is submitted again or released.
TRANSITIONS: dict[State, frozenset[State]] = {
    State.QUEUED: frozenset({State.RUNNING, State.HELD, State.CANCELLED}),
    State.RUNNING: frozenset({State.SUCCEEDED, State.FAILED, State.HELD, State.QUEUED, State.CANCELLED}),
    State.HELD: frozenset({State.QUEUED, State.CANCELLED}),
    State.FAILED: frozenset({State.QUEUED}),
    State.SUCCEEDED: frozenset(),
    State.CANCELLED: frozenset({State.QUEUED}),
}


class IllegalTransition(MinetlError):
    """A state change the machine does not allow."""


class RequestSpec(BaseModel):
    """What is asked. Everything here is in the idempotency key except `requested_by`, `budget_usd` and `callback`
    (who asks and how much they will pay do not change the answer, so two consumers share one result)."""

    model_config = ConfigDict(frozen=True)

    kind: (
        str  # the handler: document.fetch, facet.run, inference.analyse, research.brief, imagery.fetch, backfill.source
    )
    targets: tuple[Urn, ...]
    params: dict[str, Any] = Field(default_factory=lambda: {})
    requested_by: str = "owner"
    budget_usd: float | None = None
    callback: Callback | None = None

    def sorted_targets(self) -> tuple[str, ...]:
        return tuple(sorted({str(t) for t in self.targets}))


class Callback(BaseModel):
    """A webhook registered with the request: signed with HMAC-SHA256 over the body, retried with backoff."""

    model_config = ConfigDict(frozen=True)

    url: HttpUrl
    secret_name: str = "default"  # which Job or Worker secret signs it; the secret itself is never in a record


RequestSpec.model_rebuild()


def request_key(spec: RequestSpec, handler_version: str, input_edition: str | None) -> str:
    """hash(kind, targets, params, handler version, input edition): the idempotency key, and the id of the request."""
    return digest(
        {
            "kind": spec.kind,
            "targets": list(spec.sorted_targets()),
            "params": spec.params,
            "handler_version": handler_version,
            "input_edition": input_edition,
        }
    )[:32]


class Progress(BaseModel):
    model_config = ConfigDict(frozen=True)

    fraction: float = 0.0
    message: str = ""


class UsageSummary(BaseModel):
    """What it took, in the terms a reader wants; the full events are in the private ledger. `cost_usd` is what the
    work cost when it was done; `marginal_cost_usd` what this answer cost (zero on a cache hit or a dedupe)."""

    model_config = ConfigDict(frozen=True)

    calls: int = 0
    bytes: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    duration_s: float = 0.0
    cost_usd: str = "0"
    marginal_cost_usd: str = "0"
    cache: str = "miss"  # miss, hit, deduped


class Request(BaseModel):
    model_config = ConfigDict(frozen=True)

    urn: Urn
    spec: RequestSpec
    handler_version: str
    input_edition: str | None = None
    state: State = State.QUEUED
    attempts: int = 0
    progress: Progress = Field(default_factory=Progress)
    estimate_usd: float | None = None
    estimate_note: str = ""
    results: tuple[Result, ...] = ()
    usage: UsageSummary = Field(default_factory=UsageSummary)
    trace_id: str | None = None
    traceparent: str | None = None
    error_code: str | None = None
    error: str | None = None
    held_reason: str | None = None
    parent: Urn | None = None  # the request that spawned this one; its usage rolls up into the parent's
    created_at: datetime
    updated_at: datetime
    started_at: datetime | None = None
    finished_at: datetime | None = None

    @classmethod
    def new(cls, spec: RequestSpec, handler_version: str, input_edition: str | None, now: datetime) -> Request:
        key = request_key(spec, handler_version, input_edition)
        return cls(
            urn=Urn(kind=Kind.REQUEST, id=key),
            spec=spec,
            handler_version=handler_version,
            input_edition=input_edition,
            created_at=now,
            updated_at=now,
        )

    def to(self, state: State, now: datetime, **changes: Any) -> Request:
        if state not in TRANSITIONS[self.state]:
            raise IllegalTransition(f"{self.urn}: {self.state.value} -> {state.value} is not allowed")
        extra: dict[str, Any] = {"state": state, "updated_at": now, **changes}
        if state is State.RUNNING:
            extra.update(started_at=now, attempts=self.attempts + 1)
        if state in TERMINAL:
            extra["finished_at"] = now
        return self.model_copy(update=extra)

    def with_progress(self, fraction: float, message: str, now: datetime) -> Request:
        return self.model_copy(
            update={"progress": Progress(fraction=min(1.0, max(0.0, fraction)), message=message), "updated_at": now}
        )
