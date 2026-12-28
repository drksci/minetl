"""The shared HTTP client: retries, politeness, typed errors, conditional requests. No network, no sleeping."""

from __future__ import annotations

import io
import socket
import threading
import urllib.error
import urllib.request
from collections.abc import Callable, Generator
from contextlib import contextmanager, suppress
from email.message import Message
from typing import Any

import pytest

from minetl.connectors.ports import Backoff
from minetl.core.errors import HostAwayError, RefusedError, TransientError, UpstreamError
from minetl.core.http import FetchConfig, Validators
from minetl.services.http import Client, Pace, retry_after_seconds

URL = "https://example.test/layer"


class Reply:
    def __init__(self, status: int = 200, body: bytes = b"{}", headers: dict[str, str] | None = None) -> None:
        self.status, self.body, self.headers = status, body, headers or {}

    def read(self) -> bytes:
        return self.body


def http_error(code: int, headers: dict[str, str] | None = None) -> urllib.error.HTTPError:
    msg = Message()
    for k, v in (headers or {}).items():
        msg[k] = v
    return urllib.error.HTTPError(URL, code, f"status {code}", msg, io.BytesIO())


class Script:
    """An opener that plays a list of replies or exceptions, and records the requests it saw."""

    def __init__(self, *steps: Reply | BaseException) -> None:
        self.steps = list(steps)
        self.seen: list[urllib.request.Request] = []

    def __call__(self, req: urllib.request.Request, timeout: float) -> Any:
        self.seen.append(req)
        step = self.steps.pop(0)

        @contextmanager
        def ctx() -> Generator[Reply]:
            if isinstance(step, BaseException):
                raise step
            yield step

        return ctx()


def client(script: Script, sleeps: list[float], **kw: Any) -> Client:
    clock: Callable[[], float] = lambda: 0.0  # noqa: E731
    return Client(opener=script, sleep=sleeps.append, clock=clock, rand=lambda: 0.0, log=lambda _m: None, **kw)


def test_a_transient_status_is_retried_with_backoff_then_succeeds() -> None:
    sleeps: list[float] = []
    script = Script(http_error(503), http_error(504), Reply(body=b"ok"))
    reply = client(script, sleeps).get(URL)
    assert reply.status == 200 and reply.body == b"ok"
    assert [s for s in sleeps if s >= 1] == [1.0, 2.0]  # base/2 + jitter 0, doubling


def test_retry_after_is_honoured_up_to_a_cap() -> None:
    sleeps: list[float] = []
    script = Script(http_error(429, {"Retry-After": "30"}), Reply())
    client(script, sleeps).get(URL)
    assert 30.0 in sleeps
    assert (
        retry_after_seconds("5") == 5.0
        and retry_after_seconds("nonsense") is None
        and retry_after_seconds(None) is None
    )


def test_retries_spent_raise_transient_and_count_them() -> None:
    sleeps: list[float] = []
    c = client(Script(*[http_error(502)] * 3), sleeps, retries=2)
    with pytest.raises(TransientError):
        c.get(URL)
    stats = c.stats()["example.test"]
    assert (stats.requests, stats.retries) == (3, 2)


@pytest.mark.parametrize("code", [401, 403, 451])
def test_a_refusal_is_typed_and_never_retried(code: int) -> None:
    script = Script(http_error(code))
    with pytest.raises(RefusedError):
        client(script, []).get(URL)
    assert len(script.seen) == 1


def test_another_status_is_an_upstream_error_with_its_code() -> None:
    with pytest.raises(UpstreamError) as caught:
        client(Script(http_error(404)), []).get(URL)
    assert caught.value.status == 404


def test_connection_resets_and_timeouts_are_transient_and_a_bad_certificate_is_not() -> None:
    c = client(Script(ConnectionResetError("reset"), TimeoutError("timed out"), Reply()), [])
    assert c.get(URL).status == 200
    import ssl

    with pytest.raises(UpstreamError):
        client(Script(urllib.error.URLError(ssl.SSLCertVerificationError("bad cert"))), []).get(URL)


def test_conditional_request_sends_validators_and_returns_the_304() -> None:
    script = Script(http_error(304, {"ETag": '"v1"'}))
    c = client(script, [])
    reply = c.get(URL, validators=Validators(etag='"v1"', last_modified="Mon, 21 Dec 2026 00:00:00 GMT"))
    assert reply.status == 304 and reply.body == b""
    sent = script.seen[0]
    assert sent.get_header("If-none-match") == '"v1"' and sent.get_header("If-modified-since")
    assert c.stats()["example.test"].not_modified == 1


def test_params_are_encoded_and_the_user_agent_names_the_project_only() -> None:
    script = Script(Reply())
    client(script, []).get(URL, {"where": "1=1", "f": "json"})
    req = script.seen[0]
    assert req.full_url == f"{URL}?where=1%3D1&f=json"
    ua = req.get_header("User-agent") or ""
    assert ua.startswith("minetl/") and "github.com/drksci/minetl" in ua


def test_a_pause_separates_requests_to_one_host() -> None:
    now = [0.0]
    sleeps: list[float] = []
    c = Client(
        opener=Script(Reply(), Reply()), sleep=sleeps.append, clock=lambda: now[0], pause=0.5, log=lambda _m: None
    )
    c.get(URL)
    c.get(URL)
    assert sleeps == [0.5]


@pytest.mark.parametrize(("attempts", "asked", "sent"), [(1, None, 1), (3, None, 3), (1, 2, 1), (5, 2, 3)])
def test_attempts_is_the_most_times_one_request_is_sent(attempts: int, asked: int | None, sent: int) -> None:
    script = Script(*[http_error(503)] * 6)
    c = client(script, [], **Backoff(attempts=attempts).client_arguments())
    with pytest.raises(TransientError):
        c.get(URL, retries=asked)
    assert len(script.seen) == sent


class Session:
    """A browser session that answers for every host and notes when it was asked."""

    def __init__(self, asked: list[float], clock: Callable[[], float]) -> None:
        self.asked, self.clock = asked, clock

    def answers(self, host: str) -> bool:
        return True

    def fetch(self, url: str, **_: Any) -> bytes:
        self.asked.append(self.clock())
        return b"ok"


@pytest.mark.parametrize("second_is_browsed", [False, True])
def test_clients_that_share_a_pace_keep_the_hosts_own_interval(second_is_browsed: bool) -> None:
    now = [100.0]
    asked: list[float] = []

    def clock() -> float:
        return now[0]

    def sleep(seconds: float) -> None:
        now[0] += seconds

    def opener(req: urllib.request.Request, timeout: float) -> Any:
        asked.append(clock())
        return Script(Reply())(req, timeout)

    config = FetchConfig(default_interval_s=1, host_interval_s={"example.test": 7})
    pace = Pace()
    kw: dict[str, Any] = {"opener": opener, "sleep": sleep, "clock": clock, "config": config, "pace": pace}
    Client(**kw).get(URL)
    Client(**kw, session=Session(asked, clock) if second_is_browsed else None).get(URL)
    assert asked == [100.0, 107.0]


class Clock:
    """Time that only a sleep moves."""

    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.now += seconds


def shared(script: Script, clock: Clock, pace: Pace, **kw: Any) -> Client:
    return Client(opener=script, sleep=clock.sleep, clock=clock, rand=lambda: 0.0, log=lambda _m: None, pace=pace, **kw)


def test_a_time_over_the_cap_ends_the_request_and_no_client_asks_the_host_before_it() -> None:
    clock, pace, other = Clock(), Pace(), Script(Reply(), Reply())
    script = Script(http_error(503, {"Retry-After": "3600"}))
    with pytest.raises(HostAwayError) as caught:
        shared(script, clock, pace).get(URL)
    assert (len(script.seen), clock.now) == (1, 0.0), "neither waited for nor sent again"
    assert (caught.value.host, caught.value.retry_after, caught.value.status) == ("example.test", 3600.0, 503)
    second = shared(other, clock, pace)
    with pytest.raises(HostAwayError):
        second.get(URL)
    assert other.seen == [] and second.get("https://another.test/").status == 200
    clock.now += 3600
    assert second.get(URL).status == 200


def test_a_time_under_the_cap_holds_for_every_client_of_the_host() -> None:
    clock, pace = Clock(), Pace()
    with pytest.raises(HostAwayError):
        shared(Script(http_error(429, {"Retry-After": "30"})), clock, pace, retries=0).get(URL)
    assert clock.now == 0.0
    assert shared(Script(Reply()), clock, pace).get(URL).status == 200 and clock.now == 30.0


@contextmanager
def served(answer: Callable[[socket.socket], None] | None) -> Generator[str]:
    """The address of a server on this machine that treats each connection so; None: nothing listens there."""
    with socket.create_server(("127.0.0.1", 0)) as server:
        url = f"http://127.0.0.1:{server.getsockname()[1]}/"

        def serve() -> None:
            while True:
                try:
                    connection, _ = server.accept()
                except OSError:
                    return
                with connection:
                    connection.recv(4096)
                    assert answer is not None
                    answer(connection)

        if answer is None:
            server.close()
        else:
            threading.Thread(target=serve, daemon=True).start()
        yield url


def _hangs(connection: socket.socket) -> None:
    connection.settimeout(5)
    with suppress(OSError):
        connection.recv(1)  # until the client gives up


def _cuts(connection: socket.socket) -> None:
    connection.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 100\r\n\r\nhalf")


def _is_busy(connection: socket.socket) -> None:
    connection.sendall(b"HTTP/1.1 429 Too Many Requests\r\nContent-Length: 0\r\n\r\n")


def _fails(connection: socket.socket) -> None:
    connection.sendall(b"HTTP/1.1 503 Busy\r\nContent-Length: 0\r\nRetry-After: 0\r\n\r\n")


@pytest.mark.parametrize(
    ("answer", "is_away"),
    [(None, True), (_is_busy, True), (_hangs, False), (_cuts, False), (_fails, False)],
    ids=["refuses", "429", "hangs", "cuts", "503"],
)
def test_only_a_host_that_wants_no_request_or_takes_none_is_away(
    answer: Callable[[socket.socket], None] | None, is_away: bool
) -> None:
    """The others may be the fault of the page, which can be asked for in halves."""
    with served(answer) as url, pytest.raises(TransientError) as caught:
        Client(retries=0, pause=0.0, timeout=0.5, log=lambda _m: None).get(url)
    assert isinstance(caught.value, HostAwayError) is is_away, caught.value
