"""A probe asks once, and a host that keeps failing is left alone from one command to the next."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from minetl.core.errors import MinetlError, RefusedError, TransientError, UpstreamError
from minetl.core.http import HttpResponse
from minetl.runner.probe import HostRestingError, Look, client_look, compare, kind_of, probe, verdict

AT = datetime(2026, 12, 23, tzinfo=UTC)


class Server:
    def __init__(self) -> None:
        self.asked: list[int | None] = []
        self.is_up = False

    def get(self, url: str, params: Any = None, *, retries: int | None = None, **kw: Any) -> HttpResponse:
        self.asked.append(retries)
        if not self.is_up:
            raise TransientError("reset")
        return HttpResponse(200, {}, b"ok")


def test_a_host_that_failed_three_times_is_not_asked_again_that_day(tmp_path: Path) -> None:
    server: Any = Server()
    for n in range(3):
        with pytest.raises(TransientError):
            probe(f"https://a.test/{n}", server, tmp_path, now=lambda: AT)
    with pytest.raises(HostRestingError):
        probe("https://a.test/other", server, tmp_path, now=lambda: AT + timedelta(hours=23))
    assert server.asked == [0, 0, 0], "one request a probe, none once the host rests"
    server.is_up = True
    assert probe("https://b.test/", server, tmp_path, now=lambda: AT).status == 200
    assert probe("https://a.test/", server, tmp_path, now=lambda: AT + timedelta(hours=25)).status == 200


CONTROL = "https://control.test/"


@pytest.mark.parametrize(
    ("ours", "theirs", "expected"),
    [
        ("ok", "refused", "works"),
        ("refused", "ok", "our client"),
        ("silent", "ok", "our client"),
        ("down", "down", "down"),
        ("silent", "silent", "no answer"),
        ("refused", "refused", "refused"),
        ("refused", "silent", "no answer"),
        ("down", "refused", "down"),
        ("other", "other", "other answer"),
    ],
)
def test_a_source_is_refused_only_when_both_arms_are(ours: str, theirs: str, expected: str) -> None:
    assert verdict(Look(ours), Look(theirs)) == expected


def test_an_answer_is_read_by_its_status_and_its_challenge() -> None:
    assert kind_of(202, {"x-amzn-waf-action": "challenge"}, "") == "refused"
    assert [kind_of(s, {}, "") for s in (200, 403, 404, 429, 503)] == ["ok", "refused", "other", "down", "down"]
    assert kind_of(None, {}, "page.goto: Timeout 20000ms exceeded.") == "silent"
    assert kind_of(None, {}, "page.goto: net::ERR_CERT_AUTHORITY_INVALID") == "other"


@pytest.mark.parametrize(
    ("error", "kind", "status"),
    [
        (TransientError("HTTP 503 Service Unavailable (a.test)"), "down", 503),
        (TransientError("TimeoutError: timed out (a.test)"), "silent", None),
        (RefusedError("u: no rung gave the file. plain: HTTP 403 Forbidden (a.test)"), "refused", 403),
        (UpstreamError("HTTP 404 Not Found (a.test)", status=404), "other", 404),
        (UpstreamError("body is over 9 bytes (a.test)", status=413), "ok", None),
    ],
)
def test_our_clients_errors_become_the_same_kinds(error: Exception, kind: str, status: int | None) -> None:
    class Failing:
        def get(self, *_: Any, **kw: Any) -> HttpResponse:
            raise error

    http: Any = Failing()
    look = client_look("https://a.test/", http)
    assert (look.kind, look.status) == (kind, status)


def test_a_comparison_asks_each_host_twice_and_counts_towards_its_rest(tmp_path: Path) -> None:
    class Web(Server):
        def get(self, url: str, params: Any = None, *, retries: int | None = None, **kw: Any) -> HttpResponse:
            self.is_up = url == CONTROL
            return super().get(url, retries=retries)

    server: Any = Web()
    looked: list[list[str]] = []

    def browser(urls: Any) -> dict[str, Look]:
        looked.append(list(urls))
        return {u: Look("ok" if u == CONTROL else "silent") for u in urls}

    a = "https://a.test/1"
    _, found = compare([a], server, browser, tmp_path, control=CONTROL, now=lambda: AT)
    assert (found.verdict, server.asked, looked) == ("no answer", [0, 0], [[CONTROL], [a]])
    with pytest.raises(HostRestingError, match=r"a\.test"):
        compare([a], server, browser, tmp_path, control=CONTROL, now=lambda: AT + timedelta(hours=1))
    with pytest.raises(ValueError, match="one address a host"):
        compare([a, "https://a.test/2"], server, browser, tmp_path, control=CONTROL)
    assert len(server.asked) == 2, "a refused comparison asks nothing"


def test_a_control_that_fails_stops_the_run_before_any_publisher_is_asked(tmp_path: Path) -> None:
    server: Any = Server()
    server.is_up = True
    with pytest.raises(MinetlError, match="control"):
        compare(["https://a.test/"], server, lambda us: {u: Look("silent") for u in us}, tmp_path, control=CONTROL)
    assert server.asked == [0]
