"""The shared HTTP client: retries, politeness, typed errors, conditional requests. No network, no sleeping."""

from __future__ import annotations

import io
import urllib.error
import urllib.request
from collections.abc import Callable, Generator
from contextlib import contextmanager
from email.message import Message
from typing import Any

import pytest

from minetl.connectors.ports import Backoff
from minetl.core.errors import RefusedError, TransientError, UpstreamError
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
