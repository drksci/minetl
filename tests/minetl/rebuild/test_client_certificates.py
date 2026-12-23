"""The rebuild's client finds the intermediate certificates `fetch.yaml` pins for single hosts (D70)."""

from __future__ import annotations

import ssl
from pathlib import Path

import certifi

from minetl.landing.transport import Backoff
from minetl.runner.__main__ import _client  # pyright: ignore[reportPrivateUsage]

CATALOG = Path(__file__).resolve().parents[3] / "catalog"


def test_every_pinned_certificate_is_a_file_that_loads() -> None:
    pinned = _client(CATALOG, Backoff()).config.host_ca
    assert pinned
    for path in pinned.values():
        context = ssl.create_default_context(cafile=certifi.where())
        context.load_verify_locations(cafile=path)
        assert context.verify_mode is ssl.CERT_REQUIRED
