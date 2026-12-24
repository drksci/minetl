"""A probe asks once, and a host that keeps failing is left alone from one command to the next."""

from __future__ import annotations

import json
from contextlib import AbstractContextManager, nullcontext
from datetime import UTC, datetime, timedelta
from io import BytesIO
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

from minetl.core.errors import MinetlError, RefusedError, TransientError, UpstreamError
from minetl.core.http import FetchConfig, HttpResponse
from minetl.runner import __main__ as cli
from minetl.runner.probe import FILE, HostRestingError, Look, client_look, compare, kind_of, probe, verdict
from minetl.services.http import Client

AT = datetime(2026, 12, 23, tzinfo=UTC)


class Server:
    def __init__(self) -> None:
        self.asked: list[int | None] = []
        self.is_up = False

    def turn(self, host: str) -> AbstractContextManager[None]:
        return nullcontext()

    def get(self, url: str, params: Any = None, *, retries: int | None = None, **kw: Any) -> HttpResponse:
        self.asked.append(retries)
        if not self.is_up:
            raise TransientError("reset")
        return HttpResponse(200, {}, b"ok")


def test_a_spoiled_line_of_the_probes_ends_no_probe_and_the_others_count(tmp_path: Path) -> None:
    server: Any = Server()
    for n in range(3):
        with pytest.raises(TransientError):
            probe(f"https://a.test/{n}", server, tmp_path, now=lambda: AT)
    log = tmp_path / FILE
    spoiled = [b'{"host": "a.te', b'{"\xff": 1}', b'{"host": "a.test", "at": "2026-13-45", "ok": true}',
               b'{"host": "a.test", "at": "2026-12-23T00:00:00", "ok": true}', b'{"ok": true}', b"[]"]  # fmt: skip
    log.write_bytes(log.read_bytes() + b"\n".join(spoiled) + b"\n")
    with pytest.raises(HostRestingError):
        probe("https://a.test/other", server, tmp_path, now=lambda: AT)
    server.is_up = True
    assert probe("https://b.test/", server, tmp_path, now=lambda: AT).status == 200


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


def test_the_browser_asks_a_host_after_its_pause(tmp_path: Path) -> None:
    clock = [100.0]
    ours: dict[str, float] = {}
    theirs: dict[str, float] = {}

    def sleep(seconds: float) -> None:
        clock[0] += seconds

    class Reply(BytesIO):
        status = 200

        def __init__(self) -> None:
            super().__init__(b"ok")
            self.headers: dict[str, str] = {}

    def opener(request: Any, timeout: float) -> Any:
        ours[request.full_url] = clock[0]
        return nullcontext(Reply())

    def browser(urls: Any) -> dict[str, Look]:
        theirs.update(dict.fromkeys(urls, clock[0]))
        return {u: Look("ok") for u in urls}

    config = FetchConfig(default_interval_s=5, host_interval_s={"a.test": 30})
    http = Client(config=config, opener=opener, clock=lambda: clock[0], sleep=sleep)
    a, b = "https://a.test/", "https://b.test/"
    compare([a, b], http, browser, tmp_path, control=CONTROL)
    waited = {url: theirs[url] - ours[url] for url in ours}
    assert waited == {CONTROL: 5, a: 30, b: 30}, "the browser asks at once, so after the longest pause of its hosts"


def test_a_comparison_says_that_its_control_passed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    server = Server()
    server.is_up = True

    def client(*_: Any) -> Server:
        return server

    def looks(urls: list[str]) -> dict[str, Look]:
        return dict.fromkeys(urls, Look("ok"))

    def browser(script: Path) -> Any:
        return looks

    monkeypatch.setattr(cli, "_client", client)
    monkeypatch.setattr(cli, "chrome", browser)
    a = "https://a.test/"
    said = CliRunner().invoke(cli.app, ["probe", "--compare", a, "--control", CONTROL, "--work", str(tmp_path)])
    assert f"works: {a} (the control site passed)" in said.output
    rows = [json.loads(line) for line in (tmp_path / FILE).read_text().splitlines()]
    assert [row.get("control_passed") for row in rows if row["url"] == a] == [CONTROL, CONTROL]
