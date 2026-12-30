"""An endpoint of the compatible protocol, replayed on this machine, and what is ours in reading a batch."""

from __future__ import annotations

import json
import sys
import threading
from collections.abc import Callable, Iterator
from dataclasses import replace
from datetime import UTC, datetime
from decimal import Decimal
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest

from minetl.unify.ask import Asked, ask, lines
from minetl.unify.calls import Call, CallBook
from minetl.unify.names import CallState, Enforced, Look, ProviderName, QuestionKind
from minetl.unify.opening import Opening
from minetl.unify.providers import providers_of
from minetl.unify.providers.api import Api
from minetl.unify.questions import SCHEMAS, blocks, instructions
from minetl.unify.settings import Settings
from minetl.unify.spending import Spending
from minetl.unify.vocabulary import present
from minetl.usage.pricebook import Price, PriceBook
from rebuild.unify.fixtures import ABOUT, CATALOG, SETTINGS, answer, at_every, profiled

pytestmark = pytest.mark.fast
LISTS = present(CATALOG)
MODEL, AT = "local-model", "nearby"
DECLARED = {"revision": "v1", "sha256": "0" * 64}


class Server:
    """A compatible endpoint: it answers each question that is on record, or says what a test puts in its place."""

    def __init__(self, root: Path) -> None:
        self.root, self.url = root, ""
        self.requests: list[tuple[dict[str, str], dict[str, Any]]] = []
        self.text: Callable[[str], str] = str  # what becomes of the answer
        self.finish = "stop"
        self.error: int | None = None  # the code of an error sent within a stream that began with a 200
        self.paths: list[str] = []
        self.model = MODEL
        self.usage: dict[str, Any] | None = {"prompt_tokens": 100, "completion_tokens": 20, "total_tokens": 120}

    def chunks(self, body: dict[str, Any]) -> bytes:
        said = body["messages"][-1]["content"]
        asked = [c for c in CallBook(self.root).calls if c.state == CallState.ASKED]
        call = next(c for c in asked if "".join(blocks(c.question)) == said)
        head = {"id": "chatcmpl-1", "object": "chat.completion.chunk", "created": 1, "model": self.model}
        text = self.text(json.dumps(answer(call.question)))
        delta = {"index": 0, "delta": {"role": "assistant", "content": text}, "finish_reason": None}
        found: list[dict[str, Any]] = [{**head, "choices": [delta]}]
        found += [{**head, "choices": [{"index": 0, "delta": {}, "finish_reason": self.finish}], "provider": "Some"}]
        if self.usage:
            found += [{**head, "choices": [], "usage": self.usage}]
        return b"".join(f"data: {json.dumps(c)}\n\n".encode() for c in found) + b"data: [DONE]\n\n"


@pytest.fixture
def server(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Server]:
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path.parent / f"{tmp_path.name}-state"))
    made = Server(tmp_path)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None: ...

        def do_POST(self) -> None:
            body = json.loads(self.rfile.read(int(self.headers["content-length"])))
            made.requests.append(({k.lower(): v for k, v in self.headers.items()}, body))
            made.paths.append(self.path)
            content = made.chunks(body)
            if made.error:
                said = {"error": {"code": made.error, "message": "m"}}
                content = f"data: {json.dumps(said)}\n\n".encode()
            self.send_response(200)
            self.send_header("content-type", "text/event-stream")
            self.send_header("content-length", str(len(content)))
            self.end_headers()
            self.wfile.write(content)

    listening = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    made.url = f"http://127.0.0.1:{listening.server_port}/v1"
    threading.Thread(target=listening.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()
    yield made
    listening.shutdown()
    listening.server_close()


def _settings(server: Server, **said: Any) -> Settings:
    raw = SETTINGS.model_dump(exclude_unset=True)
    endpoint = {"provider": "openai", "address": server.url, "key_env": None, "timeout_s": 10, **said}
    route = {"endpoint": AT, "model": MODEL, "max_tokens": 2000, **DECLARED}
    raw["endpoints"] = {**raw["endpoints"], AT: endpoint}
    raw["questions"] = {str(kind): {"first": route, "second": route} for kind in QuestionKind}
    return Settings.model_validate(raw)


def _prices(usd: float) -> PriceBook:
    rows = [Price(meter=m, endpoint=AT, model=MODEL, per=1e6, usd=usd) for m in ("ai.input_tokens", "ai.output_tokens")]
    return PriceBook(version="t", prices=tuple(rows))


def _ask(server: Server, usd: float = 0, **said: Any) -> Asked:
    settings = _settings(server, **said)
    provider = Api(settings, _prices(usd), AT)
    return ask(
        profiled(server.root),
        ABOUT,
        LISTS,
        settings,
        at_every(settings, provider),
        CallBook(server.root),
        lambda _: None,
    )


@pytest.mark.parametrize("enforced", list(Enforced))
def test_an_answer_comes_back_however_much_the_endpoint_enforces(server: Server, enforced: Enforced) -> None:
    done = _ask(server, answers=enforced)
    assert (done.taken, done.stopped) == (2, None)
    headers, body = server.requests[0]
    assert "authorization" not in headers and "openai-organization" not in headers
    assert body["max_tokens"] == 2000 and "max_completion_tokens" not in body and "tools" not in body
    system = body["messages"][0]["content"]
    schema = json.dumps(SCHEMAS[QuestionKind.VOCABULARY])
    assert (schema in system) is (enforced != Enforced.SCHEMA)
    said = body.get("response_format")
    match enforced:
        case Enforced.SCHEMA:
            assert said and said["json_schema"]["schema"] == SCHEMAS[QuestionKind.VOCABULARY]
        case Enforced.NONE:
            assert said is None
    call = CallBook(server.root).calls[0]
    assert (call.provider, call.endpoint, call.cost_usd) == (ProviderName.OPENAI, AT, Decimal(0))


@pytest.mark.parametrize("enforced", list(Enforced))
def test_an_answer_that_breaks_its_schema_is_refused_with_a_reason(server: Server, enforced: Enforced) -> None:
    server.text = lambda text: json.dumps({**json.loads(text), "columns": "none"})
    done = _ask(server, answers=enforced)
    assert (done.taken, done.refused) == (0, 2)
    assert all(c.state == CallState.INVALID and c.reason for c in CallBook(server.root).calls)


def test_what_costs_nothing_takes_no_lock_and_needs_no_ledger(server: Server) -> None:
    provider = Api(_settings(server), _prices(0), AT)
    assert not provider.is_paid
    with Spending.held(SETTINGS.cap, CallBook(server.root)):  # another paid run holds it
        assert _ask(server).taken == 2
    assert Api(_settings(server), _prices(1), AT).is_paid


def test_a_model_with_no_price_at_its_endpoint_is_not_asked(server: Server) -> None:
    settings = _settings(server)
    provider = Api(settings, PriceBook(version="t"), AT)
    done = ask(
        profiled(server.root),
        ABOUT,
        LISTS,
        settings,
        at_every(settings, provider),
        CallBook(server.root),
        lambda _: None,
    )
    assert done.stopped and "no price" in done.stopped
    assert not server.requests and not CallBook(server.root).path.exists()


def _most(root: Path) -> Decimal:
    """The most that one call can cost at 1 USD a million tokens in and out, room for 2,000 of which are out."""
    first = CallBook(root).calls[0]
    lists, evidence = blocks(first.question)
    return Decimal(len((lists + evidence).encode()) + 2000) / 1_000_000


def test_what_a_reply_says_was_used_replaces_the_most(server: Server) -> None:
    _ask(server, usd=1)
    call = CallBook(server.root).calls[0]
    assert (call.input_tokens, call.output_tokens, call.cost_usd) == (100, 20, Decimal("0.00012"))


def test_a_priced_call_with_no_count_stays_at_the_most(server: Server) -> None:
    server.usage = None
    _ask(server, usd=1)
    call = CallBook(server.root).calls[0]
    assert call.state == CallState.ANSWERED and call.input_tokens is None and call.output_tokens is None
    assert call.cost_usd and call.cost_usd > _most(server.root)


def test_a_filtered_reply_is_a_refusal_with_its_cost_and_is_not_asked_again_in_the_run(server: Server) -> None:
    server.finish = "content_filter"
    _ask(server, usd=1)
    calls = CallBook(server.root).calls
    assert [c.state for c in calls] == [CallState.DECLINED] * 2 == [CallState.DECLINED] * len(server.requests)
    assert calls[0].reason == "content_filter" and calls[0].cost_usd == Decimal("0.00012")


def test_a_reply_cut_at_its_length_is_tried_once_more_with_twice_the_room(server: Server) -> None:
    server.finish = "length"
    for _ in range(SETTINGS.tries + 1):
        _ask(server)
    assert [c.state for c in CallBook(server.root).calls] == [CallState.CUT_SHORT] * 4
    assert sorted(body["max_tokens"] for _, body in server.requests) == [2000, 2000, 4000, 4000]


@pytest.mark.parametrize("named", ["another-model", f"{MODEL}-mini"])
def test_a_reply_of_another_model_is_recorded_and_not_used(server: Server, named: str) -> None:
    server.model = named
    assert _ask(server).taken == 0
    call = CallBook(server.root).calls[0]
    assert (call.state, call.model, call.replied, call.answer) == (CallState.INVALID, MODEL, named, None)


def test_a_dated_release_of_the_model_is_the_model(server: Server) -> None:
    server.model = f"{MODEL}-2026-12-01"
    assert _ask(server).taken == 2
    call = CallBook(server.root).calls[0]
    assert (call.model, call.replied) == (MODEL, f"{MODEL}-2026-12-01")


@pytest.mark.parametrize("text", ["shaft depth", "глубина ствола", "竖井深度", "عمق البئر", "⛏️🪨📏"])
def test_the_most_is_never_under_what_a_reply_can_report_in_any_script(tmp_path: Path, text: str) -> None:
    """A token is at least a byte: the most that a tokenizer can count of a prompt is its length in bytes."""
    server = Server(tmp_path)
    server.url = "http://127.0.0.1:9/v1"
    provider = Api(_settings(server), _prices(1), AT)
    columns = [replace(c, name=f"{c.name} {text * 5}") for c in profiled(tmp_path)]
    question = Opening(columns, ABOUT, LISTS, _settings(server), ()).questions()[0]
    call = Call(
        id="x", key=question.key, kind=question.kind, version=question.version, look=question.look,
        covers=question.covers, shown=question.shown, provider=ProviderName.OPENAI, endpoint=AT, model=MODEL,
        max_tokens=2000, asked_at=datetime.now(UTC),
    )  # fmt: skip
    lists, evidence = blocks(call.question)
    sent = len((lists + evidence + instructions(call.kind)).encode())
    assert provider.most(call) >= Decimal(sent + 2000) / 1_000_000


@pytest.mark.parametrize("cap", ["once_usd", "month_usd"])
def test_with_no_cap_left_nothing_is_sent(server: Server, cap: str) -> None:
    settings = _settings(server)
    settings = settings.model_copy(update={"cap": settings.cap.model_copy(update={cap: 0.000001})})
    provider = Api(settings, _prices(1), AT)
    done = ask(
        profiled(server.root),
        ABOUT,
        LISTS,
        settings,
        at_every(settings, provider),
        CallBook(server.root),
        lambda _: None,
    )
    assert done.stopped and cap in done.stopped and not server.requests


@pytest.mark.parametrize("enforced", [Enforced.SCHEMA, Enforced.NONE])
def test_the_record_of_a_call_leads_to_the_model_that_answered(server: Server, enforced: Enforced) -> None:
    _ask(server, answers=enforced, extra={"route": "cheapest"})
    call = CallBook(server.root).calls[0]
    assert (call.provider, call.endpoint, call.host) == (ProviderName.OPENAI, AT, "127.0.0.1")
    assert (call.model, call.replied, call.reply_id) == (MODEL, MODEL, "chatcmpl-1")
    assert (call.max_tokens, call.extra, call.enforced) == (2000, {"route": "cheapest"}, enforced == Enforced.SCHEMA)
    assert call.reply_said and call.reply_said["finish_reason"] == "stop"
    assert server.requests[0][1]["route"] == "cheapest"


def test_each_kind_reaches_its_own_endpoint_and_no_other_and_the_caps_count_both(server: Server) -> None:
    settings = _settings(server)
    far = settings.endpoints[AT].model_copy(
        update={"address": f"{server.url}/far"}
    )  # one listener, told apart by the path
    routes = dict(settings.questions)
    change = routes[QuestionKind.CHANGE]
    routes[QuestionKind.CHANGE] = change.model_copy(
        update={
            "first": change.first.model_copy(update={"endpoint": "far"}),
            "second": change.first.model_copy(update={"endpoint": "far"}),
        }
    )
    settings = settings.model_copy(update={"endpoints": {**settings.endpoints, "far": far}, "questions": routes})
    rows = _prices(1).prices
    prices = PriceBook(version="t", prices=(*rows, *(r.model_copy(update={"endpoint": "far"}) for r in rows)))
    providers = {name: Api(settings, prices, name) for name in (AT, "far")}

    def run() -> Asked:
        return ask(profiled(server.root), ABOUT, LISTS, settings, providers, CallBook(server.root), lambda _: None)

    run()  # the vocabulary; then what its answers open
    done = run()
    calls = CallBook(server.root).calls
    assert {(c.kind, c.endpoint) for c in calls} == {(QuestionKind.VOCABULARY, AT), (QuestionKind.CHANGE, "far")}
    assert ["/far/" in path for path in server.paths] == [c.endpoint == "far" for c in calls]
    assert done.spent == sum(c.cost_usd for c in calls) > 0
    shown = lines(done, settings)
    assert f"route vocabulary/first: {AT} {MODEL}" in shown and f"route change/second: far {MODEL}" in shown


@pytest.mark.parametrize("code", [429, 400])
def test_an_error_within_a_stream_is_not_taken_to_be_free(server: Server, code: int) -> None:
    server.error = code
    _ask(server, usd=1)
    call = CallBook(server.root).calls[0]
    assert call.state == CallState.BROKEN and call.cost_usd > 0


def test_only_an_endpoint_that_a_route_or_a_waiting_call_names_is_built(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name in ("openai", "pydantic_ai"):
        monkeypatch.setitem(sys.modules, name, None)
    monkeypatch.delitem(sys.modules, "minetl.unify.providers.api", raising=False)
    providers = providers_of(SETTINGS, CATALOG, tmp_path / "pack")
    assert set(providers) == {"session"}
    book = CallBook(tmp_path / "store")
    assert ask(profiled(tmp_path), ABOUT, LISTS, SETTINGS, providers, book, lambda _: None).waiting


def test_an_endpoint_where_a_call_waits_is_built_though_no_route_names_it(tmp_path: Path) -> None:
    waiting = Call(
        id="x", key="k", kind=QuestionKind.VOCABULARY, version=1, look=Look.FIRST, covers=("a",), shown={},
        provider=ProviderName.ANTHROPIC, endpoint="claude", state=CallState.ASKED, asked_at=datetime.now(UTC),
    )  # fmt: skip
    assert set(providers_of(SETTINGS, CATALOG, tmp_path / "pack", [waiting])) == {"session", "claude"}


def test_tries_at_one_endpoint_do_not_rest_a_question_at_another(server: Server) -> None:
    server.text = lambda _: "no"
    for _ in range(SETTINGS.tries + 1):
        _ask(server)
    settings = _settings(server)
    moved = {
        kind: asking.model_copy(
            update={
                "first": asking.first.model_copy(update={"endpoint": "far"}),
                "second": asking.first.model_copy(update={"endpoint": "far"}),
            }
        )
        for kind, asking in settings.questions.items()
    }
    update = {"endpoints": {**settings.endpoints, "far": settings.endpoints[AT]}, "questions": moved}
    at_far = settings.model_copy(update=update)
    open_there = Opening(profiled(server.root), ABOUT, LISTS, at_far, CallBook(server.root).calls).questions()
    assert not Opening(profiled(server.root), ABOUT, LISTS, settings, CallBook(server.root).calls).questions()
    assert open_there


def test_a_cache_write_price_of_a_compatible_endpoint_is_held(server: Server) -> None:
    rows = (*_prices(1).prices, Price(meter="ai.cache_write_tokens", endpoint=AT, model=MODEL, per=1e6, usd=5))
    provider = Api(_settings(server), PriceBook(version="t", prices=rows), AT)
    done = ask(
        profiled(server.root), ABOUT, LISTS, _settings(server), at_every(_settings(server), provider),
        CallBook(server.root), lambda _: None,
    )  # fmt: skip
    assert done.taken == 2
    CallBook(server.root)
    server.usage = None
    held = provider.most(CallBook(server.root).calls[0])
    lists, evidence = blocks(CallBook(server.root).calls[0].question)
    assert held > 5 * Decimal(len((lists + evidence).encode())) / 1_000_000
    free = (*_prices(0).prices, rows[-1])
    assert Api(_settings(server), PriceBook(version="t", prices=free), AT).is_paid


def test_a_reply_of_another_model_is_booked_at_no_less_than_was_held(server: Server) -> None:
    server.model = "another-model"
    _ask(server, usd=1)
    assert CallBook(server.root).calls[0].cost_usd > _most(server.root)


@pytest.mark.parametrize("key", ["models", "tools", "plugins", "service_tier"])
def test_extra_cannot_change_who_answers_or_what_it_costs(server: Server, key: str) -> None:
    with pytest.raises(ValueError, match=key):
        _settings(server, extra={key: "x"})


def test_a_question_of_the_shipped_size_fits_where_bytes_are_counted() -> None:
    assert SETTINGS.max_input_tokens == 90_000


@pytest.mark.parametrize("missing", ["revision", "sha256"])
def test_a_route_over_plain_http_names_its_models_revision_and_file(server: Server, missing: str) -> None:
    raw = _settings(server).model_dump(exclude_unset=True)
    del raw["questions"][QuestionKind.VOCABULARY]["first"][missing]
    with pytest.raises(ValueError, match="revision and sha256"):
        Settings.model_validate(raw)


def test_the_record_of_a_call_has_the_revision_and_the_file(server: Server) -> None:
    _ask(server)
    call = CallBook(server.root).calls[0]
    assert (call.revision, call.sha256) == ("v1", "0" * 64)
