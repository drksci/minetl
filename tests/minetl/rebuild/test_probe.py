"""A probe asks once, and a host that keeps failing is left alone from one command to the next."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from minetl.core.errors import TransientError
from minetl.core.http import HttpResponse
from minetl.runner.probe import HostRestingError, probe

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
