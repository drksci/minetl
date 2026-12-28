"""A question is asked once, whoever answers; nothing is spent without a key or beyond a cap."""

from __future__ import annotations

import json
import threading
from collections.abc import Iterator, Mapping
from decimal import Decimal
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Literal

import anthropic
import pytest
import yaml

from minetl.unify.ask import SPEND_LIMIT, Asked, ask, lines
from minetl.unify.calls import CallBook
from minetl.unify.names import CallState, Look, ProviderName, QuestionKind
from minetl.unify.opening import Opening
from minetl.unify.providers import provider_of
from minetl.unify.providers.anthropic import Anthropic
from minetl.unify.providers.port import Provider
from minetl.unify.providers.session import Session
from minetl.unify.settings import FILE, Settings
from minetl.unify.vocabulary import present
from minetl.usage.pricebook import PriceBook
from rebuild.unify.fixtures import ABOUT, CATALOG, SETTINGS, Answering, answer, profiled

pytestmark = pytest.mark.fast
LISTS = present(CATALOG)
PRICES = PriceBook.load(CATALOG / "minetl" / "prices.yaml")


def _ask(root: Path, provider: Provider, settings: Settings = SETTINGS, *, is_dry: bool = False) -> Asked:
    return ask(profiled(root), ABOUT, LISTS, settings, provider, CallBook(root), lambda _: None, is_dry=is_dry)


def _changed(**said: Any) -> Settings:
    raw = yaml.safe_load((CATALOG / FILE).read_text())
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
    assert kinds == [{QuestionKind.VOCABULARY}, {QuestionKind.CHANGE}]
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
    raw = yaml.safe_load((CATALOG / FILE).read_text())["questions"]
    raw["vocabulary"]["first"]["model"] = "another-model"
    changed = _changed(provider="anthropic", questions=raw)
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


# ---- by the SDK, against a fake of the API on this machine


type Breaks = Literal["error", "end", "drop"]


class Fake:
    """`stop` is how the next replies end; `requests` is every body that was posted, by path."""

    def __init__(self) -> None:
        self.stop, self.status, self.is_ended = "end_turn", 200, True
        self.breaks: Breaks | None = None  # how a reply that began goes wrong
        self.requests: list[tuple[str, dict[str, Any]]] = []
        self.batch: list[dict[str, Any]] = []
        self.url = ""

    def posted(self, path: str) -> list[dict[str, Any]]:
        return [b for p, b in self.requests if p == path]

    def message(self, params: Mapping[str, Any]) -> dict[str, Any]:
        found = [c for c in CallBook(self.root).calls if c.state == CallState.ASKED]
        evidence = params["messages"][0]["content"][1]["text"]
        from minetl.unify.questions import blocks

        call = next(c for c in found if blocks(c.question)[1] == evidence)
        text = json.dumps(answer(call.question)) if self.stop == "end_turn" else '{"columns": ['
        usage = {
            "input_tokens": 1000,
            "output_tokens": 2000,
            "cache_creation_input_tokens": 4000,
            "cache_read_input_tokens": 0,
        }
        return {
            "id": "msg_1", "type": "message", "role": "assistant", "model": params["model"],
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
def fake(tmp_path: Path) -> Iterator[Fake]:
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
            return json.dumps({**said, "results_url": f"{api.url}/v1/messages/batches/msgbatch_1/results"}).encode()

        def do_POST(self) -> None:
            body = json.loads(self.rfile.read(int(self.headers["content-length"])))
            path = self.path.split("?")[0]
            api.requests.append((path, body))
            if path.endswith("count_tokens"):
                return self._give(b'{"input_tokens": 5000}')
            if api.status != 200:
                error = {"type": "error", "error": {"type": "api_error", "message": "m"}}
                return self._give(json.dumps(error).encode(), status=api.status)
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
            if not self.path.split("?")[0].endswith("results"):
                return self._give(self._batch())
            lines = [
                {"custom_id": r["custom_id"], "result": {"type": "succeeded", "message": api.message(r["params"])}}
                for r in reversed(api.batch)
            ]
            return self._give("".join(json.dumps(line) + "\n" for line in lines).encode(), "application/x-jsonl")

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    api.url = f"http://127.0.0.1:{server.server_port}"
    threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()
    yield api
    server.shutdown()
    server.server_close()


PAID = _changed(provider="anthropic")


def _provider(fake: Fake, settings: Settings = PAID) -> Anthropic:
    client = anthropic.Anthropic(api_key="none", base_url=fake.url, max_retries=0)
    return Anthropic(settings, PRICES, client)


def test_a_direct_call_is_typed_cached_and_recorded_at_its_real_cost(tmp_path: Path, fake: Fake) -> None:
    done = _ask(tmp_path, _provider(fake), PAID)
    assert done.taken == 2 and done.stopped is None
    sent, set_as = fake.posted("/v1/messages")[0], PAID.model_for(QuestionKind.VOCABULARY, Look.FIRST)
    assert (sent["model"], sent["max_tokens"]) == (set_as.model, set_as.max_tokens)
    assert sent["output_config"]["effort"] == set_as.effort and sent["output_config"]["format"]["type"] == "json_schema"
    assert not {"tools", "temperature", "thinking"} & sent.keys()
    assert sent["messages"][0]["content"][0]["cache_control"] == {"type": "ephemeral", "ttl": "5m"}
    call = CallBook(tmp_path).calls[0]
    assert (call.model, call.input_tokens, call.output_tokens) == ("claude-haiku-5-5", 1000, 2000)
    assert call.cost_usd == Decimal("0.0016")  # 1,000 read at 0.10, 4,000 cached at 0.125, 2,000 written at 0.50
    assert call.reply and json.loads(call.reply) == call.answer


def test_a_batch_is_sent_once_and_collected_when_it_has_ended_at_half_the_price(tmp_path: Path, fake: Fake) -> None:
    raw = yaml.safe_load((CATALOG / FILE).read_text())["questions"]
    for look in raw["vocabulary"].values():
        look["batch"] = True
    settings = _changed(provider="anthropic", questions=raw)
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


@pytest.mark.parametrize("breaks", ["error", "end", "drop"])
def test_a_reply_that_breaks_off_is_counted_at_the_most_it_can_have_cost(
    tmp_path: Path, fake: Fake, breaks: Breaks
) -> None:
    fake.breaks = breaks
    _ask(tmp_path, _provider(fake), PAID)
    call = CallBook(tmp_path).calls[0]
    assert call.state == CallState.BROKEN and call.answer is None
    assert call.cost_usd == (Decimal("5500") * Decimal("0.125") + 32000 * Decimal("0.5")) / 1_000_000


def test_a_second_look_is_asked_only_of_a_first_that_is_answered_or_waits(tmp_path: Path, fake: Fake) -> None:
    raw = yaml.safe_load((CATALOG / FILE).read_text())["questions"]
    one = {**raw, "vocabulary": {**raw["vocabulary"], "second": None}}
    alone = _changed(provider="anthropic", questions=one, tries=1)
    fake.stop = "refusal"
    _ask(tmp_path, _provider(fake, alone), alone)
    both = _changed(provider="anthropic", tries=1)
    done = _ask(tmp_path, _provider(fake, both), both)
    assert not done.sent and not done.open and len(CallBook(tmp_path).calls) == 1


def test_a_run_by_the_api_says_where_the_spend_limit_is_set(tmp_path: Path, fake: Fake) -> None:
    done = _ask(tmp_path, _provider(fake), PAID)
    assert SPEND_LIMIT in lines(done, PAID, CallBook(tmp_path)) and "Anthropic Console" in SPEND_LIMIT
    assert SPEND_LIMIT not in lines(done, SETTINGS, CallBook(tmp_path))


def test_more_than_the_owner_agreed_cannot_be_set() -> None:
    with pytest.raises(ValueError, match="once_usd"):
        _changed(cap={"once_usd": 26, "month_usd": 5})


@pytest.mark.parametrize("cap", ["once_usd", "month_usd"])
def test_a_call_that_could_pass_a_cap_is_not_sent(tmp_path: Path, fake: Fake, cap: str) -> None:
    settings = _changed(provider="anthropic", cap={"once_usd": 25, "month_usd": 5, cap: "0.017"})
    done = _ask(tmp_path, _provider(fake, settings), settings)  # one call can cost 0.0167 and costs 0.0016
    assert done.stopped and cap in done.stopped and len(fake.posted("/v1/messages")) == 1
    assert CallBook(tmp_path).spent() == Decimal("0.0016") and sum(done.open.values()) == 1


def test_a_call_whose_run_was_killed_is_counted_at_the_most_it_can_have_cost(tmp_path: Path, fake: Fake) -> None:
    provider = _provider(fake)
    provider.send = lambda calls: iter(())  # type: ignore[method-assign]
    _ask(tmp_path, provider, PAID)
    most = CallBook(tmp_path).spent()
    assert most == 2 * (Decimal("5500") * Decimal("0.125") + 32000 * Decimal("0.5")) / 1_000_000
    _ask(tmp_path, _provider(fake), PAID)
    states = [c.state for c in CallBook(tmp_path).calls]
    assert states.count(CallState.BROKEN) == 2 and states.count(CallState.ANSWERED) == 2
    assert CallBook(tmp_path).spent() == most + 2 * Decimal("0.0016")


def test_with_no_key_nothing_is_sent_or_written(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(PAID.anthropic.key_env, raising=False)
    done = _ask(tmp_path, provider_of(PAID, CATALOG, tmp_path / "pack"), PAID)
    assert done.stopped == "ANTHROPIC_API_KEY is not set: nothing was sent and nothing was spent"
    assert sum(done.open.values()) == 2 and not CallBook(tmp_path).path.exists()


# ---- the settings that ship


def test_the_settings_ship_what_the_owner_agreed() -> None:
    assert SETTINGS.provider == ProviderName.SESSION
    models = [m for a in SETTINGS.questions.values() for m in (a.first, a.second) if m]
    assert {m.model for m in models} == {"claude-haiku-5-5"} and not any(m.batch for m in models)
    assert SETTINGS.cap.once_usd == 25


def test_a_key_in_the_settings_is_refused() -> None:
    with pytest.raises(ValueError, match="key_env"):
        _changed(anthropic={"key_env": "sk-ant-x", "timeout_s": 1})
