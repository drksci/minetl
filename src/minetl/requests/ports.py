"""Ports of the request mechanism: handlers, the request store, the notifier. Plug-ins register against these."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import datetime
from typing import Protocol

from pydantic import BaseModel, ConfigDict

from minetl.core.http import HttpClient
from minetl.core.ids import Urn
from minetl.core.objects import ObjectStore
from minetl.core.results import Result
from minetl.policy.ports import Gate
from minetl.publish.artifacts import ArtifactStore
from minetl.requests.model import Request, RequestSpec


class Estimate(BaseModel):
    """A dry run: cost and latency class before anything runs. `known` means the result already exists."""

    model_config = ConfigDict(frozen=True)

    usd: float = 0.0
    latency: str = "instant"  # instant, minutes or long
    known: bool = False
    note: str = ""


class HandlerResult(BaseModel):
    model_config = ConfigDict(frozen=True)

    results: tuple[Result, ...] = ()
    cache: str = "miss"  # miss, hit
    inputs: tuple[tuple[Urn, str | None], ...] = ()  # what was used: URN and sha256 where it has one
    model: str | None = None  # for PROV: the model, if one answered
    original_cost_usd: str | None = None  # on a cache hit, what the work cost when it was first done
    message: str = ""


class Context(Protocol):
    """What a handler may use. Everything outside goes through here, so a handler stays testable and metered."""

    request: Request
    objects: dict[str, ObjectStore]  # buckets by role: originals, ops, sources, derived
    http: HttpClient  # the one client: pacing, retries, the access ladder, caps, usage
    gate: Gate
    artifacts: ArtifactStore

    def progress(self, fraction: float, message: str = "") -> None: ...

    def check_budget(self) -> None:
        """Raises `HeldError` when the request's spend so far (from the ledger) exceeds its budget."""
        ...

    def submit(self, spec: RequestSpec) -> Request:
        """A sub-request: same trace, rolled up into this request's usage."""
        ...


class Handler(Protocol):
    """One kind of work behind a request. The same handler runs from a schedule and from a request, so the result is
    identical either way (ARCHITECTURE section 13).

    Contract: `estimate` is cheap and free of side effects; `run` does the work and returns its results; it records
    usage only through `core.telemetry.emit`, never prices anything, and is safe to run again (idempotent).
    Errors: `HeldError` (budget, licence, approval), `RefusedError` and `TransientError` as elsewhere.
    Versioning: `version` is in the idempotency key, so a changed handler is a new request.
    """

    kind: str
    version: str

    def validate(self, spec: RequestSpec) -> None: ...

    def estimate(self, spec: RequestSpec, ctx: Context) -> Estimate: ...

    def run(self, spec: RequestSpec, ctx: Context) -> HandlerResult: ...


class RequestStore(Protocol):
    """Request records by URN. Invariants: a write replaces the whole record; `by_target` is how a page learns
    that a site or document is known, being worked on, held or failed."""

    def get(self, urn: Urn) -> Request | None: ...

    def put(self, request: Request) -> None: ...

    def all(self) -> Iterator[Request]: ...

    def by_target(self, target: Urn) -> Iterator[Request]: ...


class Notifier(Protocol):
    """Delivers a request's new state to its callback. Failures are retried with backoff and then recorded; they
    never change the request."""

    def notify(self, request: Request, at: datetime) -> bool: ...
