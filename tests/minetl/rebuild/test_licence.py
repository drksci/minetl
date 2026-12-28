"""The hold on a changed licence text: what each connector hears in the answers it already has, and when it holds."""

from __future__ import annotations

import asyncio
import io
import json
from collections.abc import Callable, Mapping, Sequence
from datetime import timedelta
from pathlib import Path
from typing import Any

import pyarrow.parquet as pq
import pytest
from fakes import FakeArcgis, transient
from test_minetl_documents import Web, client, package
from test_minetl_wfs import FakeWfs

from minetl.connectors.ports import ConnectorSpec
from minetl.core.http import HttpResponse
from minetl.landing.land import LicenceChangedError, SuspiciousDropError, land
from minetl.landing.licence import change, heard
from minetl.landing.ports import FetchMark, LastFetch
from minetl.landing.raw import StoreRaw
from minetl.runner.fill import CAPPED
from minetl.runner.status import State
from minetl.store.files import FsFiles
from rebuild.serving import (
    CAPABILITIES,
    CASES,
    CHILDREN,
    STAC_ROOT,
    Images,
    Releases,
    Served,
    adapter,
    resuming,
    source_spec,
)
from rebuild.test_cycle import AT, GOOD, WEEK, World, history

OPEN, CLOSED = "Licensed under CC BY 4.0", "All rights reserved"


def _layer(text: str) -> FakeArcgis:
    fake = FakeArcgis()
    fake.layer = {**fake.layer, "copyrightText": text}
    return fake


class _Image(Images):
    def __init__(self, text: str) -> None:
        super().__init__()
        self.text = text

    def get(self, url: str, params: Mapping[str, str | int] | None = None, **kw: Any) -> HttpResponse:
        answer = super().get(url, params, **kw)
        said = json.loads(answer.body)
        return HttpResponse(200, {}, json.dumps({**said, "copyrightText": self.text}).encode())


def _service(text: str) -> bytes:
    return (
        '<WFS_Capabilities xmlns:ows="http://www.opengis.net/ows/1.1"><ows:ServiceIdentification><ows:Fees>NONE</ows:Fees>'
        f"<ows:AccessConstraints>{text}</ows:AccessConstraints></ows:ServiceIdentification><ows:Parameter "
        'name="outputFormat"><ows:Value>application/json</ows:Value></ows:Parameter></WFS_Capabilities>'
    ).encode()


def _wfs(text: str) -> FakeWfs:
    fake = FakeWfs(5)
    fake.capabilities = _service(text)
    return fake


def _stac(text: str) -> Releases:
    fake = Releases()
    for document in fake.documents.values():
        if document["id"] == "place":
            document["license"] = text
    return fake


def _portal(*texts: str) -> Any:
    edited = (
        f"2026-07-{len(''.join(texts)) % 28 + 1:02}T00:00:00"  # a portal dates the edit of a record, its licence's too
    )
    packages = [
        {
            **package(f"cr{i}", f"Report {i}"),
            "license_title": texts[i % len(texts)],
            "metadata_modified": edited,
        }
        for i in range(3)
    ]
    return client(Web(packages))


SAYS: dict[str, tuple[ConnectorSpec, Callable[[str], Any]]] = {
    "arcgis": (CASES["arcgis"].spec, _layer),
    "arcgis_image": (CASES["arcgis_image"].spec, _Image),
    "wfs": (CASES["wfs"].spec, _wfs),
    "wms": (CASES["wms"].spec, lambda t: Served(CAPABILITIES["wms"].replace(b"no charge", t.encode()))),
    "wmts": (CASES["wmts"].spec, lambda t: Served(CAPABILITIES["wmts"].replace(b"attribution", t.encode()))),
    "stac": (source_spec("stac", STAC_ROOT, children=CHILDREN), _stac),
    "ckan": (CASES["ckan"].spec, _portal),
}


def _land(raw: StoreRaw, spec: ConnectorSpec, fake: Any, licences: Sequence[str] = (), **kw: Any) -> FetchMark:
    marks: list[FetchMark] = []
    asyncio.run(land(adapter(spec, fake), raw, resuming(raw), licences=licences, on_mark=marks.append, **kw))
    return marks[0]


@pytest.mark.parametrize("kind", SAYS)
def test_a_new_licence_text_is_recorded_at_first_sight_then_holds_until_accepted(kind: str, tmp_path: Path) -> None:
    spec, serve = SAYS[kind]
    raw = StoreRaw(FsFiles(f"file://{tmp_path}"))
    first = _land(raw, spec, serve(OPEN))
    assert first.licences == (OPEN,)
    assert _land(raw, spec, serve(OPEN), (OPEN,)).licences == (OPEN,)
    with pytest.raises(LicenceChangedError, match="rights reserved"):
        _land(raw, spec, serve(CLOSED), (OPEN,))
    with pytest.raises(LicenceChangedError) as held:
        _land(raw, spec, serve(CLOSED), (OPEN,), accepted=("another text",), accept_drop=True)
    assert held.value.licences == (CLOSED,)
    assert _land(raw, spec, serve(CLOSED), (OPEN,), accepted=held.value.licences).licences == (CLOSED,)


def test_a_second_text_that_differs_is_held_again(tmp_path: Path) -> None:
    raw, spec = StoreRaw(FsFiles(f"file://{tmp_path}")), CASES["ckan"].spec
    with pytest.raises(LicenceChangedError) as held:
        _land(raw, spec, _portal("Terms B", "Not to be redistributed"), (OPEN,))
    assert "Terms B" in str(held.value) and "Not to be redistributed" in str(held.value), "every new text is quoted"
    seen = held.value.licences
    with pytest.raises(LicenceChangedError, match="All use forbidden"):
        _land(raw, spec, _portal("Terms B", "All use forbidden"), (OPEN,), accepted=seen)
    done = _land(raw, spec, _portal("Terms B", "Not to be redistributed"), (OPEN,), accepted=seen)
    assert set(done.licences) == set(seen)


@pytest.mark.parametrize("kind", ["ogc_api", "file", "cog_grid", "kml_links", "wfs_halved"])
def test_a_publisher_whose_answers_state_no_licence_has_none_recorded(kind: str, tmp_path: Path) -> None:
    case = CASES[kind]
    assert _land(StoreRaw(FsFiles(f"file://{tmp_path}")), case.spec, case.serve()).licences == ()


def test_a_licence_is_heard_though_the_change_marker_says_that_nothing_changed(tmp_path: Path) -> None:
    raw = StoreRaw(FsFiles(f"file://{tmp_path}"))
    spec, before, after = CASES["arcgis"].spec, _layer(OPEN), _layer(CLOSED)
    for fake in (before, after):
        fake.layer = {**fake.layer, "editingInfo": {"lastEditDate": 1_750_000_000_000}}
    mark = _land(raw, spec, before)
    held = asyncio.run(raw.snapshot(f"{spec.source_id}"))
    assert held is not None
    last = LastFetch(held.snapshot_id, "2026-01-01T00:00:00+00:00", mark)
    with pytest.raises(LicenceChangedError):
        _land(raw, spec, after, mark.licences, last=last)
    assert "page" not in {kind for kind, *_ in after.calls}, "held before any page was asked for"


def test_a_licence_and_a_drop_are_both_holds() -> None:
    assert LicenceChangedError.__mro__[1] is SuspiciousDropError.__mro__[1]


@pytest.mark.parametrize(
    ("before", "now"),
    [
        ("© State of Queensland 2023", "© State of Queensland 2024"),
        ("Data as of 1/2/2026. CC BY 4.0", "Data as of 28/12/2026.  CC BY 4.0"),
        ("Extracted 2026-01-02", "Extracted 2026-12-28"),
        ("Stand 01.02.2026", "Stand 02.02.2026"),
        ("Updated 3 March 2026", "Updated 14 April 2026"),
        ("Updated 3 March", "Updated 4 March"),
        ("Updated March 3rd, 2026", "Updated Apr 14th, 2027"),
        ("Updated Monday, 3 March 2026", "Updated Tuesday, 4 March 2026"),
        ("Data to March 2026", "Data to April 2026"),
        ("As at 2026-12-27T09:10:11Z", "As at 2026-12-28T22:01:02.123+10:00"),
        ("As at 28/12/2026 9:10 AM", "As at 29/12/2026 10:15 PM"),
        ("As at 20261227T091011Z", "As at 20261228T091012Z"),
        ("Edited 1766829011000", "Edited 1766915411000"),
        ("© Survey 2019-2023", "© Survey 2019-2024"),
        ("Copyright (c) 2023 Survey. CC BY 4.0", "Copyright (c) 2023, 2024 Survey. CC BY 4.0"),
        ("CC BY 4.0", "cc by 4.0"),
        ("CC BY 4.0", ""),
        ("CC BY 4.0", "NONE"),
        ("", "CC BY 4.0"),
    ],
)
def test_these_are_no_change_of_licence(before: str, now: str) -> None:
    assert change(heard([before]), heard([now])) is None


@pytest.mark.parametrize(
    ("before", "now"),
    [
        ("Terms 2019", "Terms 2024"),
        ("© Survey 2023. Terms 2019", "© Survey 2024. Terms 2024"),
        ("Licence 4.0.1", "Licence 4.1.1"),
        ("You may copy 3 pages", "You may copy 4 pages"),
        ("CC BY 4.0", "CC BY 3.0"),
        ("CC BY 4.0", "CC BY-NC 4.0"),
        ("© A 2023", "© B 2023"),
    ],
)
def test_these_are_a_change_of_licence(before: str, now: str) -> None:
    assert change(heard([before]), heard([now])) == f'it said "{before}" and now says "{now}"'


def test_a_long_text_is_shown_from_where_it_differs() -> None:
    terms = "word " * 400
    said = change(heard([terms + "may be passed on"]), heard([terms + "may not be passed on\x1b[2J"]))
    assert said is not None and "may not be passed on" in said and len(said) < 400 and said.isprintable()


def _tables(world: World) -> dict[str, str]:
    return {path: found for path, found in world.published.items() if path.endswith(".parquet") and "/tables/" in path}


def test_a_changed_licence_holds_the_source_in_a_run_and_status_says_what_changed(tmp_path: Path) -> None:
    world = World(tmp_path)
    layer = world.publishers.layer
    layer.layer = {**layer.layer, "copyrightText": OPEN}
    assert world.run() == 0, world.lines
    before = _tables(world)

    layer.layer = {**layer.layer, "copyrightText": CLOSED}
    later = AT + WEEK
    assert world.run(later) == 1 and _tables(world) == before
    found: State = world.states(GOOD, at=later)[GOOD]
    assert (found.state, found.command, found.needs_person) == ("held", f"run --accept {GOOD}", True)
    assert OPEN in found.line and CLOSED in found.line and "runs.jsonl" in found.line
    repo = world.facets_repo
    public = [repo.read(p) for p in repo.tree() if not p.endswith(".parquet")]
    public += [str(pq.read_table(io.BytesIO(repo.read(p))).to_pylist()).encode() for p in repo.tree() if ".parq" in p]
    assert any(b"held until" in one for one in public), "the hold is public"
    assert not any(CLOSED.encode() in one for one in public), "the publisher's words stay in the run history"

    assert world.run(later + WEEK, accept=frozenset({GOOD})) == 0, world.lines
    assert world.states(GOOD, at=later + WEEK)[GOOD].state == "live"
    assert [r for r in history(world.root) if r.source == GOOD][-1].watermark["licences"] == [CLOSED]  # type: ignore[index]
    assert world.run(later + 2 * WEEK) == 0, "the new text is now the one known"


def test_a_text_that_was_not_there_at_the_last_run_is_compared_with_the_last_one_heard(tmp_path: Path) -> None:
    world = World(tmp_path)
    layer = world.publishers.layer
    for n, (text, code) in enumerate(((OPEN, 0), ("", 0), (CLOSED, 1))):
        layer.layer = {**layer.layer, "copyrightText": text}
        assert world.run(AT + n * WEEK) == code, world.lines


def _say(world: World, text: str, **options: Any) -> int:
    layer = world.publishers.layer
    layer.layer = {**layer.layer, "copyrightText": text}
    return world.run(**options)


def test_a_first_text_that_restricts_is_said_for_a_month_and_holds_nothing(tmp_path: Path) -> None:
    world = World(tmp_path)
    assert _say(world, "") == 0
    assert _say(world, f"© Survey. {CLOSED}.", at=AT + WEEK) == 0
    assert _say(world, f"© Survey. {CLOSED}.", at=AT + 2 * WEEK) == 0, "it is no hold"
    found = world.states(GOOD, at=AT + 2 * WEEK)[GOOD]
    assert (found.state, found.is_listed, found.needs_person) == ("live", True, False)
    assert CLOSED in found.line and CLOSED not in (found.public_reason or "")
    assert CLOSED not in world.states(GOOD, at=AT + 7 * WEEK)[GOOD].line


def test_a_first_text_that_is_open_is_not_worth_a_line(tmp_path: Path) -> None:
    world = World(tmp_path)
    assert _say(world, OPEN) == 0 and not world.states(GOOD)[GOOD].is_listed


def test_a_hold_that_was_not_shown_is_not_released_with_the_one_that_was(tmp_path: Path) -> None:
    world = World(tmp_path)
    assert _say(world, OPEN) == 0
    before = _tables(world)
    world.publishers.layer.features = world.publishers.layer.features[:1]
    assert _say(world, CLOSED, at=AT + WEEK) == 1
    first = world.states(GOOD, at=AT + WEEK)[GOOD]
    assert CLOSED in first.line and "far smaller" not in first.line, "the drop is not known: no page was asked for"

    accept = frozenset({GOOD})
    assert _say(world, CLOSED, at=AT + 2 * WEEK, accept=accept) == 1 and _tables(world) == before
    both = world.states(GOOD, at=AT + 2 * WEEK)[GOOD]
    assert both.state == "held" and CLOSED in both.line and "far smaller" in both.line
    _say(world, CLOSED, at=AT + 3 * WEEK, accept=accept)
    assert world.states(GOOD, at=AT + 3 * WEEK)[GOOD].state == "live" and _tables(world) != before


def test_a_text_that_changed_again_since_it_was_shown_is_held_again(tmp_path: Path) -> None:
    world = World(tmp_path)
    accept = frozenset({GOOD})
    assert _say(world, OPEN) == 0 and _say(world, CLOSED, at=AT + WEEK) == 1
    assert _say(world, "Not for commercial use", at=AT + 2 * WEEK, accept=accept) == 1
    assert "commercial" in world.states(GOOD, at=AT + 2 * WEEK)[GOOD].line
    assert _say(world, "Not for commercial use", at=AT + 3 * WEEK, accept=accept) == 0


def test_a_missing_column_found_after_an_accepted_licence_is_shown_first(tmp_path: Path) -> None:
    world = World(tmp_path)
    accept = frozenset({GOOD})
    assert _say(world, OPEN) == 0
    layer = world.publishers.layer
    gone = "occur_name"
    layer.layer = {**layer.layer, "fields": [f for f in layer.layer["fields"] if f["name"] != gone]}
    layer.features = [
        {**f, "attributes": {k: v for k, v in f["attributes"].items() if k != gone}} for f in layer.features
    ]
    assert _say(world, CLOSED, at=AT + WEEK) == 1
    assert _say(world, CLOSED, at=AT + 2 * WEEK, accept=accept) == 1
    assert f"column {gone}" in world.states(GOOD, at=AT + 2 * WEEK)[GOOD].line
    assert _say(world, CLOSED, at=AT + 3 * WEEK, accept=accept) == 0


def test_a_change_beyond_what_is_quoted_is_held_again(tmp_path: Path) -> None:
    world, accept = World(tmp_path), frozenset({GOOD})
    long = "Other terms. " + "You may read it. " * 40
    assert _say(world, OPEN) == 0 and _say(world, f"{long}You may pass it on.", at=AT + WEEK) == 1
    first = world.states(GOOD, at=AT + WEEK)[GOOD].reason
    assert _say(world, f"{long}You may not pass it on.", at=AT + 2 * WEEK, accept=accept) == 1
    assert world.states(GOOD, at=AT + 2 * WEEK)[GOOD].reason == first, "what is quoted is the same"
    assert _say(world, f"{long}You may not pass it on.", at=AT + 3 * WEEK, accept=accept) == 0


class _Down(FakeArcgis):
    def get(self, url: str, params: Any = None, **kw: Any) -> Any:
        raise transient()


@pytest.mark.parametrize("then", [CLOSED, "Not for commercial use"])
def test_what_was_accepted_stays_accepted_when_the_network_fails(tmp_path: Path, then: str) -> None:
    world, accept = World(tmp_path), frozenset({GOOD})
    assert _say(world, OPEN) == 0 and _say(world, CLOSED, at=AT + WEEK) == 1
    layer, world.publishers.layer = world.publishers.layer, _Down()
    for hours in (1, 2):
        world.run(AT + WEEK + timedelta(hours=hours), accept=accept if hours == 1 else frozenset())
    world.publishers.layer = layer
    code = _say(world, then, at=AT + 2 * WEEK)
    assert (code, world.states(GOOD, at=AT + 2 * WEEK)[GOOD].state) == ((0, "live") if then == CLOSED else (1, "held"))


def test_what_was_accepted_stays_accepted_over_the_time_cap(tmp_path: Path) -> None:
    clock = [AT]

    class Slow(FakeArcgis):
        def get(self, url: str, params: Any = None, **kw: Any) -> Any:
            if "resultOffset" in (params or {}):
                clock[0] += timedelta(hours=1)  # a page takes longer than the cap
            return super().get(url, params, **kw)

    world = World(tmp_path)
    layer = world.publishers.layer = Slow()
    layer.max_per_page = 2
    layer.layer = {**layer.layer, "editingInfo": {"lastEditDate": 1_750_000_000_000}}
    assert _say(world, OPEN, clock=lambda: clock[0]) == 0
    layer.layer = {**layer.layer, "editingInfo": {"lastEditDate": 1_750_000_000_001}}
    clock[0] += WEEK
    assert _say(world, CLOSED, clock=lambda: clock[0]) == 1
    clock[0] += WEEK
    assert _say(world, CLOSED, clock=lambda: clock[0], accept=frozenset({GOOD})) == 0, world.lines
    rows = [r for r in history(world.root) if r.source == GOOD and r.kind == "run"][-3:]
    assert [r.message == CAPPED for r in rows] == [True, True, False]
