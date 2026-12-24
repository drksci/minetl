"""Every entry of the catalogue is read by a connector, or says why not, from one list and with a date."""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from pathlib import Path
from typing import Any, cast

import pytest
import yaml

from minetl.connectors import registry
from minetl.contracts.states import NotFilled
from minetl.runner import report_files
from minetl.runner.catalogue import waits_for

CATALOG = Path(__file__).resolve().parents[3] / "catalog"
LIVE: dict[str, dict[str, Any]] = json.loads(Path(__file__).with_name("live_entries.json").read_text())
DATED = re.compile(r"\b20\d\d-\d\d-\d\d\b")
# what `probe --compare` found on one day, with no other date between: a refusal to each of the two clients, and a
# control site that passed
REFUSED_TO_BOTH = re.compile(
    r"20\d\d-\d\d-\d\d(?:(?!\b20\d\d-).)*? answered (?:401|403|451) to our client and to headless Chrome"
    r"(?: again)?, and the control site passed\b"
)
STANDS = "refused to both, the block stands"  # how a note says that the host refused both the last time


def _entries() -> dict[str, dict[str, Any]]:
    found: dict[str, dict[str, Any]] = {}
    for path in sorted((CATALOG / "sources").glob("*.yaml")):
        found |= cast("dict[str, dict[str, Any]]", yaml.safe_load(path.read_text()) or {})
    return found


def _unread(source: str, entry: Mapping[str, Any]) -> str | None:
    """What is missing where an entry has to say the day it was read, or that it never was and why. An entry of the live
    pipeline cannot be edited, so its day is in `live_entries.json`."""
    if source in LIVE:
        day = LIVE[source]["read_on"]
        return None if day or waits_for(entry) or DATED.search(str(entry.get("note", ""))) else "no day it was read"
    if entry.get("verified"):
        return None if entry.get("verified_on") else "no day it was read"
    return None if DATED.search(str(entry.get("verify_note", ""))) else "never read, and no dated `verify_note`"


def unexplained(entries: Mapping[str, Mapping[str, Any]]) -> dict[str, str]:
    """Entry -> what is wrong with how it says that it works, or why it does not."""
    assert report_files.CkanFilesConnector  # the runner registers a kind of its own
    found: dict[str, str] = {}
    for source, entry in entries.items():
        reason = entry.get("not_filled")
        by = entry.get("covered_by")
        note = str(entry.get("note", ""))
        if entry.get("waits_for"):
            if reason is not None:
                found[source] = "an entry that waits has no reason never to be filled"
            elif not DATED.search(note):
                found[source] = "the note gives no date"
        elif reason is None and (unread := _unread(source, entry)):
            found[source] = unread
        elif reason is None:
            if entry["kind"] not in registry.kinds():
                found[source] = f"kind {entry['kind']} has no connector, and no reason is given"
        elif reason not in set(NotFilled):
            found[source] = f"{reason!r} is not a reason"
        elif not DATED.search(note):
            found[source] = "the note gives no date"
        elif reason == NotFilled.BLOCKED and not REFUSED_TO_BOTH.search(note):
            found[source] = "blocked, and the note lacks what each client got on a day, or that the control passed"
        if STANDS in note and reason != NotFilled.BLOCKED:
            found[source] = "refused to both clients, and not marked blocked"
        if (reason == NotFilled.COVERED) != (by is not None):
            found[source] = "covered and covered_by go together"
        elif by is not None and (by not in entries or entries[by].get("not_filled")):
            found[source] = f"covered_by {by}, which is neither read nor waiting"
    return found


def test_every_entry_works_or_says_why_not() -> None:
    assert unexplained(_entries()) == {}


NOTE = "2026-12-24: looked at https://example.test/."
ASKED = "probe --compare 2026-12-24: example.test answered 403 to our client and to headless Chrome"
PASSED = ", and the control site passed"
BOTH = ASKED + PASSED


@pytest.mark.parametrize(
    ("entry", "said"),
    [
        ({"kind": "html", "verified": True, "verified_on": "2026-12-24"}, "no connector"),
        ({"kind": "file"}, "never read"),
        ({"kind": "file", "verified": True}, "no day"),
        ({"kind": "file", "verified": False, "verify_note": "timed out"}, "never read"),
        ({"kind": "html", "not_filled": "stale", "note": NOTE}, "not a reason"),
        ({"kind": "html", "not_filled": "down", "note": "it did not answer"}, "no date"),
        ({"kind": "html", "not_filled": "covered", "note": NOTE}, "go together"),
        ({"kind": "html", "not_filled": "covered", "covered_by": "planted", "note": NOTE}, "neither read nor"),
        ({"kind": "file", "verified": True, "verified_on": "2026-12-24", "covered_by": "planted"}, "go together"),
        ({"kind": "html", "waits_for": "a region", "not_filled": "down", "note": NOTE}, "never to be filled"),
        ({"kind": "html", "waits_for": "a region", "note": "regions to be chosen"}, "no date"),
        ({"kind": "html", "not_filled": "blocked", "note": BOTH.replace("2026-12-24", "Today")}, "no date"),
        ({"kind": "html", "not_filled": "blocked", "note": NOTE}, "what each client got"),
        ({"kind": "html", "not_filled": "blocked", "note": BOTH.replace(" and to headless Chrome", "")}, "each client"),
        ({"kind": "html", "not_filled": "blocked", "note": BOTH.replace("403", "200")}, "each client"),
        ({"kind": "html", "not_filled": "down", "note": f"{BOTH}: {STANDS}"}, "not marked blocked"),
        ({"kind": "html", "not_filled": "blocked", "note": f"{ASKED}: {STANDS}"}, "the control passed"),
        ({"kind": "html", "not_filled": "blocked", "note": f"{ASKED}. 2026-12-25{PASSED}."}, "the control passed"),
    ],
)
def test_an_entry_that_does_not_say_is_named(entry: dict[str, Any], said: str) -> None:
    assert said in unexplained({"planted": entry})["planted"]


@pytest.mark.parametrize(
    "entry",
    [
        {"kind": "file", "verified": True, "verified_on": "2026-12-24"},
        {"kind": "file", "verified": False, "verify_note": "2026-12-24: timed out"},
        {"kind": "html", "waits_for": "a region", "note": NOTE},
        {"kind": "html", "not_filled": "blocked", "note": f"{NOTE} {BOTH}: {STANDS} (D175)."},
    ],
)
def test_an_entry_that_says_is_not_named(entry: dict[str, Any]) -> None:
    assert unexplained({"planted": entry}) == {}


def test_an_entry_that_waits_says_for_what() -> None:
    assert waits_for({"kind": "html", "waits_for": "a region", "note": NOTE}) == "a region"


def test_the_entry_that_covers_another_is_read_or_waiting() -> None:
    covered = {"kind": "html", "not_filled": "covered", "covered_by": "other", "note": NOTE}
    read = {"kind": "file", "verified": True, "verified_on": "2026-12-24"}
    waiting = {"kind": "html", "waits_for": "a region", "note": NOTE}
    unfilled = {"kind": "html", "not_filled": "down", "note": NOTE}
    assert unexplained({"planted": covered, "other": read}) == {}
    assert unexplained({"planted": covered, "other": waiting}) == {}
    assert unexplained({"planted": covered, "other": unfilled}) == {
        "planted": "covered_by other, which is neither read nor waiting"
    }
