"""Every entry of the catalogue is read by a connector, or says why not, from one list and with a date."""

from __future__ import annotations

import re
from collections.abc import Mapping
from pathlib import Path
from typing import Any, cast

import pytest
import yaml

from minetl.connectors import registry
from minetl.contracts.states import NotFilled
from minetl.runner import report_files

CATALOG = Path(__file__).resolve().parents[3] / "catalog"
DATED = re.compile(r"\b20\d\d-\d\d-\d\d\b")


def _entries() -> dict[str, dict[str, Any]]:
    found: dict[str, dict[str, Any]] = {}
    for path in sorted((CATALOG / "sources").glob("*.yaml")):
        found |= cast("dict[str, dict[str, Any]]", yaml.safe_load(path.read_text()) or {})
    return found


def unexplained(entries: Mapping[str, Mapping[str, Any]]) -> dict[str, str]:
    """Entry -> what is wrong with how it says that it works, or why it does not."""
    assert report_files.CkanFilesConnector  # the runner registers a kind of its own
    found: dict[str, str] = {}
    for source, entry in entries.items():
        reason = entry.get("not_filled")
        by = entry.get("covered_by")
        if reason is None:
            if entry["kind"] not in registry.kinds():
                found[source] = f"kind {entry['kind']} has no connector, and no reason is given"
        elif reason not in set(NotFilled):
            found[source] = f"{reason!r} is not a reason"
        elif not DATED.search(str(entry.get("note", ""))):
            found[source] = "the note gives no date"
        if (reason == NotFilled.COVERED) != (by is not None):
            found[source] = "covered and covered_by go together"
        elif by is not None and (by not in entries or entries[by].get("not_filled")):
            found[source] = f"covered_by {by}, which is read by nothing"
    return found


def test_every_entry_works_or_says_why_not() -> None:
    assert unexplained(_entries()) == {}


NOTE = "2026-12-24: looked at https://example.test/."


@pytest.mark.parametrize(
    ("entry", "said"),
    [
        ({"kind": "html"}, "no connector"),
        ({"kind": "html", "not_filled": "stale", "note": NOTE}, "not a reason"),
        ({"kind": "html", "not_filled": "down", "note": "it did not answer"}, "no date"),
        ({"kind": "html", "not_filled": "covered", "note": NOTE}, "go together"),
        ({"kind": "html", "not_filled": "covered", "covered_by": "planted", "note": NOTE}, "read by nothing"),
        ({"kind": "file", "covered_by": "planted"}, "go together"),
    ],
)
def test_an_entry_that_does_not_say_is_named(entry: dict[str, Any], said: str) -> None:
    assert said in unexplained({"planted": entry})["planted"]
