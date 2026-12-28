"""A run that a timer starts and nobody watches: one fault costs what it is a fault of, the run ends, and `status` says
afterwards what happened. The publishers are fakes and both datasets are folders."""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
import threading
import time
from collections import Counter
from collections.abc import Callable, Mapping
from datetime import datetime, timedelta
from itertools import pairwise
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from urllib.parse import urlsplit

import httpx2
import pytest
import yaml
from fakes import recorded_features, transient

from minetl.connectors import registry
from minetl.connectors.kind import Paged
from minetl.contracts import facet_path, snapshot_prefix, tables_prefix
from minetl.contracts.records import RunRow
from minetl.core import errors
from minetl.core.errors import ChangedShapeError, RefusedError, TransientError
from minetl.core.http import FetchConfig, HostStats
from minetl.landing.raw import SOURCE_REPO
from minetl.runner import cycle as cycle_module
from minetl.runner import fill as fill_module
from minetl.runner.catalogue import Catalogue
from minetl.runner.cycle import Options
from minetl.runner.fill import CAPPED
from minetl.runner.holds import column_held
from minetl.runner.probe import FILE
from minetl.runner.runlog import history, record
from minetl.services.http import Client, Pace
from minetl.store.files import FsFiles
from minetl.store.publisher import FilePublisher
from rebuild import test_cycle
from rebuild.test_cycle import AT, COLLECTION, ENTRIES, FILES, GOOD, LISTING, Publishers, World, catalogue, reports
from rebuild.test_cycle import _cli as cli  # pyright: ignore[reportPrivateUsage]

HOUR, DAY, WEEK = timedelta(hours=1), timedelta(days=1), timedelta(days=7)
DEAD = "dead.test"


def host_of(url: Any) -> str:
    return urlsplit(str(url)).netloc


def copy_at(host: str, **more: Any) -> dict[str, Any]:
    """The entry of the layer the fake serves, on another host. It has no mapping: it is fetched, stored and sent."""
    path = urlsplit(str(ENTRIES[GOOD]["url"])).path
    return {**ENTRIES[GOOD], "url": f"https://{host}{path}", **more}


class Hosts(Publishers):
    """The layer on any host, but for the hosts of `failing`, each with what a request to it raises. It counts what it
    is sent, as the shared client does."""

    def __init__(self, failing: Mapping[str, Exception] | None = None, **kw: Any) -> None:
        super().__init__(**kw)
        self.failing = dict(failing or {})
        self.sent = Counter[str]()

    def get(self, url: str, params: Any = None, **kw: Any) -> Any:
        host = host_of(url)
        self.sent[host] += 1
        if host in self.failing:
            self.asked.append(url)
            raise self.failing[host]
        return super().get(url, params, **kw)

    def stats(self) -> Mapping[str, HostStats]:
        return {host: HostStats(requests=n) for host, n in self.sent.items()}


def world_of(tmp: Path, publishers: Publishers | None = None, *sources: str, **extra: Any) -> World:
    world = World(tmp, *(sources or (GOOD,)), publishers=publishers or Hosts())
    catalogue(world.catalog, *(sources or (GOOD,)), extra=extra)
    return world


def rows_of(world: World, *sources: str) -> list[RunRow]:
    return [r for r in history(world.root) if r.kind == "run" and (not sources or r.source in sources)]


def checks_of(world: World) -> dict[str, RunRow]:
    """The last row of a stage after the fetch, by source."""
    return {r.source: r for r in history(world.root) if r.kind == "check"}


def spoil(path: Path) -> None:
    """Cut a file short, as a full disk or a pulled plug does."""
    path.write_bytes(path.read_bytes()[:-20])


def newer(world: World) -> None:
    """The publisher edits the layer."""
    layer = world.publishers.layer
    features = recorded_features()
    features[0]["attributes"] = {**features[0]["attributes"], "objectid": features[0]["attributes"]["objectid"]}
    text = next(k for k, v in features[0]["attributes"].items() if isinstance(v, str))
    features[0]["attributes"][text] += " (edited)"
    layer.features = features
    layer.layer = {**layer.layer, "editingInfo": {"lastEditDate": 1_760_000_000_000}}
    layer.etag = '"v2"'


def published_of(world: World, source: str) -> dict[str, str]:
    return {path: sha for path, sha in world.published.items() if source in path}


# -- hosts


def test_a_host_that_does_not_answer_is_left_alone_after_three_of_its_sources(tmp_path: Path) -> None:
    dead = {f"au_x_dead{n}": copy_at(DEAD) for n in range(5)}
    publishers = Hosts({DEAD: transient()})
    world = world_of(tmp_path, publishers, **dead)
    world.run()
    assert [r.status for r in rows_of(world, *dead)] == ["failed"] * 3
    assert [r.status for r in rows_of(world, GOOD)] == ["ok"], "another host is not held up"
    asked = publishers.sent[DEAD]
    said = f"{DEAD} is left alone until 2026-12-24T00:00Z: 5 sources wait for it"
    assert said in world.lines
    assert said in cli(world, "status", "--offline", "--work", str(world.work))[1]
    found = world.states(*dead)
    assert Counter(s.state for s in found.values()) == {"failing": 3, "due": 2}, "what was not asked has not failed"

    world.run(AT + HOUR)
    assert publishers.sent[DEAD] == asked, "the record holds from one run to the next"

    publishers.failing.clear()
    world.lines.clear()
    world.run(AT + 2 * DAY)
    assert Counter(r.status for r in rows_of(world, *dead)) == {"failed": 3, "ok": 5}
    assert not any("left alone" in line for line in world.lines)


def test_an_answer_ends_the_count_and_a_good_host_is_not_written_down(tmp_path: Path) -> None:
    dead = {f"au_x_dead{n}": copy_at(DEAD) for n in range(4)}
    publishers = Hosts({DEAD: transient()})
    world = world_of(tmp_path, publishers, **dead)
    world.run(sources=("au_x_dead0", "au_x_dead1"))
    publishers.failing.clear()
    world.run(AT + HOUR, sources=("au_x_dead2",))
    publishers.failing[DEAD] = transient()
    world.run(AT + 2 * HOUR, sources=("au_x_dead3",))
    kept = [json.loads(line) for line in (world.work / FILE).read_text().splitlines()]
    assert [row["ok"] for row in kept] == [False, False, True, False]
    world.run(AT + 3 * HOUR, sources=(GOOD,))
    assert len((world.work / FILE).read_text().splitlines()) == 4
    assert not any("left alone" in line for line in world.lines)


def test_a_host_that_names_an_hour_is_not_asked_before_it(tmp_path: Path) -> None:
    host = "busy.test"
    busy = {f"au_x_busy{n}": copy_at(host) for n in range(2)}
    away = errors.HostAwayError("HTTP 429", host=host, status=429, retry_after=3600)
    publishers = Hosts({host: away})
    world = world_of(tmp_path, publishers, **busy)
    world.run()
    (row,) = rows_of(world, *busy)
    assert (row.status, row.error_class) == ("failed", "transient")
    asked = publishers.sent[host]
    assert f"{host} is left alone until 2026-12-23T01:00Z: 2 sources wait for it" in world.lines

    publishers.failing.clear()
    world.run(AT + HOUR / 2)
    assert publishers.sent[host] == asked, "not by the other source either"
    world.run(AT + 2 * HOUR)
    assert [r.status for r in rows_of(world, *busy)] == ["failed", "ok"], "and then by the source that did not fail"


PAGED = sorted(kind for kind, cls in registry.registered().items() if issubclass(cls, Paged))


@pytest.mark.parametrize("kind", PAGED)
def test_no_page_is_asked_for_in_halves_of_a_host_that_wants_no_request(kind: str) -> None:
    assert {"arcgis", "arcgis_image", "wfs"} <= set(PAGED)
    halved: list[Exception] = []

    def smaller(_: Any, error: Exception) -> None:
        halved.append(error)

    connector: Any = object.__new__(registry.registered()[kind])
    connector.smaller = smaller
    unit: Any = SimpleNamespace(ask=None)

    def fails(error: Exception) -> Callable[[Any], Any]:
        def get(_: Any) -> Any:
            raise error

        return get

    away = errors.HostAwayError("HTTP 429", host="a.test", status=429)
    with pytest.raises(TransientError):
        Paged.fetch(connector, unit, fails(away))  # pyright: ignore[reportArgumentType]
    assert halved == []
    with pytest.raises(TransientError):
        Paged.fetch(connector, unit, fails(transient()))  # pyright: ignore[reportArgumentType]
    assert len(halved) == 1, "a server error may be the page's"


def test_a_host_is_sent_one_request_at_a_time_whichever_sources_it_is_for(tmp_path: Path) -> None:
    """Two collections whose entries are on two hosts and whose files are on a third."""
    web = reports(4)
    other = "au_x_more_files"
    collection = {**COLLECTION, "options": {"from": LISTING}}
    world = world_of(
        tmp_path,
        Publishers(web),
        LISTING,
        **{FILES: collection, other: {**collection, "url": "https://second.test"}},
    )
    pause, guard = 0.05, threading.Lock()
    under_way: Counter[str] = Counter()
    most: Counter[str] = Counter()
    times: dict[str, list[tuple[float, float]]] = {}

    def opener(req: Any, timeout: float) -> Any:
        host = host_of(req.full_url)
        started = time.monotonic()
        with guard:
            under_way[host] += 1
            most[host] = max(most[host], under_way[host])
        time.sleep(0.01)
        try:
            return web(req, timeout)
        finally:
            with guard:
                under_way[host] -= 1
                times.setdefault(host, []).append((started, time.monotonic()))

    pace, config = Pace(), FetchConfig(default_interval_s=pause)

    def http(_: Any) -> Client:
        return Client(opener=opener, config=config, pace=pace, log=lambda _: None)

    asyncio.run(
        cycle_module.cycle(
            world.url,
            world.work,
            world.catalog,
            world.source_repo,
            world.facets_repo,
            Options(floor_bytes=0),
            http=http,
            staging=test_cycle.LocalObjectStore(tmp_path / "staged"),
            now=lambda: AT,
            log=world.lines.append,
        )
    )
    assert [r.status for r in rows_of(world, FILES, other)][:2] == ["ok", "ok"], world.lines
    files = urlsplit(next(iter(web.routes))).netloc
    assert len(times[files]) >= 8 and set(most.values()) == {1}
    assert all(after[0] - before[1] >= pause * 0.9 for before, after in pairwise(times[files]))


# -- waits


@pytest.mark.parametrize(
    "error", [TransientError("no answer"), RefusedError("no"), ChangedShapeError("another page"), MemoryError()]
)
def test_a_source_that_failed_waits_for_another_day_whatever_the_cause(error: Exception, tmp_path: Path) -> None:
    publishers = Hosts()
    world = world_of(tmp_path, publishers)
    publishers.failing[host_of(ENTRIES[GOOD]["url"])] = error
    asked = [day for day in range(15) if _is_asked(world, AT + day * DAY)]
    assert asked == [0, 1, 3, 7, 14]
    sent = publishers.sent.total()
    world.run(AT + 14 * DAY + HOUR)
    assert publishers.sent.total() == sent
    assert "next try 2027-01-12T12:00Z" in world.states(GOOD, at=AT + 14 * DAY + HOUR)[GOOD].reason


def _is_asked(world: World, at: datetime) -> bool:
    before = len(rows_of(world))
    world.run(at)
    return len(rows_of(world)) > before


def test_a_held_source_is_not_fetched_on_the_days_between(tmp_path: Path) -> None:
    world = world_of(tmp_path)
    world.run(AT - WEEK)
    newer(world)
    world.publishers.layer.features = recorded_features()[:1]
    asked = [day for day in range(14) if _is_asked(world, AT + day * DAY)]
    assert {r.status for r in rows_of(world)[1:]} == {"held"} and asked == [0, 1, 3, 7]


def test_a_daily_source_is_asked_by_every_run_of_a_daily_timer(tmp_path: Path) -> None:
    world = world_of(tmp_path)
    catalogue(world.catalog, extra={GOOD: {**ENTRIES[GOOD], "cadence": "daily"}})
    minutes = (0, 7, -4, 2, -9, 11, -1)
    assert all(_is_asked(world, AT + n * DAY + timedelta(minutes=m)) for n, m in enumerate(minutes))


@pytest.mark.parametrize("is_held", [True, False], ids=["held", "failed"])
@pytest.mark.parametrize("mended", ["entry", "reader"])
def test_a_source_that_was_mended_is_tried_at_the_next_run(
    mended: str, is_held: bool, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    world = world_of(tmp_path)
    world.run(AT - WEEK)
    newer(world)
    if is_held:
        world.publishers.layer.features = recorded_features()[:1]
    else:
        host = host_of(ENTRIES[GOOD]["url"])
        world.publishers.failing[host] = ChangedShapeError("another page")  # type: ignore[attr-defined]
    for day in (0, 1):
        world.run(AT + day * DAY)
    assert not _is_asked(world, AT + DAY + HOUR)

    def another(_: str) -> bytes:
        return b"another reader"

    if mended == "entry":
        catalogue(world.catalog, extra={GOOD: {**ENTRIES[GOOD], "options": {"page_size": 1000}}})
    else:
        monkeypatch.setattr(fill_module, "_code_of", another)
    assert world.states(GOOD, at=AT + DAY + HOUR)[GOOD].state == ("held" if is_held else "failing")
    assert _is_asked(world, AT + DAY + HOUR)
    assert not _is_asked(world, AT + DAY + 2 * HOUR), "once: it failed again as it is now"


def test_a_hold_that_is_accepted_is_tried_at_once(tmp_path: Path) -> None:
    world = world_of(tmp_path)
    world.run(AT - WEEK)
    newer(world)
    world.publishers.layer.features = recorded_features()[:1]
    for day in (0, 1):
        world.run(AT + day * DAY)
    world.run(AT + DAY + HOUR, accept=frozenset({GOOD}))
    assert [r.status for r in rows_of(world)] == ["ok", "held", "held", "ok"]


# -- what cannot be read


def test_a_stored_table_that_cannot_be_read_is_made_again_with_no_request(tmp_path: Path) -> None:
    world = world_of(tmp_path, None, au_x_other=copy_at("other.test"))
    assert world.run() == 0, world.lines
    before, asked = world.published, len(world.publishers.asked)
    tables = sorted((world.root / tables_prefix(GOOD)).rglob("*.parquet"))
    good = {p: p.read_bytes() for p in tables}
    for path in tables:
        spoil(path)
    newer(world)
    assert world.run(AT + HOUR) == 0, world.lines
    assert good and {p: p.read_bytes() for p in tables} == good
    assert len(world.publishers.asked) == asked and world.published == before

    spoil(tables[0])
    assert world.run(AT + WEEK) == 0, world.lines
    assert [r.status for r in rows_of(world)] == ["ok"] * 4, "both are fetched and sent as if nothing had been wrong"
    assert {s.state for s in world.states(GOOD, "au_x_other", at=AT + WEEK).values()} == {"live"}


def test_a_statement_file_that_cannot_be_read_is_made_again(tmp_path: Path) -> None:
    world = world_of(tmp_path)
    assert world.run() == 0, world.lines
    path, before = world.root / facet_path("statement", GOOD, 0), world.published
    good = path.read_bytes()
    spoil(path)
    assert world.run(AT + HOUR) == 0, world.lines
    assert path.read_bytes() == good and world.published == before


def test_stored_sites_that_cannot_be_read_are_said_and_never_given_new_ids(tmp_path: Path) -> None:
    world = world_of(tmp_path, None, au_x_other=copy_at("other.test"))
    assert world.run() == 0, world.lines
    path = world.root / facet_path("site", "all", 0)
    spoil(path)
    spoiled, facets = path.read_bytes(), {p: h for p, h in world.published.items() if "facets" in p.split("/")[1]}
    newer(world)
    assert world.run(AT + WEEK) == 1, world.lines
    assert path.read_bytes() == spoiled
    assert facets and {p: h for p, h in world.published.items() if p in facets} == facets
    found = world.states(GOOD, "au_x_other", at=AT + WEEK)
    assert found["site"].needs_person and found["au_x_other"].state == found[GOOD].state == "live"


def test_a_source_whose_entry_cannot_be_read_sends_nothing_and_is_named(tmp_path: Path) -> None:
    world = world_of(tmp_path, None, au_x_other=copy_at("other.test"))
    assert world.run() == 0, world.lines
    before = published_of(world, GOOD)
    newer(world)
    world.run(AT + WEEK, is_unpublished=True)  # new tables wait here
    catalogue(world.catalog, extra={GOOD: {**ENTRIES[GOOD], "nativ_id": "x"}, "au_x_other": copy_at("other.test")})
    assert world.run(AT + WEEK + HOUR) == 1, world.lines
    assert before and published_of(world, GOOD) == before
    found = world.states(GOOD, "au_x_other", at=AT + WEEK + HOUR)
    assert found[GOOD].needs_person and found[GOOD].command == f"check {GOOD}"
    assert found["au_x_other"].state == "live"
    held = asyncio.run(column_held(FsFiles(world.url), Catalogue(world.catalog), [GOOD, "au_x_other", "au_x_gone"]))
    assert held == {GOOD}, "a rehearsal leaves it out too"


def test_a_country_file_that_is_not_yaml_costs_its_own_country(tmp_path: Path) -> None:
    world, theirs = world_of(tmp_path), "nz_x_layer"
    file = world.catalog / "sources" / "nz.yaml"
    file.write_text(yaml.safe_dump({theirs: copy_at("nz.test", country="NZ")}))
    assert world.run() == 0, world.lines
    before, sent = world.published, dict(world.publishers.sent)  # type: ignore[attr-defined]
    assert published_of(world, theirs)
    file.write_text(file.read_text() + "broken: [\n")
    newer(world)
    world.lines.clear()
    assert world.run(AT + WEEK) == 1, world.lines
    said = [line for line in world.lines if "nz.yaml" in line]
    assert len(said) == 1 and "not valid YAML at line" in said[0]
    assert world.publishers.sent["nz.test"] == sent["nz.test"]  # type: ignore[attr-defined]
    assert world.states(GOOD, at=AT + WEEK)[GOOD].state == "live"
    now = world.published
    assert published_of(world, theirs) == {p: h for p, h in before.items() if theirs in p}
    shared = {p: h for p, h in before.items() if "minetl-facets" in p or p.endswith("source/README.md")}
    assert len(shared) > 1 and {p: now.get(p) for p in shared} == shared
    code, output = cli(world, "status", "--offline")
    assert code == 1 and output.count("nz.yaml") == 1 and "not valid YAML at line" in output, output

    file.write_text(yaml.safe_dump({theirs: copy_at("nz.test", country="NZ")}))
    assert world.run(AT + WEEK + HOUR) == 0, "mended, it is as if nothing had been wrong"


def test_a_snapshot_that_cannot_be_read_keeps_its_card_and_the_run_ends(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    world = world_of(tmp_path, None, au_x_other=copy_at("other.test"))
    assert world.run() == 0, world.lines
    before = world.published
    for path in (world.root / snapshot_prefix("au_x_other")).glob("*.json"):
        spoil(path)
    newer(world)
    monkeypatch.setattr(cycle_module.card_and_clear, "__defaults__", (0,))  # the store is over its limit
    raw, cleared = ([p for p in (world.root / "raw" / s).rglob("*") if p.is_file()] for s in ("au_x_other", GOOD))
    assert world.run(AT + WEEK) == 0, world.lines
    now = world.published
    assert world.states(GOOD, at=AT + WEEK)[GOOD].state == "live" and published_of(world, GOOD) != before
    stays = {p: h for p, h in before.items() if p.startswith(SOURCE_REPO) and ("au_x_other" in p or "README" in p)}
    assert len(stays) == 5 and {p: now.get(p) for p in stays} == stays  # a body, a snapshot, a table and two pages
    assert raw and all(p.is_file() for p in raw), "nor is anything of it cleared"
    assert cleared and not any(p.is_file() for p in cleared), "as the other's is"
    assert world.states("au_x_other", at=AT + WEEK)["au_x_other"].state == "failing"
    assert world.run(AT + WEEK + DAY) == 1, "after a day a person is asked for"


# -- publishing


class Refusing(FilePublisher):
    """A Hub that refuses the token: at the first request, or only when something is sent."""

    status, is_good, at_once = 401, False, True

    def _judge(self) -> None:
        if not self.is_good:
            request = httpx2.Request("POST", "https://hub.test/api")
            raise refusal(self.status, request)

    def ensure(self) -> None:
        if self.at_once:
            self._judge()
        super().ensure()

    def commit(self, parent: str | None, add: Mapping[str, Path], delete: Any, message: str) -> str:
        self._judge()
        return super().commit(parent, add, delete, message)


def refusal(status: int, request: httpx2.Request) -> Exception:
    from huggingface_hub.errors import HfHubHTTPError

    return HfHubHTTPError(str(status), response=httpx2.Response(status, request=request))


@pytest.mark.parametrize("status", [401, 403])
@pytest.mark.parametrize("at_once", [True, False], ids=["the first request", "a commit"])
def test_a_refused_token_stops_publishing_and_nothing_else(tmp_path: Path, status: int, at_once: bool) -> None:
    mine = (GOOD, "au_x_one", "au_x_two")
    world = world_of(tmp_path, None, au_x_one=copy_at("one.test"), au_x_two=copy_at("two.test"))
    repo = Refusing(tmp_path / "source-repo", SOURCE_REPO)
    repo.status, repo.at_once = status, at_once
    world.source_repo = repo
    assert world.run() == 2, world.lines
    assert [r.status for r in rows_of(world)] == ["ok"] * 3
    assert all(list((world.root / tables_prefix(s)).rglob("*.parquet")) for s in mine)
    assert set(checks_of(world)) == {"publish"}, "no source is said to have failed"
    found = world.states(*mine)
    assert found["publish"].needs_person and "the Hub refused the credential" in found["publish"].reason
    assert not any(found[s].needs_person for s in mine)
    assert "the run could not work: the Hub refused the credential" in world.lines

    asked, repo.is_good = len(world.publishers.asked), True
    assert world.run(AT + HOUR) == 0, world.lines
    assert len(world.publishers.asked) == asked
    found = world.states(*mine)
    assert {found[s].state for s in mine} == {"live"} and "publish" not in found


# -- the end of a run


@pytest.mark.parametrize("status", ["failed", "ok"], ids=["a table", "a collection"])
def test_a_source_has_four_turns_in_a_run(status: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    world = world_of(tmp_path)
    passes: list[list[str]] = []

    async def fill(*args: Any, run_id: str, **_: Any) -> list[RunRow]:
        passes.append(list(args[4]))
        assert len(passes) < 10, "the run does not end"
        at = AT.isoformat()
        rows = [RunRow(s, run_id, "run", at, at, status, "transient", CAPPED, changed_unit_count=1) for s in args[4]]
        for row in rows:
            record(world.root, row)
        return rows

    monkeypatch.setattr(cycle_module, "fill", fill)
    world.run()
    assert passes == [[GOOD]] * 4 + [[]]


def test_a_table_that_is_cut_for_a_week_needs_a_person(tmp_path: Path) -> None:
    world = world_of(tmp_path)

    def cut(at: datetime) -> None:
        said = at.isoformat()
        record(world.root, RunRow(GOOD, "r", "run", said, said, "failed", "transient", CAPPED))

    found = world.states(GOOD)[GOOD]
    for day in range(8):
        cut(AT + day * DAY)
        found = world.states(GOOD, at=AT + day * DAY)[GOOD]
        assert (found.state, found.needs_person) == ("due", day == 7), day
    assert "stopped at the time cap 8 times since 2026-12-23 with no whole fetch" in found.reason


def test_no_fetch_starts_without_room_for_it(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    others = {f"au_x_{name}": copy_at(f"{name}.test") for name in ("one", "two")}
    world = world_of(tmp_path, None, **others)
    needed = 8 * 1024**3

    def options(**kw: Any) -> Options:
        given: dict[str, Any] = {**kw, "floor_bytes": 2 * needed, "parallel": 1}
        return Options(**given)

    def free(_: Path) -> int:
        return needed - 1 if world.publishers.asked else needed  # it fills up while the first is fetched

    def trimmed(*_: Any) -> bool:
        return True

    monkeypatch.setattr(test_cycle, "Options", options)
    monkeypatch.setattr(cycle_module, "trim", trimmed)
    monkeypatch.setattr(cycle_module, "_free", free)
    assert world.run() == 2, world.lines
    (row,) = rows_of(world)
    assert row.status == "ok" and len({host_of(url) for url in world.publishers.asked}) == 1
    assert f"the run could not work: stopped fetching: less than {needed} bytes free on the disk" in world.lines
    left = {GOOD, *others} - {row.source}
    found = world.states(row.source, *left)
    assert {found[s].state for s in left} == {"due"} and found[row.source].state == "live"
    assert found["run"].needs_person and "stopped fetching" in found["run"].reason
    assert needed == cycle_module.RESERVE_BYTES == cycle_module.FLOOR_BYTES // 2


def test_a_fault_of_ours_ends_the_run_with_its_summary_and_place(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    world = world_of(tmp_path)

    def broken(*_: Any) -> None:
        raise ZeroDivisionError("a value of the data")

    with monkeypatch.context() as patch:
        patch.setattr(fill_module, "record", broken)
        assert world.run() == 2, world.lines
    (said,) = [line for line in world.lines if line.startswith("the run could not work")]
    assert "stopped: ZeroDivisionError at runner/fill.py:" in said
    assert any(line.startswith("due 1") for line in world.lines), "the counts by state"
    kept = "\n".join(world.lines) + (world.root / "runs.jsonl").read_text()
    assert "a value of the data" not in kept
    code, output = cli(world, "status", "--offline")
    assert code == 1 and "the run of 2026-12-23T00:00Z stopped: ZeroDivisionError at runner/fill.py:" in output
    assert "a value of the data" not in output

    assert world.run(AT + HOUR) == 0, world.lines
    assert "run" not in world.states(GOOD)


# -- usage data

_SPY = """
import importlib.abc, os, sys
class Spy(importlib.abc.MetaPathFinder):
    def find_spec(self, name, path, target=None):
        if name == "cocoindex":
            print(os.environ.get("COCOINDEX_DISABLE_USAGE_TRACKING"))
            sys.meta_path.remove(self)
sys.meta_path.insert(0, Spy())
import {module}
import cocoindex
"""


@pytest.mark.parametrize("module", ["minetl.runner.__main__", "minetl.engine.readable", "minetl.connectors.access"])
def test_the_engine_is_told_to_send_nothing_before_it_is_loaded(module: str) -> None:
    env = {k: v for k, v in os.environ.items() if k != "COCOINDEX_DISABLE_USAGE_TRACKING"}
    env["PYTHONPATH"] = os.pathsep.join(p for p in sys.path if p)
    done = subprocess.run([sys.executable, "-c", _SPY.format(module=module)], env=env, capture_output=True, text=True)
    assert (done.returncode, done.stdout) == (0, "1\n"), done.stderr


# -- together


def test_a_run_with_four_faults_does_the_rest_and_says_each(tmp_path: Path) -> None:
    """A host that is down, a table that is spoiled, a country file that is broken and a token that is refused."""
    dead = {f"au_x_dead{n}": copy_at(DEAD) for n in range(4)}
    world = world_of(tmp_path, Hosts({DEAD: transient()}), **dead, au_x_other=copy_at("other.test"))
    file = world.catalog / "sources" / "nz.yaml"
    file.write_text(yaml.safe_dump({"nz_x_layer": copy_at("nz.test", country="NZ")}))
    assert world.run(sources=(GOOD, "nz_x_layer")) == 0, world.lines
    table = next((world.root / tables_prefix(GOOD)).rglob("*.parquet"))
    good = table.read_bytes()
    spoil(table)
    file.write_text("nz_x_layer: [\n")
    world.source_repo = Refusing(tmp_path / "source-repo", SOURCE_REPO)
    world.lines.clear()
    assert world.run(AT + HOUR) == 2, world.lines
    assert table.read_bytes() == good and [r.status for r in rows_of(world, "au_x_other")] == ["ok"]
    assert next((world.root / tables_prefix("au_x_other")).rglob("*.parquet")).is_file()
    code, output = cli(world, "status", "--offline", "--work", str(world.work))
    assert code == 1
    for said in (DEAD, "nz.yaml: not valid YAML", "the Hub refused the credential"):
        assert said in output, output
