"""The source files as written: YAML reads a bare `NO` or `no` (Norway, Norwegian) as false."""

from __future__ import annotations

from pathlib import Path

import yaml

SOURCES = Path(__file__).parents[3] / "catalog" / "sources"


def test_no_code_is_read_as_a_boolean() -> None:
    wrong = [
        f"{source}.{key}"
        for path in sorted(SOURCES.glob("*.yaml"))
        for source, entry in (yaml.safe_load(path.read_text()) or {}).items()
        for key in ("country", "admin1", "language")
        if isinstance(entry.get(key), bool)
    ]
    assert wrong == []
