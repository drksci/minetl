"""An address in another script is asked for as the percent-encoded address a browser would send."""

from __future__ import annotations

import contextlib
import urllib.request
from collections.abc import Generator
from types import SimpleNamespace
from typing import Any

import pytest

from minetl.services.http import Client


def _empty(*_: int) -> bytes:
    return b"{}"


@pytest.mark.parametrize(
    ("asked", "sent"),
    [
        ("https://example.test/rest/แร่/MapServer/0?f=json", "https://example.test/rest/%E0%B9%81%E0%B8%A3%E0%B9%88/MapServer/0?f=json"),
        ("https://example.test/a%20b/é?q=1&r=2", "https://example.test/a%20b/%C3%A9?q=1&r=2"),
        ("https://example.test/plain?q=a|b", "https://example.test/plain?q=a|b"),
    ],
)  # fmt: skip
def test_the_address_sent_is_ascii_and_an_ascii_one_is_untouched(asked: str, sent: str) -> None:
    seen: list[str] = []

    @contextlib.contextmanager
    def opener(request: urllib.request.Request, _timeout: float) -> Generator[Any]:
        seen.append(request.full_url)
        yield SimpleNamespace(status=200, headers={}, read=_empty)

    Client(opener=opener, sleep=lambda _s: None).get(asked)
    assert seen == [sent]
