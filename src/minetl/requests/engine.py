"""The request engine: submit (idempotent), run pending requests through their handlers, tell whoever is waiting.

One class composes the ports (store, handlers, buckets, ledger, notifier); a Job calls `run_pending`, the CLI calls
`submit` and `wait`, and the Worker only ever reads records and enqueues through the same `submit` semantics.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from datetime import UTC, datetime
from decimal import Decimal
from typing import NamedTuple

from minetl.core.errors import HeldError, MinetlError, RefusedError, TransientError, UpstreamError
from minetl.core.http import HttpClient
from minetl.core.ids import Urn
from minetl.core.objects import ObjectStore
from minetl.core.results import Result
from minetl.core.telemetry import Attribution, Budget, ids_of, span, traceparent, usage_scope
from minetl.policy.ports import Gate
from minetl.publish.artifacts import ArtifactStore
from minetl.requests.model import TERMINAL, Request, RequestSpec, State, UsageSummary
from minetl.requests.ports import Estimate, Handler, HandlerResult, Notifier, RequestStore
from minetl.requests.prov import prov_document
from minetl.requests.renditions import ConversionError
from minetl.usage.ledger import UsageLedger, events_of

MAX_ATTEMPTS = 3


class Submission(NamedTuple):
    request: Request
    created: bool  # False when an identical request already existed: the same ask is the same request
    estimate: Estimate | None


class HandlerRegistry:
    def __init__(self) -> None:
        self._handlers: dict[str, Handler] = {}

    def register(self, handler: Handler) -> None:
        if handler.kind in self._handlers:
            raise ValueError(f"a handler for {handler.kind!r} is already registered")
        self._handlers[handler.kind] = handler

    def get(self, kind: str) -> Handler:
        try:
            return self._handlers[kind]
        except KeyError:
            raise MinetlError(
                f"no handler for request kind {kind!r}; registered: {', '.join(sorted(self._handlers))}"
            ) from None

    def kinds(self) -> list[str]:
        return sorted(self._handlers)


class _Ctx:
    """The `Context` a handler sees: its request, the buckets, progress, the budget check, sub-requests."""

    def __init__(self, engine: RequestEngine, request: Request) -> None:
        self._engine = engine
        self.request = request
        self.objects = dict(engine.buckets)
        self.http, self.gate, self.artifacts = engine.http, engine.gate, engine.artifacts

    def progress(self, fraction: float, message: str = "") -> None:
        self.request = self._engine._save(self.request.with_progress(fraction, message, self._engine.now()))  # pyright: ignore[reportPrivateUsage]

    def check_budget(self) -> None:
        self._engine.check_budget(self.request)

    def submit(self, spec: RequestSpec) -> Request:
        return self._engine.run_inline(spec, parent=self.request)


class RequestEngine:
    def __init__(
        self,
        *,
        store: RequestStore,
        handlers: HandlerRegistry,
        buckets: Mapping[str, ObjectStore],
        ledger: UsageLedger,
        http: HttpClient,
        gate: Gate,
        budget: Budget | None = None,
        notifier: Notifier | None = None,
        edition: str | None = None,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
        flush: Callable[[], None] = lambda: None,
    ) -> None:
        self.store, self.handlers, self.buckets, self.ledger = store, handlers, dict(buckets), ledger
        self.http, self.gate, self.budget = http, gate, budget
        self.artifacts = ArtifactStore(self.buckets)
        self._notifier, self.edition, self._clock, self._flush_traces = notifier, edition, clock, flush

    def now(self) -> datetime:
        return self._clock()

    def _save(self, request: Request) -> Request:
        self.store.put(request)
        return request

    # -- submit ---------------------------------------------------------------------------------------------------

    def submit(self, spec: RequestSpec, *, dry_run: bool = False, parent: Request | None = None) -> Submission:
        """Create or find the request for `spec`. A satisfied request is returned as it is; a queued, running or
        held one
        is returned without a second; a failed or cancelled one is queued again. A dry run stores nothing."""
        handler = self.handlers.get(spec.kind)
        handler.validate(spec)
        fresh = Request.new(spec, handler.version, self.edition, self.now())
        existing = self.store.get(fresh.urn)
        fresh = fresh.model_copy(update={"parent": parent.urn if parent else None})
        estimate = handler.estimate(spec, _Ctx(self, existing or fresh))
        if dry_run:
            return Submission(
                existing or fresh.model_copy(update={"estimate_usd": estimate.usd, "estimate_note": estimate.note}),
                False,
                estimate,
            )
        if existing is not None:
            if existing.state in (State.FAILED, State.CANCELLED):
                existing = self._save(
                    existing.to(State.QUEUED, self.now(), error=None, error_code=None, held_reason=None)
                )
            return Submission(existing, False, estimate)
        request = fresh.model_copy(
            update={"estimate_usd": estimate.usd, "estimate_note": estimate.note, "traceparent": traceparent()}
        )
        try:
            if spec.budget_usd is not None and estimate.usd > spec.budget_usd:
                raise HeldError(f"estimate {estimate.usd:.4f} USD is over the budget {spec.budget_usd:.4f} USD")
            if self.budget is not None and estimate.usd > 0:
                self.budget.authorise("on_demand", estimate.usd, consumer=spec.requested_by)
        except HeldError as exc:
            request = request.to(State.HELD, self.now(), held_reason=str(exc))
        return Submission(self._save(request), True, estimate)

    def cancel(self, urn: Urn) -> Request:
        request = self._need(urn)
        return self._save(request.to(State.CANCELLED, self.now()))

    def release(self, urn: Urn, *, budget_usd: float | None = None) -> Request:
        """A person lets a held request go: optionally with a new budget (which is not in the key, so nothing else
        changes)."""
        request = self._need(urn)
        spec = request.spec if budget_usd is None else request.spec.model_copy(update={"budget_usd": budget_usd})
        return self._save(request.model_copy(update={"spec": spec}).to(State.QUEUED, self.now(), held_reason=None))

    def get(self, urn: Urn) -> Request | None:
        return self.store.get(urn)

    def _need(self, urn: Urn) -> Request:
        request = self.store.get(urn)
        if request is None:
            raise MinetlError(f"no such request: {urn}")
        return request

    def described(self, request: Request, *, deduped: bool) -> Request:
        """The request as an answer: a deduped or cached answer reports the original cost and a zero marginal cost."""
        if not deduped and request.usage.cache == "miss":
            return request
        usage = request.usage.model_copy(
            update={"marginal_cost_usd": "0", "cache": "deduped" if deduped else request.usage.cache}
        )
        return request.model_copy(update={"usage": usage})

    # -- run ------------------------------------------------------------------------------------------------------

    def check_budget(self, request: Request) -> None:
        budget = request.spec.budget_usd
        if budget is None:
            return
        root = (request.parent or request.urn).id
        spent = self.ledger.spent(str(Urn.parse(f"urn:minetl:request:{root}")))
        if spent > Decimal(str(budget)):
            raise HeldError(f"spent {spent} USD is over the budget {budget} USD", reason="budget")

    def run_pending(self, limit: int | None = None) -> list[Request]:
        """Run queued requests, oldest first, once each. Returns the requests as they ended this pass."""
        queued = sorted(
            (r for r in self.store.all() if r.state is State.QUEUED), key=lambda r: (r.created_at, r.urn.id)
        )
        done = [self._run(r) for r in queued[: limit if limit is not None else len(queued)]]
        self.ledger.flush()
        self._flush_traces()
        return done

    def run_one(self, urn: Urn) -> Request:
        """Run one queued request (retrying a transient failure, as `run_pending` would on its next passes) and no
        other: for a caller that owns the root while it runs, such as `minetl dossier run`."""
        request = self._need(urn)
        for _ in range(MAX_ATTEMPTS):
            if request.state is not State.QUEUED:
                break
            request = self._run(request)
        self.ledger.flush()
        self._flush_traces()
        return request

    def run_inline(self, spec: RequestSpec, *, parent: Request) -> Request:
        sub = self.submit(spec, parent=parent).request
        if sub.state is State.QUEUED:
            sub = self._run(sub)
        return sub

    def wait(self, urn: Urn, *, max_passes: int = 3) -> Request:
        """Local executor: run until the request is terminal or held. (Against the Hub, a poll loop on the record.)"""
        for _ in range(max_passes):
            request = self._need(urn)
            if request.state in TERMINAL or request.state is State.HELD:
                return request
            self.run_pending()
        return self._need(urn)

    def _run(self, request: Request) -> Request:
        handler = self.handlers.get(request.spec.kind)
        request = self._save(request.to(State.RUNNING, self.now()))
        root = request.parent or request.urn
        attribution = Attribution(
            request=str(request.urn),
            root_request=str(root),
            consumer=request.spec.requested_by,
            targets=request.spec.sorted_targets(),
            handler=request.spec.kind,
            edition=request.input_edition,
            source_id=_source_of(request.spec),
        )
        outcome: HandlerResult | None = None
        failure: tuple[State, str, str, str | None] | None = None  # (state, code, message, held reason)
        ctx = _Ctx(self, request)
        with (
            span(f"request {request.spec.kind}", parent=request.traceparent, **{"minetl.request": str(request.urn)}),
            usage_scope(self.ledger, attribution),
        ):
            trace_id, _ = ids_of()
            ctx.request = request = self._save(
                request.model_copy(update={"trace_id": trace_id, "traceparent": traceparent()})
            )
            try:
                outcome = handler.run(request.spec, ctx)
            except HeldError as exc:
                failure = (State.HELD, "held", str(exc), exc.reason)
            except TransientError as exc:
                failure = (
                    State.QUEUED if request.attempts < MAX_ATTEMPTS else State.FAILED,
                    "transient",
                    str(exc),
                    None,
                )
            except RefusedError as exc:
                failure = (State.FAILED, "refused", str(exc), None)
            except UpstreamError as exc:
                failure = (State.FAILED, f"upstream_{exc.status or 'error'}", str(exc), None)
            except ConversionError as exc:
                failure = (State.FAILED, exc.code, str(exc), None)
            except MinetlError as exc:
                failure = (State.FAILED, "error", str(exc), None)
        now = self.now()
        request = ctx.request
        if failure is not None:
            state, code, message, reason = failure
            usage = self._summary(request, now, None)
            request = request.to(state, now, error_code=code, error=message, held_reason=reason, usage=usage)
        else:
            assert outcome is not None
            request = request.model_copy(update={"results": outcome.results})
            usage = self._summary(request, now, outcome)
            request = request.with_progress(1.0, outcome.message or "done", now).to(State.SUCCEEDED, now, usage=usage)
            self._write_prov(request, outcome)
        self._save(request)
        if self._notifier is not None and request.state in (*TERMINAL, State.HELD):
            self._notifier.notify(request, now)
        return request

    def _summary(self, request: Request, now: datetime, outcome: HandlerResult | None) -> UsageSummary:
        in_tree = events_of(self.ledger, str(request.parent or request.urn))
        # a top-level request owns its sub-requests' usage; a sub-request only its own
        events = (
            in_tree if request.parent is None else [e for e in in_tree if e.attribution.request == str(request.urn)]
        )
        cost = sum((Decimal(e.cost) for e in events if e.cost is not None), Decimal(0))
        tokens = {
            m: int(sum(e.quantity for e in events if e.meter == m))
            for m in ("ai.input_tokens", "ai.output_tokens", "ai.cache_read_tokens")
        }
        hit = outcome is not None and outcome.cache == "hit"
        original = Decimal(outcome.original_cost_usd) if hit and outcome and outcome.original_cost_usd else cost
        return UsageSummary(
            calls=int(sum(e.quantity for e in events if e.meter == "http.request")),
            bytes=int(sum(e.quantity for e in events if e.meter == "http.bytes")),
            input_tokens=tokens["ai.input_tokens"],
            output_tokens=tokens["ai.output_tokens"],
            cache_read_tokens=tokens["ai.cache_read_tokens"],
            duration_s=round((now - request.started_at).total_seconds(), 3) if request.started_at else 0.0,
            cost_usd=format(original, "f"),
            marginal_cost_usd="0" if hit else format(cost, "f"),
            cache="hit" if hit else "miss",
        )

    def _write_prov(self, request: Request, outcome: HandlerResult) -> None:
        for result in request.results:
            self.artifacts.write_prov(result, prov_document(request, result, outcome.inputs, outcome.model))


def _source_of(spec: RequestSpec) -> str | None:
    for target in spec.targets:
        if target.kind.value == "document":
            country, scope, dataset, *_ = target.id.split("/")
            return f"{country}_{scope}_{dataset.replace('-', '_')}"
    return None


__all__ = ["HandlerRegistry", "RequestEngine", "Result", "Submission"]
