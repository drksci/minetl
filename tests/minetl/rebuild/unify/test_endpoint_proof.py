"""The proof of `model-endpoint` 1.0: Pydantic AI's slim package can stand behind our port.

One test or more for each line of the pass list, named `test_line_<n>_...`. The library's own model classes are used
over a client that we build, against an endpoint in this process that replays the vendors' documented replies, and every
assertion about a request is on what arrived there. No product code is added: the client below is what an adapter would
build. A newer release of the library is taken only when these still pass.
"""

from __future__ import annotations

import asyncio
import json
import os
import socket
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Iterator, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, cast

import anthropic
import httpx2
import openai
import pytest
from pydantic import TypeAdapter
from pydantic_ai import direct
from pydantic_ai.exceptions import ModelAPIError, ModelHTTPError
from pydantic_ai.messages import CachePoint, ModelMessage, ModelRequest, ModelResponse, TextPart, UserPromptPart
from pydantic_ai.models import Model, ModelRequestParameters
from pydantic_ai.models.anthropic import AnthropicModel, AnthropicModelSettings
from pydantic_ai.models.batch import Batch, BatchRequest
from pydantic_ai.models.function import AgentInfo, FunctionModel
from pydantic_ai.models.openai import OpenAIChatModel, OpenAIChatModelSettings
from pydantic_ai.output import OutputObjectDefinition
from pydantic_ai.providers.anthropic import AnthropicProvider
from pydantic_ai.providers.openai import OpenAIProvider

from minetl.unify.ask import ask
from minetl.unify.calls import Call, CallBook
from minetl.unify.names import Effort
from minetl.unify.providers.anthropic import Anthropic
from minetl.unify.providers.api import SchemaError, check_schemas, enforced
from minetl.unify.questions import SCHEMAS, blocks, instructions
from minetl.unify.vocabulary import present
from minetl.usage.pricebook import PriceBook
from rebuild.unify.fixtures import ABOUT, CATALOG, SETTINGS, Answering, profiled

pytestmark = pytest.mark.fast

CLAUDE, LOCAL = "claude-haiku-5-5", "local-model"
KEY = "the-key-of-the-endpoint"
MAX_TOKENS = 32_000
SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {"meaning": {"type": "string"}},
    "required": ["meaning"],
    "additionalProperties": False,
}
ANSWER, CUT = '{"meaning": "key"}', '{"meaning": "k'


# ---- the endpoint


@dataclass
class Sent:
    method: str
    path: str
    headers: dict[str, str]  # names in lower case
    raw: bytes

    @property
    def body(self) -> dict[str, Any]:
        return json.loads(self.raw)


@dataclass
class Reply:
    body: bytes = b""
    status: int = 200
    kind: str = "application/json"
    headers: tuple[tuple[str, str], ...] = ()
    drop: bool = False  # close the connection with nothing said
    wait_s: float = 0


def said(value: Any, **more: Any) -> Reply:
    return Reply(json.dumps(value).encode(), **more)


class Endpoint:
    """Replays `replies` in turn, the last one again and again, and keeps every request as it arrived."""

    def __init__(self) -> None:
        self.replies: list[Reply | Callable[[Sent], Reply]] = []
        self.requests: list[Sent] = []
        endpoint = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: Any) -> None: ...

            def do_POST(self) -> None:
                raw = self.rfile.read(int(self.headers.get("content-length") or 0))
                headers = {k.lower(): v for k, v in self.headers.items()}
                sent = Sent(self.command, self.path, headers, raw)
                endpoint.requests.append(sent)
                found = endpoint.replies[min(len(endpoint.requests), len(endpoint.replies)) - 1]
                reply = found(sent) if callable(found) else found
                time.sleep(reply.wait_s)
                if reply.drop:
                    self.close_connection = True
                    return
                self.send_response(reply.status)
                self.send_header("content-type", reply.kind)
                self.send_header("content-length", str(len(reply.body)))
                for name, value in reply.headers:
                    self.send_header(name, value)
                self.end_headers()
                self.wfile.write(reply.body)

            do_GET = do_POST

        class Server(ThreadingHTTPServer):
            def handle_error(self, request: Any, client_address: Any) -> None: ...  # a client that gave up waiting

        self._server = Server(("127.0.0.1", 0), Handler)
        self.port = self._server.server_address[1]
        self.url = f"http://127.0.0.1:{self.port}"
        threading.Thread(target=self._server.serve_forever, args=(0.02,), daemon=True).start()

    def close(self) -> None:
        self._server.shutdown()
        self._server.server_close()


class Sockets:
    """Refuses, and notes, every connection and look-up but to the ports of this test's endpoints."""

    def __init__(self) -> None:
        self.ports: set[int] = set()
        self.refused: list[str] = []
        self.opened: list[int] = []

    def install(self, patch: Callable[[Any, str, Any], None]) -> None:
        connect, connect_ex, look_up = socket.socket.connect, socket.socket.connect_ex, socket.getaddrinfo

        def check(address: Any) -> None:
            found = cast("tuple[Any, ...]", address) if isinstance(address, tuple) else ()
            if found and found[0] == "127.0.0.1" and found[1] in self.ports:
                self.opened.append(found[1])
                return
            self.refused.append(f"connect {address}")
            raise OSError(f"refused in this test: {address}")

        def guarded_connect(sock: socket.socket, address: Any) -> None:
            check(address)
            return connect(sock, address)

        def guarded_connect_ex(sock: socket.socket, address: Any) -> int:
            check(address)
            return connect_ex(sock, address)

        def guarded_look_up(host: Any, *args: Any, **kwargs: Any) -> Any:
            if host not in ("127.0.0.1", b"127.0.0.1"):
                self.refused.append(f"look-up {host}")
                raise OSError(f"refused in this test: {host}")
            return look_up(host, *args, **kwargs)

        def guarded_send_to(sock: socket.socket, *args: Any) -> int:
            self.refused.append(f"datagram {args[-1]}")
            raise OSError("refused in this test: a datagram")

        patch(socket.socket, "connect", guarded_connect)
        patch(socket.socket, "connect_ex", guarded_connect_ex)
        patch(socket.socket, "sendto", guarded_send_to)
        patch(socket, "getaddrinfo", guarded_look_up)


@pytest.fixture
def sockets(monkeypatch: pytest.MonkeyPatch) -> Iterator[Sockets]:
    guard = Sockets()
    guard.install(monkeypatch.setattr)
    yield guard
    assert guard.refused == []


@pytest.fixture
def endpoint(sockets: Sockets) -> Iterator[Callable[..., Endpoint]]:
    made: list[Endpoint] = []

    def make(*replies: Reply | Callable[[Sent], Reply]) -> Endpoint:
        made.append(Endpoint())
        made[-1].replies += replies
        sockets.ports.add(made[-1].port)
        return made[-1]

    yield make
    for one in made:
        one.close()


# ---- the client that we build, and what we ask


async def _unsigned(request: httpx2.Request) -> None:
    del request.headers["authorization"]


def _http(*hooks: Callable[[httpx2.Request], Any]) -> httpx2.AsyncClient:
    return httpx2.AsyncClient(follow_redirects=False, trust_env=False, event_hooks={"request": list(hooks)})


def claude_client(url: str, *, retries: int = 0, timeout: float = 5, **more: Any) -> anthropic.AsyncAnthropic:
    more.setdefault("open_telemetry", False)
    return anthropic.AsyncAnthropic(
        api_key=KEY,
        base_url=url,
        max_retries=retries,
        timeout=timeout,
        http_client=_http(),
        default_headers={"X-Api-Key": KEY},  # said again, so that ANTHROPIC_CUSTOM_HEADERS cannot replace it
        **more,
    )


def claude(url: str, **more: Any) -> AnthropicModel:
    return AnthropicModel(CLAUDE, provider=AnthropicProvider(anthropic_client=claude_client(url, **more)))


def compatible_client(url: str, *, key: str | None = KEY, retries: int = 0, timeout: float = 5) -> openai.AsyncOpenAI:
    headers: Any = {"OpenAI-Organization": openai.Omit(), "OpenAI-Project": openai.Omit()}
    if key:
        headers["Authorization"] = f"Bearer {key}"  # said again, so that OPENAI_CUSTOM_HEADERS cannot replace it
    return openai.AsyncOpenAI(
        api_key=key or "none-is-sent",  # the SDK will not be built without one, so our client takes the header off
        base_url=f"{url}/v1",
        max_retries=retries,
        timeout=timeout,
        http_client=_http() if key else _http(_unsigned),
        default_headers=headers,
    )


def compatible(url: str, **more: Any) -> OpenAIChatModel:
    return OpenAIChatModel(LOCAL, provider=OpenAIProvider(openai_client=compatible_client(url, **more)))


def prompt(
    shared: str = "lists", own: str = "evidence", ttl: Any = "5m", system: str = "Answer."
) -> list[ModelMessage]:
    return [ModelRequest(parts=[UserPromptPart([shared, CachePoint(ttl=ttl), own])], instructions=system)]


SETTING = AnthropicModelSettings(max_tokens=MAX_TOKENS, anthropic_effort="high")


def as_the_library_takes_it(schema: dict[str, Any] = SCHEMA) -> ModelRequestParameters:
    """The schema handed over as it is, with no copy of ours."""
    return ModelRequestParameters(output_mode="native", output_object=OutputObjectDefinition(json_schema=schema))


_SHARED: dict[str, Any] = {"anyOf": [{"type": "string"}, {"type": "null"}]}
# one object in two places, as `parts.MAYBE` and `parts.TEXT` are in ours
SHARED: dict[str, Any] = {
    "type": "object",
    "properties": {"first": _SHARED, "second": _SHARED},
    "required": ["first", "second"],
    "additionalProperties": False,
}


def request(model: Model, *, stream: bool, settings: Any = None, parameters: Any = None) -> ModelResponse:
    """One direct request, plain or streamed: a long reply needs the second."""
    found = settings if settings is not None else SETTING if isinstance(model, AnthropicModel) else None
    if not stream:
        return direct.model_request_sync(model, prompt(), model_settings=found, model_request_parameters=parameters)
    with direct.model_request_stream_sync(
        model, prompt(), model_settings=found, model_request_parameters=parameters
    ) as events:
        for _ in events:
            pass
        return events.response


# ---- the vendors' documented replies

USAGE = {
    "input_tokens": 100,
    "output_tokens": 20,
    "cache_creation_input_tokens": 4000,
    "cache_read_input_tokens": 30,
    "cache_creation": {"ephemeral_5m_input_tokens": 1000, "ephemeral_1h_input_tokens": 3000},
}
NAMED = f"{CLAUDE}-20261001"


def message(text: str = ANSWER, stop: str = "end_turn", **more: Any) -> dict[str, Any]:
    content = [{"type": "text", "text": text}] if text else []
    found = {"id": "msg_01", "type": "message", "role": "assistant", "model": NAMED, "content": content}
    return {**found, "stop_reason": stop, "stop_sequence": None, "usage": USAGE, **more}


def events(found: dict[str, Any]) -> Reply:
    """The message as the Claude API streams it."""
    ended: dict[str, Any] = {k: found.get(k) for k in ("stop_reason", "stop_sequence", "stop_details")}
    start: dict[str, Any] = {**found, "content": [], "stop_reason": None, "stop_details": None}
    sent: list[dict[str, Any]] = [{"type": "message_start", "message": start}]
    for at, block in enumerate(found["content"]):
        delta = {"type": "text_delta", "text": block["text"]}
        sent += [
            {"type": "content_block_start", "index": at, "content_block": {"type": "text", "text": ""}},
            {"type": "content_block_delta", "index": at, "delta": delta},
            {"type": "content_block_stop", "index": at},
        ]
    usage = {"output_tokens": found["usage"]["output_tokens"]}
    sent += [{"type": "message_delta", "delta": ended, "usage": usage}, {"type": "message_stop"}]
    body = "".join(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n" for e in sent)
    return Reply(body.encode(), kind="text/event-stream")


def of_claude(found: dict[str, Any]) -> Callable[[Sent], Reply]:
    return lambda sent: events(found) if sent.body.get("stream") else said(found)


USED = {"prompt_tokens": 130, "completion_tokens": 20, "total_tokens": 150}


def completion(text: str | None = ANSWER, finish: str = "stop", refusal: str | None = None, **more: Any) -> Any:
    reply = {"role": "assistant", "content": text, "refusal": refusal}
    choice = {"index": 0, "message": reply, "finish_reason": finish, "logprobs": None}
    found = {"id": "chatcmpl-01", "object": "chat.completion", "created": 1798588800, "model": "vendor/local-model-v2"}
    return {**found, "choices": [choice], "usage": USED, **more}


def chunks(found: dict[str, Any]) -> Reply:
    """The completion as the compatible protocol streams it, with the usage in a last chunk."""
    choice = found["choices"][0]
    head = {k: v for k, v in found.items() if k not in ("choices", "usage")} | {"object": "chat.completion.chunk"}
    delta = {k: v for k, v in choice["message"].items() if v is not None}
    sent: list[dict[str, Any]] = [
        {**head, "choices": [{"index": 0, "delta": delta, "finish_reason": None}]},
        {**head, "choices": [{"index": 0, "delta": {}, "finish_reason": choice["finish_reason"]}]},
        {**head, "choices": [], "usage": found["usage"]},
    ]
    body = "".join(f"data: {json.dumps(c)}\n\n" for c in sent) + "data: [DONE]\n\n"
    return Reply(body.encode(), kind="text/event-stream")


def of_compatible(found: dict[str, Any]) -> Callable[[Sent], Reply]:
    return lambda sent: chunks(found) if sent.body.get("stream") else said(found)


APIS = {"claude": (claude, of_claude, message), "compatible": (compatible, of_compatible, completion)}
both_apis = pytest.mark.parametrize("api", APIS)
both_ways = pytest.mark.parametrize("stream", [False, True], ids=["plain", "streamed"])


# ---- 1: one request


def _failed(status: int, **more: Any) -> Reply:
    error = {"type": "error", "error": {"type": "api_error", "message": "no"}}
    return said(error, status=status, headers=(("retry-after", "0"), ("x-should-retry", "true")), **more)


ERRORS = {
    **{str(s): _failed(s) for s in (400, 401, 408, 409, 413, 429, 500, 503, 529)},
    "dropped": Reply(drop=True),
    "silent": Reply(wait_s=1.5),
}


@both_apis
@both_ways
@pytest.mark.parametrize("how", ERRORS)
def test_line_1_an_error_is_followed_by_no_second_request(
    endpoint: Callable[..., Endpoint], api: str, stream: bool, how: str
) -> None:
    make = APIS[api][0]
    server = endpoint(ERRORS[how])
    with pytest.raises(ModelAPIError):
        request(make(server.url, timeout=0.5), stream=stream)
    assert len(server.requests) == 1


@both_apis
@both_ways
def test_line_1_a_reply_that_fails_is_followed_by_no_second_request(
    endpoint: Callable[..., Endpoint], api: str, stream: bool
) -> None:
    make, of, whole = APIS[api]
    cut, refused = ("max_tokens", "refusal") if api == "claude" else ("length", "content_filter")
    for found in (whole(CUT, cut), whole("", refused), whole("not the schema"), whole("")):
        server = endpoint(of(found))
        request(make(server.url), stream=stream, parameters=enforced(SCHEMA))
        assert len(server.requests) == 1
    server = endpoint(Reply(b"<html>not a reply</html>"))
    with pytest.raises(Exception):  # noqa: B017 - which error is not this line's matter
        request(make(server.url), stream=stream)
    assert len(server.requests) == 1


@both_apis
def test_line_1_the_count_is_of_the_wire_a_client_with_one_retry_sends_two(
    endpoint: Callable[..., Endpoint], api: str
) -> None:
    server = endpoint(_failed(500))
    with pytest.raises(ModelHTTPError):
        request(APIS[api][0](server.url, retries=1), stream=False)
    assert len(server.requests) == 2


def test_line_1_on_the_librarys_fake_model_a_direct_request_asks_once() -> None:
    asked: list[int] = []

    def reply(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        asked.append(1)
        return ModelResponse(parts=[TextPart(CUT)], finish_reason="length")

    found = direct.model_request_sync(FunctionModel(reply), prompt())
    assert (len(asked), found.finish_reason, found.text) == (1, "length", CUT)


# ---- 2: a refusal and a filtered reply


@both_ways
@pytest.mark.parametrize("text", ["", "I will not."], ids=["no-text", "with-text"])
def test_line_2_a_refusal_of_the_claude_api_keeps_its_words_and_its_tokens(
    endpoint: Callable[..., Endpoint], stream: bool, text: str
) -> None:
    why = {"type": "refusal", "category": "cyber", "explanation": "This asks for what I will not give."}
    server = endpoint(of_claude(message(text, "refusal", stop_details=why)))
    found = request(claude(server.url), stream=stream, parameters=enforced(SCHEMA))
    assert found.finish_reason == "content_filter"  # an answer ends with `stop`
    details = found.provider_details or {}
    assert details["finish_reason"] == "refusal"
    assert (details["refusal"], details["refusal_category"]) == (why["explanation"], "cyber")
    assert (found.text or "") == text
    assert (found.usage.input_tokens, found.usage.output_tokens) == (4130, 20)


@both_ways
@pytest.mark.parametrize(
    "reply, words",
    [
        (completion("half", "content_filter"), None),
        (completion(None, "stop", refusal="I will not."), "I will not."),
        (completion(None, "content_filter", refusal="I will not."), "I will not."),
    ],
    ids=["filtered", "refusal", "refusal-and-filtered"],
)
def test_line_2_a_filtered_reply_of_the_compatible_protocol_can_be_told_from_an_answer(
    endpoint: Callable[..., Endpoint], stream: bool, reply: Any, words: str | None
) -> None:
    server = endpoint(of_compatible(reply))
    found = request(compatible(server.url), stream=stream, parameters=enforced(SCHEMA))
    assert found.finish_reason == "content_filter"
    details = found.provider_details or {}
    assert details.get("refusal") == words
    assert words is not None or details["finish_reason"] == "content_filter"
    assert (found.usage.input_tokens, found.usage.output_tokens) == (130, 20)


# ---- 3: a reply cut at its length


@both_apis
@both_ways
def test_line_3_a_cut_reply_says_so_and_has_what_was_written(
    endpoint: Callable[..., Endpoint], api: str, stream: bool
) -> None:
    make, of, whole = APIS[api]
    server = endpoint(of(whole(CUT, "max_tokens" if api == "claude" else "length")))
    found = request(make(server.url), stream=stream, parameters=enforced(SCHEMA))
    assert (found.finish_reason, found.text) == ("length", CUT)
    assert found.usage.output_tokens == 20


# ---- 4: what the reply says of itself


@both_apis
@both_ways
def test_line_4_the_model_and_the_id_are_the_vendors(endpoint: Callable[..., Endpoint], api: str, stream: bool) -> None:
    make, of, whole = APIS[api]
    server = endpoint(of(whole()))
    found = request(make(server.url), stream=stream)
    expected = (NAMED, "msg_01") if api == "claude" else ("vendor/local-model-v2", "chatcmpl-01")
    assert (found.model_name, found.provider_response_id) == expected
    assert str(found.provider_url).startswith(server.url)


@both_ways
def test_line_4_the_vendor_that_a_router_names_is_kept(endpoint: Callable[..., Endpoint], stream: bool) -> None:
    server = endpoint(of_compatible(completion(provider="SomeVendor")))
    keep = OpenAIChatModelSettings(openai_include_unmapped_response_data=True)
    details = request(compatible(server.url), stream=stream, settings=keep).provider_details or {}
    unmapped = details["unmapped"]
    heads = [c["response"] for c in unmapped["chunks"] if "response" in c] if stream else [unmapped["response"]]
    assert heads and all(h["provider"] == "SomeVendor" for h in heads)


# ---- 5: the tokens


@both_ways
def test_line_5_the_tokens_of_the_claude_api_with_the_two_cache_lifetimes_apart(
    endpoint: Callable[..., Endpoint], stream: bool
) -> None:
    server = endpoint(of_claude(message()))
    used = request(claude(server.url), stream=stream).usage
    long = used.details["ephemeral_1h_input_tokens"]
    assert (used.cache_write_tokens, long, used.cache_read_tokens, used.output_tokens) == (4000, 3000, 30, 20)
    assert used.input_tokens == 100 + 4000 + 30  # the library's input count holds the cached tokens too


# ---- 6 and 7: what reaches the Claude API, against what `anthropic.py` sends


def _call(tmp_path: Path, is_batch: bool) -> Call:
    """A question as it is made today, set for the Claude API."""
    asked = Answering()
    ask(profiled(tmp_path), ABOUT, present(CATALOG), SETTINGS, asked, CallBook(tmp_path), lambda _: None, is_dry=False)
    call = asked.sent[0]
    return call.model_copy(update={"model": CLAUDE, "effort": Effort.HIGH, "max_tokens": MAX_TOKENS})


def _today(url: str, is_batch: bool) -> Anthropic:
    agreed = {"endpoint": "claude", "model": CLAUDE, "effort": "high", "max_tokens": MAX_TOKENS, "batch": is_batch}
    raw = SETTINGS.model_dump(exclude_unset=True)
    raw["questions"] = {str(kind): {"first": agreed, "second": agreed} for kind in SETTINGS.questions}
    client = anthropic.Anthropic(api_key=KEY, base_url=url, max_retries=0)
    return Anthropic(type(SETTINGS).model_validate(raw), PriceBook.load(CATALOG / "minetl" / "prices.yaml"), client)


def _ours(call: Call, is_batch: bool) -> tuple[list[ModelMessage], AnthropicModelSettings, ModelRequestParameters]:
    lists, evidence = blocks(call.question)
    messages = prompt(lists, evidence, "1h" if is_batch else "5m", instructions(call.kind))
    return messages, SETTING, enforced(SCHEMAS[call.kind])


def _text(system: Any) -> str:
    return system if isinstance(system, str) else "".join(block["text"] for block in system)


def _same(ours: dict[str, Any], theirs: dict[str, Any]) -> None:
    """Every part that changes an answer or its price is the same, and nothing else is sent."""
    assert set(ours) == set(theirs)
    for part in set(ours) - {"system", "stream"}:
        assert ours[part] == theirs[part], part
    assert _text(ours["system"]) == _text(theirs["system"])


@both_ways
@pytest.mark.parametrize("ttl_of_batch", [False, True], ids=["5m", "1h"])
def test_line_6_the_request_body_is_the_one_anthropic_py_sends(
    endpoint: Callable[..., Endpoint], tmp_path: Path, stream: bool, ttl_of_batch: bool
) -> None:
    call = _call(tmp_path, ttl_of_batch)
    theirs = endpoint(of_claude(message()))
    provider = _today(theirs.url, is_batch=False)
    params = provider._params(call)  # pyright: ignore[reportPrivateUsage]
    if ttl_of_batch:  # sent alone, as a batch's requests carry it
        params = _today(theirs.url, is_batch=True)._params(call)  # pyright: ignore[reportPrivateUsage]
    client = anthropic.Anthropic(api_key=KEY, base_url=theirs.url, max_retries=0)
    with client.messages.stream(**cast("Any", params)) as reply:
        reply.get_final_message()

    ours = endpoint(of_claude(message()))
    messages, settings, parameters = _ours(call, ttl_of_batch)
    if stream:
        with direct.model_request_stream_sync(
            claude(ours.url), messages, model_settings=settings, model_request_parameters=parameters
        ) as found:
            list(found)
    else:
        direct.model_request_sync(
            claude(ours.url), messages, model_settings=settings, model_request_parameters=parameters
        )
    body = ours.requests[0].body
    assert body["max_tokens"] == MAX_TOKENS
    assert body["output_config"] == {"effort": "high", "format": {"type": "json_schema", "schema": SCHEMAS[call.kind]}}
    lifetime = "1h" if ttl_of_batch else "5m"
    assert body["messages"][0]["content"][0]["cache_control"] == {"type": "ephemeral", "ttl": lifetime}
    assert bool(body.get("stream")) is stream
    _same({**body, "stream": True}, theirs.requests[0].body)


def test_line_7_the_tokens_are_counted_at_the_counting_endpoint_before_sending(
    endpoint: Callable[..., Endpoint], tmp_path: Path
) -> None:
    call = _call(tmp_path, False)
    theirs = endpoint(said({"input_tokens": 5000}))
    _today(theirs.url, is_batch=False).most(call)
    ours = endpoint(said({"input_tokens": 5000}))
    messages, settings, parameters = _ours(call, False)

    async def count() -> int:
        return (await claude(ours.url).count_tokens(messages, settings, parameters)).input_tokens

    assert asyncio.run(count()) == 5000
    assert [r.path.partition("?")[0] for r in ours.requests] == ["/v1/messages/count_tokens"]
    _same(ours.requests[0].body, theirs.requests[0].body)


# ---- 8: a Message Batch


def _batch(status: str, url: str) -> dict[str, Any]:
    counts = dict.fromkeys(("processing", "succeeded", "errored", "canceled", "expired"), 0)
    at = "2026-12-28T00:00:00Z"
    found = {"id": "msgbatch_01", "type": "message_batch", "request_counts": {**counts, "processing": 4}}
    results = f"{url}/v1/messages/batches/msgbatch_01/results" if status == "ended" else None
    ended = {"ended_at": None, "archived_at": None, "cancel_initiated_at": None}
    return {**found, **ended, "processing_status": status, "created_at": at, "expires_at": at, "results_url": results}


LINES: list[dict[str, Any]] = [
    {"custom_id": "a", "result": {"type": "succeeded", "message": message()}},
    {
        "custom_id": "b",
        "result": {
            "type": "errored",
            "error": {"type": "error", "error": {"type": "invalid_request_error", "message": "too long"}},
        },
    },
    {"custom_id": "c", "result": {"type": "expired"}},
    {"custom_id": "d", "result": {"type": "canceled"}},
]


def _results(lines: Sequence[str]) -> Reply:
    return Reply("".join(f"{line}\n" for line in lines).encode(), kind="application/x-jsonl")


def _requests(ids: Sequence[str]) -> list[BatchRequest]:
    return [
        BatchRequest(
            custom_id=i, messages=prompt(ttl="1h"), model_settings=SETTING, model_request_parameters=enforced(SCHEMA)
        )
        for i in ids
    ]


RECORD = TypeAdapter(Batch)


def test_line_8_a_batch_is_sent_and_collected_by_another_process(
    endpoint: Callable[..., Endpoint], tmp_path: Path
) -> None:
    server = endpoint()
    server.replies += [said(_batch("in_progress", server.url))]
    ids = [f"vocabulary-0123456789abcdef-{i}" for i in "abcd"]

    async def send() -> str:
        model = claude(server.url)
        batch = await model.batch_create([await model.batch_encode(r) for r in _requests(ids)])
        return RECORD.dump_json(batch).decode()

    written = asyncio.run(send())  # all that a later run needs, beside the questions themselves
    assert len(server.requests) == 1
    sent = server.requests[0].body["requests"]
    assert [r["custom_id"] for r in sent] == ids
    params = sent[0]["params"]
    assert params["max_tokens"] == MAX_TOKENS and params["output_config"]["effort"] == "high"
    assert params["messages"][0]["content"][0]["cache_control"]["ttl"] == "1h"
    assert "stream" not in params

    lines = [json.dumps({**line, "custom_id": i}) for i, line in zip(ids, LINES, strict=True)]
    server.replies += [
        said(_batch("in_progress", server.url)),
        said(_batch("ended", server.url)),
        said(_batch("ended", server.url)),
        _results(lines),
    ]

    async def collect() -> dict[str, Any]:
        model, batch = claude(server.url), RECORD.validate_json(written)
        assert (await model.batch_status(batch)).status == "in_progress"
        ended = await model.batch_status(batch)
        found: dict[str, Any] = {}
        requests = {r.custom_id: r for r in _requests(ids)}
        for result in await model.batch_results(ended):
            try:
                found[result.custom_id] = model.batch_decode(result, requests[result.custom_id])
            except ModelAPIError as exc:
                found[result.custom_id] = (result.status, getattr(exc, "status_code", None))
        return found

    found = asyncio.run(collect())
    answer: ModelResponse = found[ids[0]]
    assert (answer.text, answer.finish_reason, answer.model_name) == (ANSWER, "stop", NAMED)
    assert answer.usage.details["ephemeral_1h_input_tokens"] == 3000
    assert [found[i] for i in ids[1:]] == [("errored", 400), ("expired", None), ("canceled", None)]


def _record(group: str, status: Any, count: int) -> Batch:
    """A batch as a later run would read it from its record."""
    return Batch(
        id="msgbatch_01",
        model_name=CLAUDE,
        provider_name="anthropic",
        group=group,
        status=status,
        created_at=datetime.now(UTC),
        request_count=count,
    )


def test_line_8_a_batch_that_is_gone_says_so(endpoint: Callable[..., Endpoint]) -> None:
    server = endpoint(said({"type": "error", "error": {"type": "not_found_error", "message": "no"}}, status=404))

    async def look() -> None:
        model = claude(server.url)
        group = (await model.batch_encode(_requests(["a"])[0])).group
        await model.batch_status(_record(group, "in_progress", 1))

    with pytest.raises(ModelHTTPError) as raised:
        asyncio.run(look())
    assert (raised.value.status_code, len(server.requests)) == (404, 1)


def test_line_8_does_not_come_through_one_unreadable_line_of_the_results_loses_them_all(
    endpoint: Callable[..., Endpoint],
) -> None:
    """`anthropic.py` reads the lines one by one and keeps those before the spoilt one; the library gives one list."""
    server = endpoint()
    server.replies += [said(_batch("ended", server.url)), _results([json.dumps(LINES[0]), "{spoilt"])]

    async def collect() -> None:
        model = claude(server.url)
        group = (await model.batch_encode(_requests(["a"])[0])).group
        batch = _record(group, "ended", 2)
        await model.batch_results(batch)

    with pytest.raises(Exception):  # noqa: B017 - whatever it is, no result is given
        asyncio.run(collect())


# ---- 9: redirects and the environment


@both_apis
@both_ways
@pytest.mark.parametrize("status", [301, 302, 303, 307, 308])
def test_line_9_a_redirect_is_not_followed(
    endpoint: Callable[..., Endpoint], api: str, stream: bool, status: int
) -> None:
    make, of, whole = APIS[api]
    elsewhere = endpoint(of(whole()))
    server = endpoint(Reply(status=status, headers=(("location", f"{elsewhere.url}/v1/messages"),)))
    with pytest.raises(Exception):  # noqa: B017 - the SDKs do not all name it alike
        request(make(server.url), stream=stream)
    assert (len(server.requests), len(elsewhere.requests)) == (1, 0)


POISON = "from-the-environment"


def _poison(monkeypatch: pytest.MonkeyPatch, elsewhere: str) -> None:
    for name in ("OPENAI_BASE_URL", "ANTHROPIC_BASE_URL", "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy"):
        monkeypatch.setenv(name, elsewhere)
    for name in (
        "OPENAI_API_KEY",
        "OPENAI_ADMIN_KEY",
        "OPENAI_ORG_ID",
        "OPENAI_PROJECT_ID",
        "ANTHROPIC_API_KEY",
        "ANTHROPIC_AUTH_TOKEN",
        "ANTHROPIC_PROFILE",
    ):
        monkeypatch.setenv(name, POISON)
    monkeypatch.setenv("OPENAI_CUSTOM_HEADERS", f"Authorization: Bearer {POISON}")
    monkeypatch.setenv("ANTHROPIC_CUSTOM_HEADERS", f"X-Api-Key: {POISON}")


@both_apis
@both_ways
def test_line_9_addresses_and_keys_in_the_environment_change_nothing(
    endpoint: Callable[..., Endpoint], monkeypatch: pytest.MonkeyPatch, api: str, stream: bool
) -> None:
    make, of, whole = APIS[api]
    server, elsewhere = endpoint(of(whole())), endpoint(of(whole()))
    request(make(server.url), stream=stream)
    _poison(monkeypatch, elsewhere.url)
    request(make(server.url), stream=stream)
    assert not elsewhere.requests
    before, after = server.requests
    assert (after.path, after.raw, after.headers) == (before.path, before.raw, before.headers)
    credential = {"x-api-key": KEY} if api == "claude" else {"authorization": f"Bearer {KEY}"}
    assert {k: v for k, v in after.headers.items() if k in ("x-api-key", "authorization")} == credential


@both_ways
def test_line_9_an_endpoint_with_no_key_is_sent_no_credential(
    endpoint: Callable[..., Endpoint], monkeypatch: pytest.MonkeyPatch, stream: bool
) -> None:
    server, elsewhere = endpoint(of_compatible(completion())), endpoint()
    _poison(monkeypatch, elsewhere.url)
    request(compatible(server.url, key=None), stream=stream)
    headers = server.requests[0].headers
    assert not {"authorization", "x-api-key", "openai-organization", "openai-project"} & set(headers)
    assert POISON not in str(headers)


# ---- 10: no connection but to the endpoint, and nothing traced

# Run in a process of its own: guarded before anything of the library is imported, outside pytest (which alone silences
# the library's banner and its check), with a home of its own and a tracer provider installed as a Job installs one.
_PROCESS = """
import asyncio, json, os, sys, threading
sys.path.insert(0, sys.argv[1])
from pathlib import Path
import pytest
from rebuild.unify.test_endpoint_proof import Sockets
guard = Sockets()
guard.ports = {int(sys.argv[2])}
guard.install(setattr)

from opentelemetry import trace
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
spans = InMemorySpanExporter()
provider = TracerProvider()
provider.add_span_processor(SimpleSpanProcessor(spans))
trace.set_tracer_provider(provider)

import pydantic_ai
pydantic_ai.BANNER_ENABLED = sys.argv[4] == "banner"
from rebuild.unify import test_endpoint_proof as proof
found = {}
exec(Path(sys.argv[3]).read_text())
for thread in threading.enumerate():
    if thread is not threading.current_thread() and "serve" not in thread.name:
        thread.join(1)
print(json.dumps({
    **found, "refused": guard.refused, "opened": len(guard.opened),
    "spans": [s.name for s in spans.get_finished_spans()],
}))
"""

_ASKING = """
url = f"http://127.0.0.1:{sys.argv[2]}"
for make in (proof.claude, proof.compatible):
    for stream in (False, True):
        proof.request(make(url), stream=stream, parameters=proof.enforced(proof.SCHEMA))

async def batch():
    model = proof.claude(url)
    await model.count_tokens(proof.prompt(), proof.SETTING, proof.enforced(proof.SCHEMA))
    made = await model.batch_create([await model.batch_encode(r) for r in proof._requests(["a"])])
    await model.batch_results(await model.batch_status(made))

asyncio.run(batch())
found["quiet"] = [s.name for s in spans.get_finished_spans()]
# the control: Anthropic's SDK makes spans on a tracer provider that anyone installed, unless its client says not to
proof.request(proof.claude(url, open_telemetry=None), stream=False)
"""

# as a first run leaves it: announced, so that this run is the one that checks
_AGENT_RUN = """
from pydantic_ai import _version_check
_version_check._record_announcement()
from pydantic_ai import Agent
from pydantic_ai.models.test import TestModel
Agent(TestModel()).run_sync("hello")
"""


def _everything(server: Endpoint) -> Callable[[Sent], Reply]:
    def reply(sent: Sent) -> Reply:
        path = sent.path.partition("?")[0]
        if path.endswith("count_tokens"):
            return said({"input_tokens": 1})
        if path.endswith("results"):
            return _results([json.dumps(LINES[0])])
        if "batches" in path:
            return said(_batch("ended", server.url))
        of = of_claude(message()) if path.endswith("messages") else of_compatible(completion())
        return of(sent)

    return reply


def _process(tmp_path: Path, port: int, script: str, banner: str, **environment: str) -> tuple[dict[str, Any], str]:
    home = tmp_path / "home"
    home.mkdir(exist_ok=True)
    (tmp_path / "script.py").write_text(script)
    env = {"PATH": os.environ["PATH"], "HOME": str(home), "PYTHONPATH": os.pathsep.join(sys.path), **environment}
    tests = str(Path(__file__).resolve().parents[2])
    command = [sys.executable, "-c", _PROCESS, tests, str(port), str(tmp_path / "script.py"), banner]
    done = subprocess.run(command, env=env, capture_output=True, text=True, timeout=60, check=False)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout.splitlines()[-1]), done.stderr


def _processes(runs: Sequence[tuple[Path, int, str, str]]) -> list[tuple[dict[str, Any], str]]:
    """Side by side: each takes some seconds to import."""

    def one(run: tuple[Path, int, str, str]) -> tuple[dict[str, Any], str]:
        run[0].mkdir()
        return _process(*run, AI_AGENT="agent")

    with ThreadPoolExecutor(len(runs)) as pool:
        return list(pool.map(one, runs))


def test_line_10_asking_opens_no_connection_but_to_the_endpoint_and_traces_nothing(
    endpoint: Callable[..., Endpoint], tmp_path: Path
) -> None:
    banners = ("no-banner", "banner")  # as the line has it, and as the library ships
    servers = [endpoint() for _ in banners]
    for server in servers:
        server.replies += [_everything(server)]
    runs = [(tmp_path / b, s.port, _ASKING, b) for b, s in zip(banners, servers, strict=True)]
    for (root, *_), server, (found, stderr) in zip(runs, servers, _processes(runs), strict=True):
        assert found["refused"] == [] and found["quiet"] == [] and found["opened"] >= 1
        assert not list((root / "home").rglob("version-check.json")) and "Pydantic AI" not in stderr
        ours, control = server.requests[:-1], server.requests[-1]
        assert len(ours) == 9 and all("traceparent" not in r.headers for r in ours)
        assert found["spans"] and "traceparent" in control.headers  # so the silence above was the client's doing


def test_line_10_the_banner_switch_stops_the_version_check(tmp_path: Path) -> None:
    """A direct request never comes to the check. An agent run does, so it shows that the switch is what stops it."""
    runs = [(tmp_path / b, 1, _AGENT_RUN, b) for b in ("banner", "no-banner")]
    checks = [any("info.pydantic.dev" in r for r in found["refused"]) for found, _ in _processes(runs)]
    assert checks == [True, False]


# ---- 11: the schema, enforced, as JSON only, or not at all


@both_ways
def test_line_11_the_compatible_protocol_is_sent_the_schema_as_asked(
    endpoint: Callable[..., Endpoint], stream: bool
) -> None:
    server = endpoint(of_compatible(completion()))
    as_json = ModelRequestParameters(
        output_mode="prompted",
        output_object=OutputObjectDefinition(json_schema=SCHEMA),
        prompted_output_template=False,  # the instructions are ours
    )
    for parameters in (enforced(SCHEMA), as_json, ModelRequestParameters()):
        request(compatible(server.url), stream=stream, parameters=parameters)
    schema, only_json, nothing = (r.body for r in server.requests)
    assert schema["response_format"]["type"] == "json_schema"
    assert schema["response_format"]["json_schema"]["schema"] == SCHEMA
    assert schema["response_format"]["json_schema"]["strict"] is True
    assert only_json["response_format"] == {"type": "json_object"}
    assert "response_format" not in nothing
    for body in (only_json, nothing):  # no schema of the library's own in the words that are sent
        assert [m["content"] for m in body["messages"] if m["role"] in ("system", "developer")] == ["Answer."]


@both_ways
def test_line_11_the_claude_api_is_sent_the_schema_enforced_or_not_at_all(
    endpoint: Callable[..., Endpoint], stream: bool
) -> None:
    server = endpoint(of_claude(message()))
    for parameters in (enforced(SCHEMA), ModelRequestParameters()):
        request(claude(server.url), stream=stream, parameters=parameters)
    schema, nothing = (r.body for r in server.requests)
    assert schema["output_config"]["format"] == {"type": "json_schema", "schema": SCHEMA}
    assert nothing["output_config"] == {"effort": "high"}
    assert "additionalProperties" not in json.dumps(nothing)


def _sent_schema(api: str, sent: Sent) -> Any:
    body = sent.body
    if api == "claude":
        return body["output_config"]["format"]["schema"]
    return body["response_format"]["json_schema"]["schema"]


def _guarded(api: str, url: str, expected: dict[str, Any]) -> Model:
    """Our client with the check that the adapter's client has: a request with another schema is not sent."""

    async def check(sent: httpx2.Request) -> None:
        check_schemas(sent.content, [expected])

    if api == "claude":
        client = claude_client(url).with_options(http_client=_http(check))
        return AnthropicModel(CLAUDE, provider=AnthropicProvider(anthropic_client=client))
    client = compatible_client(url).with_options(http_client=_http(check))
    return OpenAIChatModel(LOCAL, provider=OpenAIProvider(openai_client=client))


OURS = {"shared": SHARED, **{str(kind): schema for kind, schema in SCHEMAS.items()}}


@both_apis
@both_ways
@pytest.mark.parametrize("name", OURS)
def test_lines_6_and_11_our_schema_arrives_as_it_is(
    endpoint: Callable[..., Endpoint], api: str, stream: bool, name: str
) -> None:
    server = endpoint(APIS[api][1](APIS[api][2]()))
    schema = OURS[name]
    request(_guarded(api, server.url, schema), stream=stream, parameters=enforced(schema))
    arrived = _sent_schema(api, server.requests[0])
    assert arrived == schema
    assert json.dumps(arrived, sort_keys=True).encode() == json.dumps(schema, sort_keys=True).encode()


@both_apis
@both_ways
@pytest.mark.parametrize(
    "arrives",
    [{}, {**SCHEMA, "required": []}, None],
    ids=["empty", "changed", "not-there"],
)
def test_lines_6_and_11_a_schema_that_would_arrive_empty_or_changed_is_never_sent(
    endpoint: Callable[..., Endpoint], api: str, stream: bool, arrives: Any
) -> None:
    server = endpoint(APIS[api][1](APIS[api][2]()))
    given = ModelRequestParameters() if arrives is None else as_the_library_takes_it(arrives)
    with pytest.raises(Exception) as raised:
        request(_guarded(api, server.url, SCHEMA), stream=stream, parameters=given)
    assert server.requests == []
    causes: list[BaseException] = [raised.value]
    while found := causes[-1].__cause__ or causes[-1].__context__:
        causes.append(found)
    assert any(isinstance(cause, SchemaError) for cause in causes) or arrives == {}


@both_apis
@pytest.mark.xfail(strict=True, reason="pydantic-ai 2.85.0 rewrites a shared sub-schema once a place: drop our copy")
def test_the_librarys_fault_a_shared_part_of_a_schema_arrives_as_it_is_without_our_copy(
    endpoint: Callable[..., Endpoint], api: str
) -> None:
    server = endpoint(APIS[api][1](APIS[api][2]()))
    request(APIS[api][0](server.url), stream=False, parameters=as_the_library_takes_it(SHARED))
    assert _sent_schema(api, server.requests[0]) == SHARED
