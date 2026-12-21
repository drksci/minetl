"""The generic request mechanism: idempotency, the state machine, handlers, ledger, roll-ups, tracing, renditions,
answers."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pyarrow as pa
import pytest

from minetl.core.arrow import parquet_bytes, read_parquet_bytes
from minetl.core.errors import HeldError, NotAcceptableError, RefusedError, StoreConflictError, TransientError
from minetl.core.ids import Urn
from minetl.core.paths import DERIVED, OPS, ORIGINALS, SOURCES
from minetl.core.results import Result
from minetl.core.status import Destination
from minetl.core.telemetry import emit, parse_traceparent, span, traceparent
from minetl.publish.artifacts import ArtifactStore
from minetl.publish.stores import LocalObjectStore
from minetl.requests.answers import artifact_answer, request_answer
from minetl.requests.converters import PARQUET, default_registry
from minetl.requests.engine import HandlerRegistry, RequestEngine
from minetl.requests.handlers.facet_run import FacetRunHandler
from minetl.requests.handlers.rendition_build import RenditionHandler, rendition_spec
from minetl.requests.index import build_index
from minetl.requests.model import IllegalTransition, Request, RequestSpec, State, request_key
from minetl.requests.notify import WebhookNotifier, sign, verify
from minetl.requests.ports import Context, Estimate, HandlerResult
from minetl.requests.prov import prov_document
from minetl.requests.renditions import negotiate
from minetl.requests.store import ObjectRequestStore
from minetl.usage import tracing
from minetl.usage.ledger import UsageLedger, read_ledger
from minetl.usage.pricebook import PriceBook
from minetl.usage.rollup import rollup, total_cost

NOW = datetime(2026, 12, 22, 9, 0, tzinfo=UTC)
PRICES = PriceBook(
    version="t1",
    prices=(
        {"meter": "ai.input_tokens", "model": "m", "per": 1000, "usd": 2.0},  # pyright: ignore[reportArgumentType]
        {"meter": "http.request", "per": 1, "usd": 0},
    ),
)  # pyright: ignore[reportArgumentType]
T1 = Urn.parse("urn:minetl:site:av7mt7wmsc")


class Gate:
    policy_sha256 = "t"

    def destination(self, item: object) -> Destination:
        return Destination.PUBLIC


class NoHttp:
    """The engine's HTTP port for tests that make no call."""

    def get(self, *args: Any, **kwargs: Any) -> Any:
        raise AssertionError("unexpected http.get")

    def post(self, *args: Any, **kwargs: Any) -> Any:
        raise AssertionError("unexpected http.post")

    def stats(self) -> Any:
        return {}


class Behave:
    """A handler whose behaviour a test sets: the generic seam the real handlers sit behind."""

    kind = "test.work"
    version = "1"

    def __init__(self) -> None:
        self.calls = 0
        self.raises: Exception | None = None
        self.tokens = 0
        self.estimate_usd = 0.0
        self.sub: RequestSpec | None = None

    def validate(self, spec: RequestSpec) -> None: ...

    def estimate(self, spec: RequestSpec, ctx: Context) -> Estimate:
        return Estimate(usd=self.estimate_usd)

    def run(self, spec: RequestSpec, ctx: Context) -> HandlerResult:
        self.calls += 1
        if self.raises:
            raise self.raises
        emit("ai.input_tokens", self.tokens, "token", model="m")
        emit("http.request", 1, "request")
        if self.sub is not None:
            ctx.submit(self.sub)
        ctx.check_budget()
        return HandlerResult(results=(Result(urn=T1, role="rows"),))


def make(tmp_path: Path) -> tuple[RequestEngine, Behave, dict[str, LocalObjectStore]]:
    buckets = {n: LocalObjectStore(tmp_path / n) for n in (ORIGINALS, OPS, SOURCES, DERIVED)}
    handler = Behave()
    registry = HandlerRegistry()
    registry.register(handler)
    registry.register(FacetRunHandler())
    ledger = UsageLedger(buckets[OPS], PRICES, run_id="r1", now=lambda: NOW)
    engine = RequestEngine(
        store=ObjectRequestStore(buckets[OPS]),
        handlers=registry,
        buckets=buckets,
        ledger=ledger,
        http=NoHttp(),
        gate=Gate(),
        clock=lambda: NOW,
    )  # pyright: ignore[reportArgumentType]
    return engine, handler, buckets  # pyright: ignore[reportReturnType]


def spec(**kw: Any) -> RequestSpec:
    return RequestSpec(kind="test.work", targets=(T1,), **kw)


def test_idempotency_key_ignores_who_asks_and_the_budget() -> None:
    a = request_key(spec(requested_by="a", budget_usd=1), "1", None)
    assert a == request_key(spec(requested_by="b", budget_usd=9), "1", None)
    assert a != request_key(spec(params={"x": 1}), "1", None)
    assert a != request_key(spec(), "2", None)
    assert a != request_key(spec(), "1", "2026-12-21.1")


def test_state_machine_refuses_illegal_moves() -> None:
    r = Request.new(spec(), "1", None, NOW)
    with pytest.raises(IllegalTransition):
        r.to(State.SUCCEEDED, NOW)
    assert r.to(State.RUNNING, NOW).attempts == 1


def test_same_request_runs_once_and_a_repeat_is_deduped(tmp_path: Path) -> None:
    engine, handler, _ = make(tmp_path)
    first = engine.submit(spec())
    assert first.created
    done = engine.wait(first.request.urn)
    assert done.state is State.SUCCEEDED and handler.calls == 1
    again = engine.submit(spec(requested_by="someone else"))
    assert not again.created and again.request.state is State.SUCCEEDED
    assert engine.described(again.request, deduped=True).usage.cache == "deduped"
    assert handler.calls == 1


def test_dry_run_stores_nothing_and_budget_holds(tmp_path: Path) -> None:
    engine, handler, _ = make(tmp_path)
    handler.estimate_usd = 2.0
    dry = engine.submit(spec(), dry_run=True)
    assert dry.estimate and dry.estimate.usd == 2.0 and engine.get(dry.request.urn) is None
    held = engine.submit(spec(budget_usd=0.5)).request
    assert held.state is State.HELD and handler.calls == 0
    released = engine.release(held.urn, budget_usd=5.0)
    assert released.state is State.QUEUED
    assert engine.wait(held.urn).state is State.SUCCEEDED


def test_errors_map_to_states(tmp_path: Path) -> None:
    engine, handler, _ = make(tmp_path)
    handler.raises = RefusedError("403")
    assert engine.wait(engine.submit(spec()).request.urn).error_code == "refused"
    handler.raises = HeldError("licence", reason="licence")
    r = engine.submit(spec(params={"n": 2})).request
    assert engine.wait(r.urn).state is State.HELD
    handler.raises = TransientError("down")
    t = engine.submit(spec(params={"n": 3})).request
    engine.run_pending()
    assert engine.get(t.urn).state is State.QUEUED  # type: ignore[union-attr]
    for _ in range(3):
        engine.run_pending()
    assert engine.get(t.urn).state is State.FAILED  # type: ignore[union-attr]
    assert engine.submit(spec(params={"n": 3})).request.state is State.QUEUED  # failed: submitted again, queued again


def test_usage_is_priced_from_the_book_and_rolls_up_with_sub_requests(tmp_path: Path) -> None:
    engine, handler, buckets = make(tmp_path)
    handler.tokens = 500
    handler.sub = RequestSpec(kind="test.work", targets=(Urn.parse("urn:minetl:site:other"),))
    done = engine.wait(engine.submit(spec()).request.urn)
    ledger = read_ledger(buckets[OPS])
    assert ledger.num_rows >= 4
    cost, unpriced = total_cost(ledger, str(done.urn))
    # parent 500 tokens + the sub-request's 500 tokens, at 2.0 per 1000
    assert float(cost) == pytest.approx(2.0) and unpriced == 0
    assert done.usage.input_tokens == 1000 and float(done.usage.cost_usd) == pytest.approx(2.0)
    by_handler = rollup(ledger, "handler")
    assert {r["group"] for r in by_handler} == {"test.work"}
    assert rollup(ledger, "site")  # per site, from the targets


def test_unpriced_meters_are_kept_not_guessed(tmp_path: Path) -> None:
    store = LocalObjectStore(tmp_path)
    ledger = UsageLedger(store, PRICES, run_id="r", now=lambda: NOW)
    from minetl.core.telemetry import usage_scope

    with usage_scope(ledger):
        emit("job.cpu_seconds", 10, "second", model="cpu-basic")
    ledger.flush()
    row = rollup(read_ledger(store), "meter")[0]
    assert row["cost"] is None and row["unpriced"] == 1


def test_ledger_parts_are_append_only(tmp_path: Path) -> None:
    store = LocalObjectStore(tmp_path)
    one = UsageLedger(store, PRICES, run_id="r", now=lambda: NOW)
    from minetl.core.telemetry import usage_scope

    with usage_scope(one):
        emit("http.request", 1, "request")
    one.flush()
    clash = UsageLedger(store, PRICES, run_id="r", now=lambda: NOW)
    with usage_scope(clash):
        emit("http.request", 1, "request")
    with pytest.raises(StoreConflictError):
        clash.flush()


def test_spans_are_exported_and_traceparent_roundtrips(tmp_path: Path) -> None:
    store = LocalObjectStore(tmp_path)
    exporter = tracing.install(store, "run")
    with span("outer") as _:
        header = traceparent()
        with span("inner"):
            pass
    assert header and parse_traceparent(header) is not None
    assert parse_traceparent("00-" + "0" * 32 + "-" + "0" * 16 + "-01") is None
    path = exporter.flush()
    assert path is not None
    rows = read_parquet_bytes(store.get(path) or b"").to_pylist()
    names = {r["name"] for r in rows}
    assert {"outer", "inner"} <= names
    inner = next(r for r in rows if r["name"] == "inner")
    assert inner["parent_span_id"] and inner["trace_id"] == header.split("-")[1]


def test_webhook_is_signed_and_sent_by_the_one_client() -> None:
    from minetl.core.http import HttpResponse
    from minetl.requests.model import Callback

    sent: list[tuple[str, bytes, dict[str, str]]] = []

    class Http:
        def post(self, url: str, body: bytes, headers: Any = None) -> HttpResponse:
            sent.append((url, body, dict(headers or {})))
            return HttpResponse(200, {}, b"")

    notifier = WebhookNotifier({"default": b"k"}, Http())  # pyright: ignore[reportArgumentType]
    request = Request.new(spec(callback=Callback(url="https://example.test/hook")), "1", None, NOW)  # pyright: ignore[reportArgumentType]
    assert notifier.notify(request, NOW)
    assert len(sent) == 1
    assert verify(b"k", sent[0][1], sent[0][2]["X-Minetl-Signature"]) and not verify(b"x", sent[0][1], sign(b"k", b"z"))


def test_prov_names_activity_inputs_and_no_consumer() -> None:
    request = Request.new(spec(requested_by="secret-consumer"), "1", None, NOW).to(State.RUNNING, NOW)
    result = Result(urn=Urn.parse("urn:minetl:original:sha256/ab"), sha256="ab", media_type="text/plain", bytes=3)
    doc = prov_document(request, result, ((T1, "cd"),), "claude-sonnet-5-5")
    assert str(request.urn) in doc["activity"] and doc["used"] and doc["wasDerivedFrom"]
    assert "urn:minetl:model:claude-sonnet-5-5" in doc["agent"]
    assert "secret-consumer" not in json.dumps(doc)


def test_content_negotiation() -> None:
    avail = ["application/pdf", "text/plain", "text/markdown", "application/json"]
    assert negotiate("text/markdown, text/plain;q=0.5", avail) == "text/markdown"
    assert negotiate("text/*", avail) == "text/plain"
    assert negotiate("application/json;q=0.1, text/plain;q=0.9", avail) == "text/plain"
    assert negotiate("text/html", avail, fmt="md") == "text/markdown"  # ?format= wins
    assert negotiate(None, avail) == "application/pdf"
    assert negotiate("*/*", avail, fmt="original", original="application/pdf") == "application/pdf"
    with pytest.raises(NotAcceptableError):
        negotiate("image/png", avail)


def test_answers_303_202_406() -> None:
    kw = dict(
        original_media_type="application/pdf",
        url_of={"application/pdf": "https://hub/x.pdf"},
        request_url="/requests/r",
    )
    stored, builds = ["application/pdf"], ["text/plain"]
    assert artifact_answer(stored=stored, renditions=builds, accept="application/pdf", fmt=None, **kw).status == 303  # pyright: ignore[reportArgumentType]
    a = artifact_answer(stored=stored, renditions=builds, accept="text/plain", fmt=None, **kw)  # pyright: ignore[reportArgumentType]
    assert a.status == 202 and a.location == "/requests/r" and a.retry_after
    assert artifact_answer(stored=stored, renditions=builds, accept="image/png", fmt=None, **kw).status == 406  # pyright: ignore[reportArgumentType]
    assert request_answer(None).status == 404


def test_rendition_is_an_idempotent_request(tmp_path: Path) -> None:
    engine, _, buckets = make(tmp_path)
    engine.handlers.register(RenditionHandler(default_registry()))
    table = pa.Table.from_pylist([{"a": 1, "b": "x"}, {"a": 2, "b": "y"}])
    stored = ArtifactStore(buckets).put(
        parquet_bytes(table, {}),
        product="p",
        media_type=PARQUET,
        ext="parquet",
        destination=Destination.PUBLIC,
    )
    sha = stored.sha256 or ""
    spec_csv = rendition_spec(sha, PARQUET, "text/csv")
    first = engine.wait(engine.submit(spec_csv).request.urn)
    assert first.state is State.SUCCEEDED and first.results[0].media_type == "text/csv"
    csv_path = (first.results[0].store or "").split(":", 1)[1]
    assert (buckets[ORIGINALS].get(csv_path) or b"").startswith(b'"a","b"')
    assert not engine.submit(spec_csv).created
    as_json = engine.wait(engine.submit(rendition_spec(sha, PARQUET, "application/json")).request.urn)
    json_path = (as_json.results[0].store or "").split(":", 1)[1]
    assert json.loads(buckets[ORIGINALS].get(json_path) or b"")["count"] == 2
    sidecar = [p for p in buckets[ORIGINALS].list("renditions") if p.endswith(".prov.json")]
    assert sidecar


def test_document_renditions_text_markdown_json() -> None:
    reg = default_registry()
    text = b"Vulcan shaft 453 m deep"
    md = reg.find("text/plain", "text/markdown").convert(text, "text/plain")  # type: ignore[union-attr]
    assert md.startswith(b"<!-- page 1 -->") and b"453" in md
    parts = json.loads(reg.find("text/plain", "application/json").convert(text, "text/plain").decode())  # type: ignore[union-attr]
    assert parts["pages"] == 1 and parts["parts"][0]["page"] == 1
    assert reg.find("text/plain", "text/plain") is None and "text/markdown" in reg.targets("text/plain")


def test_facet_run_is_held_until_a_runner_is_wired(tmp_path: Path) -> None:
    engine, _, _ = make(tmp_path)
    s = RequestSpec(
        kind="facet.run", targets=(T1,), params={"facets": ["urn:minetl:facet:workings/workings-from-documents"]}
    )
    done = engine.wait(engine.submit(s).request.urn)
    assert done.state is State.HELD and done.held_reason == "not_wired"


def test_index_has_a_row_per_target_and_no_consumer(tmp_path: Path) -> None:
    engine, _, _ = make(tmp_path)
    engine.wait(engine.submit(spec(requested_by="private-name")).request.urn)
    table = build_index(engine.store.all())
    assert table.column("target").to_pylist() == [str(T1)] and "requested_by" not in table.column_names
