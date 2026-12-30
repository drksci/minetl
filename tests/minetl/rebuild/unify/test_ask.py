"""A question is asked once, whoever answers; nothing is spent without a key or beyond a cap."""

from __future__ import annotations

import json
import re
import sys
import threading
from collections.abc import Callable, Iterator, Mapping
from decimal import Decimal
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Literal

import anthropic
import pytest
import yaml

from minetl.runner.fill import only_run
from minetl.unify import questions
from minetl.unify.ask import SPEND_LIMIT, Asked, ask, lines
from minetl.unify.calls import CallBook
from minetl.unify.columns import Column
from minetl.unify.names import CallState, Look, QuestionKind
from minetl.unify.opening import Opening
from minetl.unify.providers import providers_of
from minetl.unify.providers.api import COUNT_MARGIN, Api
from minetl.unify.providers.port import Provider, StopAskingError
from minetl.unify.providers.session import Session
from minetl.unify.questions import blocks
from minetl.unify.settings import FILE, Settings
from minetl.unify.spending import Spending
from minetl.unify.vocabulary import present
from minetl.usage.pricebook import PriceBook
from rebuild.unify.fixtures import ABOUT, CATALOG, SETTINGS, SHAFTS, Answering, answer, at_every, profiled

pytestmark = pytest.mark.fast
LISTS = present(CATALOG)
PRICES = PriceBook.load(CATALOG / "minetl" / "prices.yaml")


def _ask(root: Path, provider: Provider, settings: Settings = SETTINGS, *, is_dry: bool = False) -> Asked:
    providers = at_every(settings, provider)
    return ask(profiled(root), ABOUT, LISTS, settings, providers, CallBook(root), lambda _: None, is_dry=is_dry)


AGREED = {"model": "claude-haiku-5-5", "effort": "high", "max_tokens": 32_000, "batch": False}


def _routes(endpoint: str = "claude") -> dict[str, Any]:
    """The routes of the run that the owner agreed to pay for: Haiku 5.5 for both looks of every kind."""
    first = {"endpoint": endpoint, **AGREED}
    return {str(kind): {"first": dict(first), "second": {**first, "effort": "xhigh"}} for kind in QuestionKind}


def _one_look(settings: Settings) -> Settings:
    """`settings` with no second look at `vocabulary`, which a file may no longer say (only `wording` has one look):
    what the engine does with a look that is off is still held."""
    kind = QuestionKind.VOCABULARY
    one = settings.questions[kind].model_copy(update={"second": None})
    return settings.model_copy(update={"questions": {**settings.questions, kind: one}})


def _changed(**said: Any) -> Settings:
    raw = yaml.safe_load((CATALOG / FILE).read_text())
    if said.pop("is_paid", False):
        said.setdefault("questions", _routes())
    return Settings.model_validate({**raw, **said})


# ---- the order, and once


def test_the_kinds_open_one_after_another_and_a_last_run_asks_nothing(tmp_path: Path) -> None:
    provider = Answering()
    kinds: list[set[QuestionKind]] = []
    while True:
        before = len(provider.sent)
        _ask(tmp_path, provider)
        if len(provider.sent) == before:
            break
        kinds.append({c.kind for c in provider.sent[before:]})
    assert kinds == [{kind} for kind in QuestionKind]
    assert all(c.state == CallState.ANSWERED for c in CallBook(tmp_path).calls)


def test_the_second_look_is_shown_what_the_first_was_and_nothing_of_its_answer(tmp_path: Path) -> None:
    provider = Answering()
    _ask(tmp_path, provider)
    first, second = provider.sent
    assert (first.look, second.look) == (Look.FIRST, Look.SECOND)
    assert first.shown == second.shown and first.covers == second.covers and first.id != second.id


def test_two_names_for_one_property_are_compared_and_become_one(tmp_path: Path) -> None:
    provider = Answering()
    _ask(tmp_path, provider)
    done = _ask(tmp_path, provider)
    change = next(c for c in provider.sent if c.kind == QuestionKind.CHANGE)
    evidence = (change.shown or {})["evidence"]
    assert {p["property"] for p in evidence["candidates"].values()} == {"working.depth_a", "working.depth_b"}
    assert len(evidence["disputes"]) == 2
    settled = Opening(profiled(tmp_path), ABOUT, LISTS, SETTINGS, CallBook(tmp_path).calls)
    found = [name for c in settled.columns for name, _ in settled.meant(c)]
    assert found.count("working.depth_a") == 2 and "working.depth_b" not in found
    assert done.understood == len(found) == 3


def test_other_models_another_provider_or_more_rows_ask_nothing_again(tmp_path: Path) -> None:
    _ask(tmp_path, Answering())
    raw = _routes()
    raw["vocabulary"]["first"]["model"] = "another-model"
    changed = _changed(questions=raw)
    left = Opening(profiled(tmp_path), ABOUT, LISTS, changed, CallBook(tmp_path).calls).questions()
    assert {q.kind for q in left} == {QuestionKind.CHANGE}


def test_a_dry_run_counts_and_writes_nothing(tmp_path: Path) -> None:
    done = _ask(tmp_path, Session(tmp_path / "pack"), is_dry=True)
    assert sum(done.open.values()) == 2 and not done.sent
    assert not (tmp_path / "pack").exists() and not CallBook(tmp_path).path.exists()


def test_a_line_cut_short_is_left_out_and_the_next_is_not_lost(tmp_path: Path) -> None:
    _ask(tmp_path, Answering())
    book = CallBook(tmp_path)
    with book.path.open("ab") as file:
        file.write(b'{"id": "cut')
    book.write([book.calls[0]])
    again = CallBook(tmp_path)
    assert len(again.calls) == 2 and again.unread == 1


# ---- by files, in a session


def _answers(pack: Path, look: Look) -> Path:
    return pack / look / "answers"


def test_a_session_answers_through_files_and_a_faulty_answer_stays_open(tmp_path: Path) -> None:
    pack = tmp_path / "pack"
    provider = Session(pack)
    asked = _ask(tmp_path, provider)
    assert asked.waiting == 2 and asked.open == {}
    first, second = CallBook(tmp_path).calls
    assert (pack / "first" / "questions" / f"{first.id}.txt").is_file()
    assert not list((pack / "second").rglob(f"*{first.id}*"))

    passes = answer(first.question)
    spoilt: dict[str, Any] = {"model": "m", "answer": {**passes, "columns": []}}
    said = {"model": "claude-opus-5-6", "answer": passes}
    (_answers(pack, Look.FIRST) / f"{first.id}.json").write_text(json.dumps(said))
    (_answers(pack, Look.SECOND) / f"{second.id}.json").write_text(json.dumps(spoilt))
    done = _ask(tmp_path, provider)
    assert (done.taken, done.waiting) == (1, 1)
    assert "no answer" in (_answers(pack, Look.SECOND) / f"{second.id}.refused.txt").read_text()
    taken = {c.id: c for c in CallBook(tmp_path).calls}
    assert taken[first.id].model == "claude-opus-5-6" and taken[first.id].cost_usd == 0
    assert taken[second.id].state == CallState.ASKED

    (_answers(pack, Look.SECOND) / f"{second.id}.json").write_text(json.dumps(said))
    assert _ask(tmp_path, provider).taken == 1
    assert not (_answers(pack, Look.SECOND) / f"{second.id}.refused.txt").exists()


@pytest.mark.parametrize("spoilt", [b"\xff\xfe{", b"[" * 200_000, b"in the model", b"in the answer"])
def test_an_answer_that_cannot_be_read_is_refused_and_the_others_are_taken(tmp_path: Path, spoilt: bytes) -> None:
    provider = Session(tmp_path / "pack")
    _ask(tmp_path, provider)
    first, second = CallBook(tmp_path).calls
    bad = _answers(tmp_path / "pack", Look.FIRST) / f"{first.id}.json"
    half = "\ud800"  # of a surrogate pair: JSON can say it, and no file can hold it
    good = answer(first.question)
    if spoilt == b"in the model":
        spoilt = json.dumps({"model": half, "answer": good}).encode()
    elif spoilt == b"in the answer":
        good["columns"][0]["why"] = half
        spoilt = json.dumps({"model": "m", "answer": good}).encode()
    bad.write_bytes(spoilt)
    said = {"model": "m", "answer": answer(second.question)}
    (_answers(tmp_path / "pack", Look.SECOND) / f"{second.id}.json").write_text(json.dumps(said))
    done = _ask(tmp_path, provider)
    assert (done.taken, done.waiting) == (1, 1) and bad.with_suffix(".refused.txt").read_text().strip()


def _put(path: tuple[str | int, ...], value: Any) -> Callable[[Any], Any]:
    def spoil(good: Any) -> Any:
        at = good
        for step in path[:-1]:
            at = at[step]
        at[path[-1]] = value
        return good

    return spoil


def _nested(depth: int) -> Any:
    value: Any = 0
    for _ in range(depth):
        value = [value]
    return value


def as_json(said: Any) -> str:
    """The text of an answer, however deep it is."""
    limit = sys.getrecursionlimit()
    sys.setrecursionlimit(20_000)
    try:
        return json.dumps(said)
    finally:
        sys.setrecursionlimit(limit)


def _any(*values: Any) -> tuple[Any, ...]:
    return values


SURE = ("columns", 0, "confidence")
SPOILT: list[Callable[[Any], Any]] = [
    *(_put(SURE, v) for v in _any(10**400, -(10**400), float("nan"), float("inf"), "1", None, True, [1], {})),
    *(_put(("columns", 0, "why"), _nested(n)) for n in (50, 200, 400, 700, 900, 2000)),
    *(_put(("columns", 0), v) for v in _any(None, 1, [], {})),
    *(_put(("columns", 0, "properties"), v) for v in (None, [None], [["a"]], ["x"] * 5000)),
    *(_put(("columns", 0, "decided_by"), v) for v in (0, "", "\x00")),
    lambda good: [good],
    lambda good: 10**400,
    lambda good: None,
]


def test_answers_spoilt_in_any_way_are_refused_with_a_reason_and_keep_no_other_out(tmp_path: Path) -> None:
    for n, spoil in enumerate(SPOILT):
        root = tmp_path / str(n)
        provider = Session(root / "pack")
        _ask(root, provider)
        first, second = CallBook(root).calls
        bad = _answers(root / "pack", Look.FIRST) / f"{first.id}.json"
        bad.write_text(as_json({"model": "m", "answer": spoil(answer(first.question))}))
        good = {"model": "m", "answer": answer(second.question)}
        (_answers(root / "pack", Look.SECOND) / f"{second.id}.json").write_text(json.dumps(good))
        done = _ask(root, provider)
        assert (done.taken, done.waiting) == (1, 1), n
        assert bad.with_suffix(".refused.txt").read_text().strip()


def test_a_fault_of_the_checks_themselves_refuses_the_one_answer(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    provider = Session(tmp_path / "pack")
    _ask(tmp_path, provider)
    calls = CallBook(tmp_path).calls
    for call in calls:
        said = {"model": "m", "answer": answer(call.question)}
        (_answers(tmp_path / "pack", call.look) / f"{call.id}.json").write_text(json.dumps(said))
    check, seen = questions.CHECKS[QuestionKind.VOCABULARY], list[Look]()

    def fails_once(question: Any, said: Any) -> list[str]:
        seen.append(question.look)
        if len(seen) == 1:
            raise KeyError("x")
        return check(question, said)

    monkeypatch.setitem(questions.CHECKS, QuestionKind.VOCABULARY, fails_once)
    done = _ask(tmp_path, provider)
    assert (done.taken, done.waiting) == (1, 1)


# ---- by the SDK, against a fake of the API on this machine


type Breaks = Literal["error", "end", "drop"]


class Fake:
    """`stop` is how the next replies end; `requests` is every body that was posted, by path."""

    def __init__(self) -> None:
        self.stop, self.status, self.is_ended = "end_turn", 200, True
        self.said = "m"  # the message of an error
        self.refuses = 0  # how many calls are refused before the next is taken, when the status is not 200
        self.counted = 5000  # tokens of every prompt
        self.batch_status, self.has_results = 200, True
        self.names: str | None = None  # the model as a reply names it, else as asked
        self.is_invalid = False  # whether every request of a batch ends as one that is not taken
        self.is_spoilt = False  # whether the first line of a batch's results cannot be read
        self.bad: str | None = None  # the evidence of the one question that is always refused
        self.spoil: Callable[[str], str] = str  # what becomes of the text of a reply
        self.breaks: Breaks | None = None  # how a reply that began goes wrong
        self.requests: list[tuple[str, dict[str, Any]]] = []
        self.batch: list[dict[str, Any]] = []
        self.url = ""

    def posted(self, path: str) -> list[dict[str, Any]]:
        return [b for p, b in self.requests if p == path]

    def message(self, params: Mapping[str, Any]) -> dict[str, Any]:
        found = [c for c in CallBook(self.root).calls if c.state == CallState.ASKED]
        evidence = params["messages"][0]["content"][1]["text"]
        call = next(c for c in found if blocks(c.question)[1] == evidence)
        text = self.spoil(json.dumps(answer(call.question))) if self.stop == "end_turn" else '{"columns": ['
        usage = {
            "input_tokens": 1000,
            "output_tokens": 2000,
            "cache_creation_input_tokens": 4000,
            "cache_read_input_tokens": 0,
        }
        return {
            "id": "msg_1", "type": "message", "role": "assistant", "model": self.names or params["model"],
            "content": [{"type": "text", "text": text}], "stop_reason": self.stop, "stop_sequence": None,
            "usage": usage,
        }  # fmt: skip

    root: Path


def _events(message: dict[str, Any]) -> bytes:
    """The message as the API streams it."""
    text = message["content"][0]["text"]
    ended = {"stop_reason": message["stop_reason"], "stop_sequence": None}
    events: list[dict[str, Any]] = [
        {"type": "message_start", "message": {**message, "content": [], "stop_reason": None}},
        {"type": "content_block_start", "index": 0, "content_block": {"type": "text", "text": ""}},
        {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": text}},
        {"type": "content_block_stop", "index": 0},
        {"type": "message_delta", "delta": ended, "usage": {"output_tokens": message["usage"]["output_tokens"]}},
        {"type": "message_stop"},
    ]
    return b"".join(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n".encode() for e in events)


@pytest.fixture
def fake(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Fake]:
    """With a ledger of its own: no test writes in that of the machine."""
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path.parent / f"{tmp_path.name}-state"))
    monkeypatch.setenv("ANTHROPIC_API_KEY", "none")
    api = Fake()
    api.root = tmp_path

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None: ...

        def _give(self, body: bytes, kind: str = "application/json", status: int = 200) -> None:
            self.send_response(status)
            self.send_header("content-type", kind)
            self.send_header("content-length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _batch(self) -> bytes:
            counts = dict.fromkeys(("processing", "succeeded", "errored", "canceled", "expired"), 0)
            at = "2026-12-28T00:00:00Z"
            said = {"id": "msgbatch_1", "type": "message_batch", "request_counts": counts, "created_at": at}
            said |= {"expires_at": at, "processing_status": "ended" if api.is_ended else "in_progress"}
            results = f"{api.url}/v1/messages/batches/msgbatch_1/results" if api.has_results else None
            return json.dumps({**said, "results_url": results}).encode()

        def _error(self, status: int) -> None:
            kind = "invalid_request_error" if status == 400 else "api_error"
            error = {"type": "error", "error": {"type": kind, "message": api.said}}
            self._give(json.dumps(error).encode(), status=status)

        def do_POST(self) -> None:
            body = json.loads(self.rfile.read(int(self.headers["content-length"])))
            path = self.path.split("?")[0]
            api.requests.append((path, body))
            if path.endswith("count_tokens"):
                return self._give(json.dumps({"input_tokens": api.counted}).encode())
            if api.bad and body["messages"][0]["content"][1]["text"] == api.bad:
                return self._error(400)
            if api.status != 200 and not api.refuses:
                return self._error(api.status)
            if api.status != 200:
                api.refuses -= 1
                status, api.status = api.status, api.status if api.refuses else 200
                return self._error(status)
            if path.endswith("batches"):
                api.batch = body["requests"]
                return self._give(self._batch())
            events = _events(api.message(body))
            if api.breaks == "error":
                error = {"type": "error", "error": {"type": "overloaded_error", "message": "m"}}
                events = (
                    events.partition(b"event: message_delta")[0]
                    + f"event: error\ndata: {json.dumps(error)}\n\n".encode()
                )
            elif api.breaks == "end":
                events = events.partition(b"event: message_delta")[0]
            if api.breaks != "drop":
                return self._give(events, "text/event-stream")
            self.send_response(200)
            self.send_header("content-type", "text/event-stream")
            self.send_header("content-length", str(len(events)))
            self.end_headers()
            self.wfile.write(events[:300])
            self.close_connection = True
            return None

        def do_GET(self) -> None:
            if api.batch_status != 200:
                return self._error(api.batch_status)
            if not self.path.split("?")[0].endswith("results"):
                return self._give(self._batch())
            refusal = {"type": "error", "error": {"type": "invalid_request_error", "message": "m"}}
            lines = [
                {
                    "custom_id": r["custom_id"],
                    "result": {"type": "errored", "error": refusal}
                    if api.is_invalid
                    else {"type": "succeeded", "message": api.message(r["params"])},
                }
                for r in reversed(api.batch)
            ]
            written = [json.dumps(line) for line in lines]
            if api.is_spoilt:
                written[0] = "{spoilt"
            return self._give("".join(f"{line}\n" for line in written).encode(), "application/x-jsonl")

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    api.url = f"http://127.0.0.1:{server.server_port}"
    threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()
    yield api
    server.shutdown()
    server.server_close()


PAID = _changed(is_paid=True)


def _provider(fake: Fake, settings: Settings = PAID) -> Api:
    """The settings' `claude` endpoint, at the fake server."""
    claude = settings.endpoints["claude"].model_copy(update={"address": fake.url})
    return Api(settings.model_copy(update={"endpoints": {**settings.endpoints, "claude": claude}}), PRICES, "claude")


def test_a_direct_call_is_typed_cached_and_recorded_at_its_real_cost(tmp_path: Path, fake: Fake) -> None:
    done = _ask(tmp_path, _provider(fake), PAID)
    assert done.taken == 2 and done.stopped is None
    sent, set_as = fake.posted("/v1/messages")[0], PAID.route_for(QuestionKind.VOCABULARY, Look.FIRST)
    assert (sent["model"], sent["max_tokens"]) == (set_as.model, set_as.max_tokens)
    assert sent["output_config"]["effort"] == set_as.effort and sent["output_config"]["format"]["type"] == "json_schema"
    assert not {"tools", "temperature", "thinking"} & sent.keys()
    assert sent["messages"][0]["content"][0]["cache_control"] == {"type": "ephemeral", "ttl": "5m"}
    call = CallBook(tmp_path).calls[0]
    assert (call.model, call.input_tokens, call.output_tokens) == ("claude-haiku-5-5", 1000, 2000)
    assert call.cost_usd == Decimal("0.0016")  # 1,000 read at 0.10, 4,000 cached at 0.125, 2,000 written at 0.50
    assert call.reply and json.loads(call.reply) == call.answer
    assert (call.endpoint, call.replied, call.reply_id, call.enforced) == ("claude", call.model, "msg_1", True)
    assert call.reply_said and call.reply_said["finish_reason"] == "end_turn"


def _batched() -> Settings:
    raw = _routes()
    for look in raw["vocabulary"].values():
        look["batch"] = True
    return _changed(questions=raw)


def test_a_batch_is_sent_once_and_collected_when_it_has_ended_at_half_the_price(tmp_path: Path, fake: Fake) -> None:
    settings = _batched()
    fake.is_ended = False
    assert _ask(tmp_path, _provider(fake, settings), settings).waiting == 2
    assert _ask(tmp_path, _provider(fake, settings), settings).waiting == 2
    assert len(fake.posted("/v1/messages/batches")) == 1 and not fake.posted("/v1/messages")
    fake.is_ended = True
    done = _ask(tmp_path, _provider(fake, settings), settings)
    first, second, *later = CallBook(tmp_path).calls
    assert (first.state, first.cost_usd) == (second.state, second.cost_usd) == (CallState.ANSWERED, Decimal("0.0008"))
    assert done.taken >= 2 and {c.kind for c in later} == {QuestionKind.CHANGE}
    assert fake.batch[0]["params"]["messages"][0]["content"][0]["cache_control"]["ttl"] == "1h"


def test_one_unreadable_line_of_a_batch_costs_only_its_own_question(tmp_path: Path, fake: Fake) -> None:
    settings = _batched()
    _ask(tmp_path, _provider(fake, settings), settings)
    first = CallBook(tmp_path).calls[0]
    assert first.batch and first.batch["id"] == first.batch_id
    fake.is_spoilt = True
    _ask(tmp_path, _provider(fake, settings), settings)
    states = sorted(c.state for c in CallBook(tmp_path).calls[:2])
    assert states == [CallState.ANSWERED, CallState.BROKEN]


@pytest.mark.parametrize(
    ("stop", "state"),
    [
        ("refusal", CallState.DECLINED),
        ("max_tokens", CallState.CUT_SHORT),
        ("schema_enforcement_failed", CallState.INVALID),
    ],
)
def test_a_reply_that_did_not_end_is_paid_for_not_used_and_rests_after_its_tries(
    tmp_path: Path, fake: Fake, stop: str, state: CallState
) -> None:
    fake.stop = stop
    for _ in range(PAID.tries):
        _ask(tmp_path, _provider(fake), PAID)
    done = _ask(tmp_path, _provider(fake), PAID)
    calls = CallBook(tmp_path).calls
    assert len(calls) == 2 * PAID.tries and {c.state for c in calls} == {state}
    assert all(c.cost_usd > 0 and c.answer is None and c.reason == stop for c in calls)
    assert done.resting and not done.open
    room = {b["max_tokens"] for b in fake.posted("/v1/messages")}
    assert room == ({32000, 64000} if state == CallState.CUT_SHORT else {32000})


def test_an_error_of_the_provider_costs_nothing_is_not_retried_and_stops_the_run(tmp_path: Path, fake: Fake) -> None:
    fake.status = 529
    done = _ask(tmp_path, _provider(fake), PAID)
    assert done.stopped and "529" in done.stopped and len(fake.posted("/v1/messages")) == 1
    book = CallBook(tmp_path)
    assert book.calls[0].state == CallState.BROKEN and book.spent() == 0


def test_errors_that_cost_nothing_do_not_shelve_a_question(tmp_path: Path, fake: Fake) -> None:
    fake.status = 529
    for _ in range(PAID.tries + 1):
        done = _ask(tmp_path, _provider(fake), PAID)
        assert not done.resting
    fake.status = 200
    assert _ask(tmp_path, _provider(fake), PAID).taken == 2


MOST = (Decimal("5500") * Decimal("0.125") + 32000 * Decimal("0.5")) / 1_000_000  # of one call


@pytest.mark.parametrize("status", [400, 401, 402, 403, 404, 409, 422, 429, 529, 500, 502, 503, 504])
def test_only_what_was_turned_away_is_free(tmp_path: Path, fake: Fake, status: int) -> None:
    fake.status = status
    _ask(tmp_path, _provider(fake), PAID)
    call, is_free = CallBook(tmp_path).calls[0], status < 500 or status == 529
    assert call.cost_usd == (0 if is_free else MOST)
    assert Spending(PAID.cap).spent() == CallBook(tmp_path).spent()


def test_a_failure_that_may_have_cost_counts_as_a_try(tmp_path: Path, fake: Fake) -> None:
    fake.status = 500
    done = [_ask(tmp_path, _provider(fake), PAID) for _ in range(PAID.tries * 2 + 1)]
    assert all(d.stopped and "500" in d.stopped for d in done[: PAID.tries])
    assert done[-1].resting and not done[-1].open and done[-1].stopped is None
    assert len(fake.posted("/v1/messages")) == PAID.tries and done[-1].spent == PAID.tries * MOST


def test_a_question_that_is_refused_has_a_try_less_and_the_next_is_asked(tmp_path: Path, fake: Fake) -> None:
    fake.status, fake.refuses = 400, 1
    done = _ask(tmp_path, _provider(fake), PAID)
    assert done.stopped is None and (done.taken, done.refused) == (1, 1)
    assert {c.state for c in CallBook(tmp_path).calls} == {CallState.REFUSED, CallState.ANSWERED}
    assert done.spent == Decimal("0.0016")


@pytest.mark.parametrize("is_batch", [False, True])
def test_when_every_question_is_refused_the_run_stops_and_none_is_a_try(
    tmp_path: Path, fake: Fake, is_batch: bool
) -> None:
    settings = _batched() if is_batch else PAID
    fake.status, fake.said = 400, "effort xhigh is not supported by this model"
    refused = [_ask(tmp_path, _provider(fake, settings), settings) for _ in range(PAID.tries + 1)]
    assert all(d.stopped and "every question was refused" in d.stopped and "400" in d.stopped for d in refused)
    assert all(not d.resting and sum(d.open.values()) == 2 and d.spent == 0 for d in refused)
    assert {c.state for c in CallBook(tmp_path).calls} == {CallState.BROKEN}
    fake.status = 200
    done = _ask(tmp_path, _provider(fake, settings), settings)
    assert done.stopped is None and (done.taken or done.waiting)


def test_a_batch_whose_every_request_is_refused_counts_no_try(tmp_path: Path, fake: Fake) -> None:
    fake.is_ended = False
    _ask(tmp_path, _provider(fake, _batched()), _batched())
    fake.is_ended, fake.is_invalid = True, True
    done = _ask(tmp_path, _provider(fake, _batched()), _batched())
    assert done.stopped and "every question was refused" in done.stopped and not done.resting


def _bad(root: Path, settings: Settings, at: int, columns: list[Column]) -> str:
    """The evidence of one of the `vocabulary` questions that `columns` open."""
    found = Opening(columns, ABOUT, LISTS, settings, []).questions()
    return blocks([q for q in found if q.look == Look.FIRST][at])[1]


def _rests_and_the_rest_goes_on(root: Path, fake: Fake, settings: Settings) -> None:
    done = [_ask(root, _provider(fake, settings), settings) for _ in range(PAID.tries + 2)]
    assert all(d.stopped is None for d in done) and done[-1].resting and not done[-1].waiting
    calls = CallBook(root).calls
    assert [c for c in calls if c.kind == QuestionKind.CHANGE and c.state == CallState.ANSWERED]
    assert len([c for c in calls if c.state == CallState.REFUSED]) == 2 * PAID.tries  # both looks, and no more


@pytest.mark.parametrize("at", [0, 1, 2], ids=["first", "middle", "last"])
def test_one_question_that_is_always_refused_rests_and_blocks_no_other(tmp_path: Path, fake: Fake, at: int) -> None:
    size = yaml.safe_load((CATALOG / FILE).read_text())["size"]
    settings = _changed(is_paid=True, size={**size, "columns": 3})
    columns = profiled(tmp_path)
    assert len(Opening(columns, ABOUT, LISTS, settings, []).questions()) == 6  # three, each with two looks
    fake.bad = _bad(tmp_path, settings, at, columns)
    _rests_and_the_rest_goes_on(tmp_path, fake, settings)


def test_a_question_that_is_refused_alone_after_others_were_answered_rests(tmp_path: Path, fake: Fake) -> None:
    """One table is answered first. The question of the other is then the only one of its run."""
    every = profiled(tmp_path)
    shafts = [c for c in every if c.source == SHAFTS]
    ask(shafts, ABOUT, LISTS, PAID, at_every(PAID, _provider(fake)), CallBook(tmp_path), lambda _: None)
    pits = [c for c in every if c.source != SHAFTS]
    fake.bad = _bad(tmp_path, PAID, 0, pits)
    _rests_and_the_rest_goes_on(tmp_path, fake, PAID)


@pytest.mark.parametrize("changed", ["model", "effort"])
def test_another_model_or_effort_reopens_a_question_that_rests(tmp_path: Path, fake: Fake, changed: str) -> None:
    fake.stop, fake.names = "refusal", "claude-haiku-5-5-20260101"  # a reply can name the model more exactly
    done = [_ask(tmp_path, _provider(fake), PAID) for _ in range(PAID.tries + 1)][-1]
    assert done.resting and not done.open
    raw = _routes()
    for look in raw["vocabulary"].values():
        look[changed] = {"model": "claude-sonnet-5-6", "effort": "low"}[changed]
    settings = _changed(questions=raw)
    fake.stop, fake.names = "end_turn", None  # a reply that names another model than the one asked is not used
    done = _ask(tmp_path, _provider(fake, settings), settings)
    assert done.taken == 2 and not done.resting


def test_two_stores_do_not_give_their_calls_the_same_ids(tmp_path: Path) -> None:
    for name in ("one", "other"):
        _ask(tmp_path / name, Session(tmp_path / f"pack-{name}"))
    one, other = ({c.id for c in CallBook(tmp_path / n).calls} for n in ("one", "other"))
    assert one and not one & other and all(re.fullmatch(r"[A-Za-z0-9_-]{1,64}", i) for i in one | other)


@pytest.mark.parametrize("which", ["ledger", "store"])
def test_a_last_line_that_was_cut_short_is_dropped_and_said(tmp_path: Path, fake: Fake, which: str) -> None:
    fake.stop = "refusal"
    _ask(tmp_path, _provider(fake), PAID)
    path = Spending(PAID.cap).path if which == "ledger" else CallBook(tmp_path).path
    with path.open("ab") as file:
        file.write(path.read_bytes().split(b"\n")[0][:40])
    said: list[str] = []
    done = ask(profiled(tmp_path), ABOUT, LISTS, PAID, at_every(PAID, _provider(fake)), CallBook(tmp_path), said.append)
    assert done.stopped is None and sum(done.sent.values()) == 2
    assert [s for s in said if "cut short" in s and str(path.name) in s]
    assert _ask(tmp_path, _provider(fake), PAID).stopped is None  # and it stays mended


@pytest.mark.parametrize(
    ("status", "said"),
    [
        (400, "You have reached your specified API usage limits. You will regain access on 2027-01-01."),
        (400, "You have reached your specified workspace API usage limits."),
        *[(status, "m") for status in (401, 402, 403, 429, 500, 529)],
    ],
)
def test_what_every_question_would_meet_stops_the_run(tmp_path: Path, fake: Fake, status: int, said: str) -> None:
    fake.status, fake.said = status, said
    done = _ask(tmp_path, _provider(fake), PAID)
    assert done.stopped and str(status) in done.stopped and len(fake.posted("/v1/messages")) == 1
    assert said not in done.stopped or said == "m"


@pytest.mark.parametrize("how", ["gone", "no results"])
def test_a_batch_without_results_ends_its_calls_at_the_most_and_the_run_goes_on(
    tmp_path: Path, fake: Fake, how: str
) -> None:
    fake.is_ended = False
    _ask(tmp_path, _provider(fake, _batched()), _batched())
    promised = CallBook(tmp_path).spent()
    fake.is_ended, fake.has_results = True, False
    fake.batch_status = 404 if how == "gone" else 200
    done = _ask(tmp_path, _provider(fake, PAID), PAID)
    states = [c.state for c in CallBook(tmp_path).calls]
    assert states == [CallState.BROKEN] * 2 + [CallState.ANSWERED] * 2 and done.stopped is None
    assert promised > 0 and done.spent == promised + 2 * Decimal("0.0016")


@pytest.mark.parametrize("breaks", ["error", "end", "drop"])
def test_a_reply_that_breaks_off_is_counted_at_the_most_it_can_have_cost(
    tmp_path: Path, fake: Fake, breaks: Breaks
) -> None:
    fake.breaks = breaks
    _ask(tmp_path, _provider(fake), PAID)
    call = CallBook(tmp_path).calls[0]
    assert call.state == CallState.BROKEN and call.answer is None
    assert call.cost_usd == MOST


def test_a_second_look_is_asked_only_of_a_first_that_is_answered_or_waits(tmp_path: Path, fake: Fake) -> None:
    raw = _routes()
    alone = _one_look(_changed(questions=raw, tries=1))
    fake.stop = "refusal"
    _ask(tmp_path, _provider(fake, alone), alone)
    both = _changed(is_paid=True, tries=1)
    done = _ask(tmp_path, _provider(fake, both), both)
    assert not done.sent and not done.open and len(CallBook(tmp_path).calls) == 1


def test_a_run_by_the_api_says_where_the_spend_limit_is_set(tmp_path: Path, fake: Fake) -> None:
    done = _ask(tmp_path, _provider(fake), PAID)
    assert SPEND_LIMIT in lines(done, PAID) and "Anthropic Console" in SPEND_LIMIT
    assert SPEND_LIMIT not in lines(done, SETTINGS)


def test_more_than_the_owner_agreed_cannot_be_set() -> None:
    with pytest.raises(ValueError, match="once_usd"):
        _changed(cap={"once_usd": 26, "month_usd": 5})


@pytest.mark.parametrize("cap", ["once_usd", "month_usd"])
def test_a_call_that_could_pass_a_cap_is_not_sent(tmp_path: Path, fake: Fake, cap: str) -> None:
    settings = _changed(is_paid=True, cap={"once_usd": 25, "month_usd": 5, cap: "0.017"})
    done = _ask(tmp_path, _provider(fake, settings), settings)  # one call can cost 0.0167 and costs 0.0016
    assert done.stopped and cap in done.stopped and len(fake.posted("/v1/messages")) == 1
    assert CallBook(tmp_path).spent() == Decimal("0.0016") and sum(done.open.values()) == 1


def _capped(**said: Any) -> Settings:
    return _changed(is_paid=True, cap={"once_usd": "0.017", "month_usd": 5, **said})  # room for one call


def test_the_cap_holds_for_every_store_of_the_machine(tmp_path: Path, fake: Fake) -> None:
    for n in range(3):
        fake.root = tmp_path / str(n)
        fake.root.mkdir()
        done = _ask(fake.root, _provider(fake, _capped()), _capped())
        assert done.stopped and "once_usd" in done.stopped and done.spent == Decimal("0.0016")
    assert len(fake.posted("/v1/messages")) == 1


def test_a_store_without_its_record_does_not_free_the_cap(tmp_path: Path, fake: Fake) -> None:
    for _ in range(3):
        _ask(tmp_path, _provider(fake, _capped()), _capped())
        CallBook(tmp_path).path.unlink(missing_ok=True)
    assert len(fake.posted("/v1/messages")) == 1


@pytest.mark.parametrize("is_emptied", [False, True])
def test_without_its_ledger_a_store_that_paid_asks_nothing(tmp_path: Path, fake: Fake, is_emptied: bool) -> None:
    fake.stop = "refusal"
    _ask(tmp_path, _provider(fake), PAID)
    ledger, before = Spending(PAID.cap).path, len(fake.requests)
    ledger.unlink()
    if is_emptied:
        ledger.touch()
    done = _ask(tmp_path, _provider(fake), PAID)
    assert done.stopped and str(ledger) in done.stopped and len(fake.requests) == before


def test_a_new_ledger_with_what_another_store_paid_does_not_vouch_for_this_one(tmp_path: Path, fake: Fake) -> None:
    fake.stop = "refusal"
    for name in ("one", "other"):
        fake.root = tmp_path / name
        fake.root.mkdir()
        _ask(fake.root, _provider(fake), PAID)
        ledger = Spending(PAID.cap).path
        if name == "one":
            ledger.unlink()
    text = ledger.read_text().replace('"call":"', '"call":"x')  # of other questions
    ledger.write_text(text)
    before = len(fake.requests)
    done = _ask(tmp_path / "one", _provider(fake), PAID)
    assert done.stopped and "holds 0.0000 USD" in done.stopped and len(fake.requests) == before


def test_a_ledger_with_a_line_that_cannot_be_read_stops_paid_calls(tmp_path: Path, fake: Fake) -> None:
    Spending(PAID.cap).path.parent.mkdir(parents=True)
    Spending(PAID.cap).path.write_text("{\n")
    done = _ask(tmp_path, _provider(fake), PAID)
    assert done.stopped and "cannot be read" in done.stopped and not fake.requests


def test_one_paid_run_asks_at_a_time_whatever_the_store(tmp_path: Path, fake: Fake) -> None:
    with only_run(Spending(PAID.cap).path.parent) as is_ours:
        done = _ask(tmp_path, _provider(fake), PAID)
    assert is_ours and done.stopped and "another paid run" in done.stopped and not fake.requests


def test_a_call_is_in_the_ledger_before_it_is_sent(tmp_path: Path, fake: Fake) -> None:
    seen: list[Decimal] = []
    provider = _provider(fake)
    send = provider.send

    def sent(calls: Any) -> Any:
        seen.append(Spending(PAID.cap).spent())
        return send(calls)

    provider.send = sent  # type: ignore[method-assign]
    _ask(tmp_path, provider, PAID)
    assert seen == [MOST, MOST + Decimal("0.0016")] and Spending(PAID.cap).spent() == 2 * Decimal("0.0016")


def test_the_ledger_lies_where_the_settings_say_and_never_in_the_store(tmp_path: Path, fake: Fake) -> None:
    root, elsewhere = tmp_path / "store", tmp_path / "ledger"
    root.mkdir()
    fake.root = root
    inside = _capped(ledger=str(root / "ledger"))
    done = _ask(root, _provider(fake, inside), inside)
    assert done.stopped and "outside the store" in done.stopped and not fake.requests
    named = _capped(ledger=str(elsewhere))
    assert _ask(root, _provider(fake, named), named).taken == 1 and list(elsewhere.glob("*.jsonl"))
    with pytest.raises(ValueError, match="ledger"):
        _capped(ledger="somewhere")


def test_a_session_costs_nothing_and_needs_no_ledger(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    _ask(tmp_path, Session(tmp_path / "pack"))
    assert not (tmp_path / "state").exists()


def test_no_question_that_is_sent_can_be_priced_as_a_long_prompt(tmp_path: Path, fake: Fake) -> None:
    """Haiku 5.5 costs more above 100,000 tokens, and the count that limits a question is an estimate."""
    with pytest.raises(ValueError, match="max_input_tokens"):
        _changed(max_input_tokens=90_001)
    longest = _changed(is_paid=True, max_input_tokens=90_000)
    _ask(tmp_path, _provider(fake), PAID)
    fake.counted = 90_000
    most = _provider(fake, longest).most(CallBook(tmp_path).calls[0])
    assert 90_000 * COUNT_MARGIN < 100_000 and most == (99_000 * Decimal("0.125") + 32000 * Decimal("0.5")) / 1_000_000


def test_a_paid_reply_however_spoilt_does_not_stop_the_next(tmp_path: Path, fake: Fake) -> None:
    for n, spoil in enumerate(SPOILT):
        fake.root = tmp_path / str(n)
        fake.root.mkdir()

        def text(good: str, spoil: Callable[[Any], Any] = spoil) -> str:
            return as_json(spoil(json.loads(good)))

        fake.spoil = text
        done = _ask(fake.root, _provider(fake), PAID)
        calls = CallBook(fake.root).calls
        assert done.stopped is None and [c.state for c in calls] == [CallState.INVALID] * 2
        assert all(c.reason and c.cost_usd == Decimal("0.0016") for c in calls)


def test_a_paid_reply_that_the_checks_fail_on_keeps_its_real_cost(
    tmp_path: Path, fake: Fake, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fails(question: Any, said: Any) -> list[str]:
        raise KeyError("x")

    monkeypatch.setitem(questions.CHECKS, QuestionKind.VOCABULARY, fails)
    done = _ask(tmp_path, _provider(fake), PAID)
    calls = CallBook(tmp_path).calls
    assert done.stopped is None and [c.state for c in calls] == [CallState.INVALID] * 2
    assert all(c.cost_usd == Decimal("0.0016") and c.reason == "cannot be checked: KeyError" for c in calls)


def test_the_client_has_its_address_and_its_key_from_the_settings_alone(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "none")
    monkeypatch.setenv("ANTHROPIC_BASE_URL", "http://elsewhere.example")
    monkeypatch.setenv("ANTHROPIC_AUTH_TOKEN", "token")
    monkeypatch.setenv("ANTHROPIC_PROFILE", "other")
    provider = Api(PAID, PRICES, "claude")
    provider.ready()
    client = provider._build()  # pyright: ignore[reportPrivateUsage]
    assert str(client.base_url).rstrip("/") == PAID.endpoints["claude"].address == "https://api.anthropic.com"
    assert isinstance(client, anthropic.AsyncAnthropic)
    assert client.auth_token is None and client.credentials is None and "Authorization" not in client.auth_headers
    monkeypatch.setenv("ANTHROPIC_CUSTOM_HEADERS", "X-Api-Key: another")
    with pytest.raises(StopAskingError, match="ANTHROPIC_CUSTOM_HEADERS"):
        Api(PAID, PRICES, "claude").ready()


def test_a_call_whose_run_was_killed_is_counted_at_the_most_it_can_have_cost(tmp_path: Path, fake: Fake) -> None:
    provider = _provider(fake)
    provider.send = lambda calls: iter(())  # type: ignore[method-assign]
    _ask(tmp_path, provider, PAID)
    most = CallBook(tmp_path).spent()
    assert most == 2 * MOST
    _ask(tmp_path, _provider(fake), PAID)
    states = [c.state for c in CallBook(tmp_path).calls]
    assert states.count(CallState.BROKEN) == 2 and states.count(CallState.ANSWERED) == 2
    assert CallBook(tmp_path).spent() == most + 2 * Decimal("0.0016")


def test_with_no_key_nothing_is_sent_or_written(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    done = _ask(tmp_path, providers_of(PAID, CATALOG, tmp_path / "pack")["claude"], PAID)
    assert done.stopped == "ANTHROPIC_API_KEY is not set: nothing was sent and nothing was spent"
    assert sum(done.open.values()) == 2 and not CallBook(tmp_path).path.exists()


# ---- the settings that ship


def test_the_settings_as_shipped_ask_a_session_and_cap_what_the_owner_agreed() -> None:
    assert {route.endpoint for _, _, route in SETTINGS.routes()} == {"session"}
    assert SETTINGS.endpoints["claude"].address == "https://api.anthropic.com"
    assert SETTINGS.cap.once_usd == 25


@pytest.mark.parametrize("old", ["provider", "anthropic"])
def test_the_old_form_of_the_settings_is_refused_and_names_the_key(old: str) -> None:
    with pytest.raises(ValueError, match=rf"(?m)^{old}$"):
        _changed(**{old: "session"})


def test_a_route_to_an_endpoint_that_is_not_listed_is_refused() -> None:
    with pytest.raises(ValueError, match="`elsewhere` is not listed"):
        _changed(questions=_routes("elsewhere"))


def test_a_key_in_the_settings_is_refused() -> None:
    claude = {"provider": "anthropic", "address": "https://x.example", "key_env": "sk-ant-x", "timeout_s": 1}
    with pytest.raises(ValueError, match="key_env"):
        _changed(endpoints={"claude": claude, "session": {"provider": "session"}})


def test_a_waiting_batch_whose_routes_moved_away_is_still_settled_in_the_ledger(tmp_path: Path, fake: Fake) -> None:
    settings = _batched()
    _ask(tmp_path, _provider(fake, settings), settings)
    moved = _changed()  # every route back to a session
    claude = moved.endpoints["claude"].model_copy(update={"address": fake.url})
    moved = moved.model_copy(update={"endpoints": {**moved.endpoints, "claude": claude}})
    providers: dict[str, Provider] = {"claude": Api(moved, PRICES, "claude")}
    providers["session"] = Session(tmp_path / "pack")
    assert providers["claude"].is_paid
    ask(profiled(tmp_path), ABOUT, LISTS, moved, providers, CallBook(tmp_path), lambda _: None)
    book = CallBook(tmp_path)
    assert [c.state for c in book.calls[:2]] == [CallState.ANSWERED] * 2
    assert Spending(settings.cap).spent() == book.spent()


def test_a_paid_batch_answer_is_taken_after_its_look_was_turned_off(tmp_path: Path, fake: Fake) -> None:
    settings = _batched()
    _ask(tmp_path, _provider(fake, settings), settings)
    alone = _one_look(settings)
    _ask(tmp_path, _provider(fake, alone), alone)
    assert [c.state for c in CallBook(tmp_path).calls[:2]] == [CallState.ANSWERED] * 2


@pytest.mark.parametrize("cap", ["once_usd", "month_usd"])
def test_with_a_cap_of_nothing_nothing_at_all_is_sent(tmp_path: Path, fake: Fake, cap: str) -> None:
    settings = PAID.model_copy(update={"cap": PAID.cap.model_copy(update={cap: Decimal(0)})})
    done = _ask(tmp_path, _provider(fake, settings), settings)
    assert done.stopped and cap in done.stopped and not fake.requests
