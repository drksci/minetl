"""The driver that resumes: what CocoIndex 1.4.0 was seen to do (`cocoindex-sources`, design section 11), held on the
real module, and what is ours round it. No network."""

from __future__ import annotations

import asyncio
import json
import os
import pickle
import signal
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Iterable, Mapping
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, cast

import pyarrow as pa
import pytest
from fakes import LAYER_URL, FakeArcgis, transient
from test_minetl_arcgis_gappy import GappyArcgis
from test_minetl_wfs import CSV, URL, FakeWfs

import minetl.engine.fetch as fetch_module
from minetl.connectors import registry
from minetl.connectors.drive import Ask, Body, Fetched, Get, Getter, Unit, Want
from minetl.connectors.file import FileConnector
from minetl.connectors.kind import Kind
from minetl.connectors.ports import UNFINISHED_FOR_S, ConnectorContext, ConnectorSpec, Options, Page, Probe
from minetl.connectors.wfs import WfsConnector
from minetl.contracts import sha256_hex
from minetl.core.errors import TransientError
from minetl.core.http import HttpClient, HttpResponse
from minetl.engine.fetch import driver
from minetl.landing.check import classify
from minetl.landing.connector import ConnectorAdapter
from minetl.landing.land import SuspiciousDropError, land
from minetl.landing.ports import PLAIN, Drive, FetchMark, Kept, LastFetch, Snapshot
from minetl.landing.raw import StoreRaw
from minetl.store.files import FsFiles
from rebuild.serving import CASES, Served, adapter, connector, source_spec

SOURCE = "xx_test_many"
AT = datetime(2026, 12, 24, tzinfo=UTC)


class Publisher:
    """Serves a body for each address and notes what was asked, and how many requests were ever in flight at once."""

    def __init__(self, names: Iterable[str] = "abc", during: Callable[[str], None] = lambda _: None) -> None:
        self.names, self.during = list(names), during
        self.asked: list[str] = []
        self.most = self._now = 0
        self._lock = threading.Lock()

    def get(self, url: str, params: Mapping[str, str | int] | None = None, **kw: Any) -> HttpResponse:
        with self._lock:
            self.asked.append(url)
            self._now += 1
            self.most = max(self.most, self._now)
        try:
            self.during(url)
        finally:
            with self._lock:
                self._now -= 1
        body = f"body of {url}".encode()
        if to := kw.get("to"):
            to.write_bytes(body)
            return HttpResponse(200, {}, b"")
        return HttpResponse(200, {}, body)


class Many(Kind):
    """A file for each name. `b` gives two bodies and `none` gives none."""

    Options = Options
    spools = True
    marker: str = "1"
    is_strong: bool = True

    def __init__(self, publisher: Publisher, marker: str = "1", *, is_strong: bool = True) -> None:
        spec = ConnectorSpec(source_id=SOURCE, kind="file", url="https://x.test")
        super().__init__(spec, Options(), ConnectorContext(http=cast("HttpClient", publisher), staging=cast("Any", 0)))
        self.publisher, self.marker, self.is_strong = publisher, marker, is_strong

    def mark(self, get: Get) -> Mapping[str, Probe]:
        return {"data": Probe(fingerprint=self.marker, strong=self.is_strong)}

    def units(self, get: Get) -> Iterable[Unit]:
        return [Unit("data", name, Ask(name), "text/csv") for name in self.publisher.names]

    def fetch(self, unit: Unit, get: Get) -> Fetched:
        if unit.key == "none":
            return Fetched()
        to = get.spool(unit.key)
        reply = get(unit.ask, to)
        return Fetched((to or reply.body, *([b"beside b"] if unit.key == "b" else [])))

    def parse(self, bodies: Iterable[Body]) -> Mapping[str, pa.Table]:
        return {"data": pa.table({"body": [b.read() for b in bodies]})}


def store_raw(tmp: Path) -> StoreRaw:
    return StoreRaw(FsFiles(f"file://{tmp / 'store'}"), tmp / "work")


def many(publisher: Publisher, marker: str = "1", **said: Any) -> ConnectorAdapter:
    is_strong = said.pop("is_strong", True)
    http = cast("HttpClient", publisher)
    return ConnectorAdapter(
        SOURCE, lambda _: Many(publisher, marker, is_strong=is_strong), http, request=lambda: "asked", **said
    )


def drive(raw: StoreRaw, at: datetime = AT) -> Drive:
    return driver(raw, lambda: at)


def go(raw: StoreRaw, publisher: Publisher, at: datetime = AT, **want: Any) -> list[Page]:
    """One pass of the driver, without `land`."""
    said: dict[str, Any] = {"request": "asked", "version": "1", **want}
    wanted = Want(**said)
    return list(drive(raw, at).go(Many(publisher), Getter(cast("HttpClient", publisher)), wanted))


def files(folder: Path) -> dict[str, bytes]:
    return {p.relative_to(folder).as_posix(): p.read_bytes() for p in sorted(folder.rglob("*")) if p.is_file()}


def records(raw: StoreRaw) -> list[Path]:
    return sorted((raw.folder(SOURCE) / "files").glob("*.json"))


# -- 2.1 the component ----------------------------------------------------------------------------------------------


def test_an_unchanged_file_is_not_fetched(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    fetched: list[str] = []
    before = FileConnector.fetch

    def counted(self: FileConnector, unit: Unit, get: Get) -> Fetched:
        fetched.append(unit.key)
        return before(self, unit, get)

    monkeypatch.setattr(FileConnector, "fetch", counted)
    raw = store_raw(tmp_path)

    async def once(body: bytes) -> str:
        return (await land(adapter(CASES["file"].spec, Served(body)), raw, drive(raw))).snapshot_id

    first = asyncio.run(once(CSV.encode()))
    assert fetched == ["document"]
    assert asyncio.run(once(CSV.encode())) == first and fetched == ["document"]
    assert asyncio.run(once(CSV.encode() + b"9,9,9\n")) != first and fetched == ["document"] * 2


_CHILD = """
import importlib.util, sys
from pathlib import Path
said = importlib.util.spec_from_file_location("minetl.engine.fetch", sys.argv[1])
module = importlib.util.module_from_spec(said)
sys.modules["minetl.engine.fetch"] = module
said.loader.exec_module(module)
from rebuild.test_engine_fetch import Publisher, go, store_raw
publisher = Publisher()
go(store_raw(Path(sys.argv[2])), publisher)
print("asked", *publisher.asked)
"""


def test_an_edit_to_the_component_fetches_nothing(tmp_path: Path) -> None:
    """Each run is a process of its own with its own copy of the module. Raising `version` fetches again, which shows
    that an edit would have been seen."""
    text = Path(fetch_module.__file__).read_text()
    head = "    record, following = await coco.use_context(_FETCHER)"
    called = "        get = _OneInMemory("
    assert text.count(head) == 1 and text.count("version=1)") == 1 and text.count(called) == 1
    path = os.pathsep.join([*(p for p in sys.path if p), str(Path(__file__).parents[1])])

    def asked(name: str, module: str) -> list[str]:
        copy = tmp_path / name
        copy.write_text(module)
        run = [sys.executable, "-c", _CHILD, str(copy), str(tmp_path / "source")]
        said = subprocess.run(run, env={**os.environ, "PYTHONPATH": path}, capture_output=True, text=True, check=True)
        return said.stdout.split()[1:]

    assert asked("as_is.py", text) == ["a", "b", "c"]
    assert asked("same.py", text) == []
    assert asked("edited.py", text.replace(head, f"    edited = 1 + 1  # noqa: F841\n{head}")) == []
    assert asked("callee.py", text.replace(called, f"        edited = 1 + 1  # noqa: F841\n{called}")) == []
    assert asked("version.py", text.replace("version=1)", "version=2)")) == ["a", "b", "c"]


def test_a_new_marker_or_request_is_fetched_and_a_unit_no_longer_listed_loses_its_record(tmp_path: Path) -> None:
    raw, publisher = store_raw(tmp_path), Publisher()
    go(raw, publisher)
    go(raw, publisher)
    assert publisher.asked == ["a", "b", "c"]
    go(raw, publisher, version="2")
    go(raw, publisher, version="2", request="other")
    assert publisher.asked == ["a", "b", "c"] * 3
    publisher.names.remove("b")
    pages = go(raw, publisher, version="2", request="other")
    assert len(pages) == len(records(raw)) == 2 and len(publisher.asked) == 9


def test_state_that_cannot_be_read_is_discarded(tmp_path: Path) -> None:
    raw, publisher = store_raw(tmp_path), Publisher()
    pages = go(raw, publisher)
    (state,) = [p for p in (raw.folder(SOURCE) / "state").rglob("data.mdb")]
    state.write_bytes(b"not a database" * 1000)
    assert go(raw, publisher) == pages and publisher.asked == ["a", "b", "c"] * 2


# -- 2.2 the two checks of the work folder --------------------------------------------------------------------------


def test_a_record_without_its_body_is_fetched_again(tmp_path: Path) -> None:
    raw, publisher = store_raw(tmp_path), Publisher()
    pages = go(raw, publisher)
    next(p for p in raw.scratch(SOURCE).iterdir() if p.is_file() and p.read_bytes() == b"body of b").unlink()
    assert go(raw, publisher, AT + timedelta(minutes=5)) == pages and publisher.asked == ["a", "b", "c", "b"]
    waiting = {p.stem for p in raw.scratch(SOURCE).iterdir() if p.is_file()}
    assert waiting == {cast("Kept", p).sha256 for p in pages}


def _said(**changed: Any) -> Callable[[bytes], bytes]:
    return lambda whole: json.dumps(json.loads(whole) | changed).encode()


def _instead(body: bytes) -> Callable[[bytes], bytes]:
    return lambda _: body


@pytest.mark.parametrize(
    "spoiled",
    [
        None,
        _instead(b'[{"sha'),
        _said(fetched_at="2026-13-45T00:00:00+00:00"),
        _said(fetched_at="2026-12-23T00:00:00"),
        _said(fetched_at=None),
        _said(bodies=[["not a hash", 1, "json"]]),
        _said(bodies=[["0" * 64, -1, "json"]]),
        _said(bodies=[["0" * 64, 1, "../x"]]),
        _said(bodies="ab"),
        _said(steps=3),
        _said(version=3),
        _instead(b"[]"),
        _instead(b"\xff{}"),
    ],
    ids=["gone", "cut short", "no date", "no zone", "null date", "no hash", "no size", "no extension", "no bodies",
         "no steps", "no version", "a list", "no text"],
)  # fmt: skip
def test_a_finished_unit_whose_record_cannot_be_read_is_fetched_again_and_no_other(
    tmp_path: Path, spoiled: Callable[[bytes], bytes] | None
) -> None:
    raw, publisher = store_raw(tmp_path), Publisher()
    pages = go(raw, publisher)
    record = records(raw)[0]
    record.unlink() if spoiled is None else record.write_bytes(spoiled(record.read_bytes()))
    later = AT + timedelta(minutes=5)
    assert go(raw, publisher, later) == pages and len(publisher.asked) == 4
    assert go(raw, publisher, later) == pages and len(publisher.asked) == 4, "its record is whole again"


def test_what_was_fetched_waits_for_the_next_attempt_when_the_commit_fails(tmp_path: Path) -> None:
    class Full(FsFiles):
        async def write(self, path: str, data: bytes) -> None:
            raise OSError("the disk is full")

    publisher = Publisher()

    async def attempt(raw: StoreRaw) -> int:
        try:
            return len((await land(many(publisher), raw, drive(raw))).units)
        finally:
            await raw.discard(SOURCE)  # as `fill` does after each attempt

    with pytest.raises(OSError):
        asyncio.run(attempt(StoreRaw(Full(f"file://{tmp_path / 'store'}"), tmp_path / "work")))
    raw = store_raw(tmp_path)
    assert asyncio.run(attempt(raw)) == 4 and publisher.asked == ["a", "b", "c"]
    assert not raw.scratch(SOURCE).exists(), "they are stored now, and wait no more"
    assert asyncio.run(attempt(raw)) == 4 and publisher.asked == ["a", "b", "c"]


def test_under_a_weak_marker_what_was_received_is_used_for_twelve_hours(tmp_path: Path) -> None:
    raw, publisher, weak = store_raw(tmp_path), Publisher(), frozenset({"1"})
    hours = timedelta(seconds=UNFINISHED_FOR_S)
    go(raw, publisher, weak=weak)
    go(raw, publisher, AT + hours, weak=weak)
    go(raw, publisher, AT + hours * 9)  # a strong marker says that nothing changed, however long ago
    assert publisher.asked == ["a", "b", "c"]
    go(raw, publisher, AT + hours + timedelta(minutes=1), weak=weak)
    assert publisher.asked == ["a", "b", "c"] * 2
    go(raw, publisher, AT + hours * 9, version="2", weak=frozenset({"2"}))  # another whole fetch was made since
    assert publisher.asked == ["a", "b", "c"] * 3


@pytest.mark.parametrize(("is_strong", "days", "again"), [(True, 1, False), (False, 1, True), (True, 31, True)])
def test_a_marker_that_proves_nothing_holds_until_the_next_whole_fetch(
    tmp_path: Path, is_strong: bool, days: int, again: bool
) -> None:
    raw, publisher = store_raw(tmp_path), Publisher()

    async def once(last: LastFetch | None) -> str:
        source = many(publisher, is_strong=is_strong)
        return (await land(source, raw, drive(raw), last=last, now=lambda: AT + timedelta(days=days))).snapshot_id

    held = asyncio.run(once(None))
    # a request that differs, so that the rule of `land` does not decide before the driver is asked
    last = LastFetch(held, AT.isoformat(), FetchMark("1", is_strong, "another request", {}, True))
    assert asyncio.run(once(last)) == held
    assert publisher.asked == ["a", "b", "c"] * (2 if again else 1)


# -- 2.3 an empty listing -------------------------------------------------------------------------------------------


def test_an_empty_listing_removes_no_record(tmp_path: Path) -> None:
    raw, publisher = store_raw(tmp_path), Publisher()

    async def once(**said: Any) -> int:
        return len((await land(many(publisher), raw, drive(raw), **said)).units)

    assert asyncio.run(once()) == 4
    held, stored = [p.name for p in records(raw)], files(tmp_path / "store")
    publisher.names.clear()
    with pytest.raises(SuspiciousDropError, match="nothing is listed"):
        asyncio.run(once())
    assert len(held) == 3 and [p.name for p in records(raw)] == held and files(tmp_path / "store") == stored
    assert asyncio.run(once(accept_drop=True)) == 0 and records(raw) == []


def test_a_shorter_listing_and_one_that_fails_take_nothing_out_of_the_store(tmp_path: Path) -> None:
    raw, publisher = store_raw(tmp_path), Publisher("acdefghijk")

    def landed(marker: str) -> Snapshot:
        return asyncio.run(land(many(publisher, marker), raw, drive(raw)))

    first, stored = landed("1"), files(tmp_path / "store")
    del publisher.names[8:]
    assert (len(first.units), len(landed("2").units)) == (10, 8)
    after = files(tmp_path / "store")
    assert stored.items() <= after.items(), "nothing that was stored is changed or gone"
    assert len({asyncio.run(raw.open(SOURCE, u)) for u in first.units}) == 10
    kept, broken = records(raw), many(publisher, "3")

    def failing(self: Many, get: Get) -> Iterable[Unit]:
        raise TransientError("the listing")

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(Many, "units", failing)
        with pytest.raises(TransientError):
            asyncio.run(land(broken, raw, drive(raw)))
    assert files(tmp_path / "store") == after and records(raw) == kept


# -- 2.4 the cap and the stop flag ----------------------------------------------------------------------------------


def test_a_capped_update_ends_by_itself_and_asks_for_nothing_more(tmp_path: Path) -> None:
    raw = store_raw(tmp_path)
    publisher = Publisher(during=lambda url: time.sleep(1.5) if url == "b" else None)

    async def once(**said: Any) -> int:
        return len((await land(many(publisher, **said), raw, drive(raw))).units)

    with pytest.raises(TransientError) as capped:
        asyncio.run(once(deadline=datetime.now(UTC) + timedelta(seconds=1.4)))
    assert classify(capped.value).value == "transient"
    assert publisher.asked == ["a", "b"], "the request in flight ended, and no other was sent"
    assert asyncio.run(once()) == 4 and publisher.asked == ["a", "b", "c"], "what was finished was kept"


def test_a_page_is_never_asked_for_twice_at_once(tmp_path: Path) -> None:
    started = threading.Event()

    def slow(url: str) -> None:
        if url == "b":
            started.set()
            time.sleep(1)

    raw, publisher = store_raw(tmp_path), Publisher(during=slow)

    async def cancelled_then_again() -> int:
        first = asyncio.create_task(land(many(publisher), raw, drive(raw)))
        await asyncio.to_thread(started.wait)
        first.cancel()
        with pytest.raises(asyncio.CancelledError):
            await first
        return len((await land(many(publisher), raw, drive(raw))).units)

    assert asyncio.run(cancelled_then_again()) == 4
    assert publisher.most == 1 and publisher.asked == ["a", "b", "c"]


# -- 2.5 one port, two drivers --------------------------------------------------------------------------------------


def _many() -> ConnectorAdapter:
    return many(Publisher(["a", "none", "b", "c"]))


WHOLE = [name for name, case in CASES.items() if not registry.is_collection(case.spec.kind)]


@pytest.mark.parametrize("name", ["many", *WHOLE])
def test_both_drivers_give_the_same(name: str, tmp_path: Path) -> None:
    """The units and bodies in the same order, and with them the store, byte for byte."""

    def source() -> ConnectorAdapter:
        return _many() if name == "many" else adapter(CASES[name].spec, CASES[name].serve())

    async def once(folder: str, drive_of: Callable[[StoreRaw], Drive]) -> list[tuple[str, str, int]]:
        raw = store_raw(tmp_path / folder)
        snapshot = await land(source(), raw, drive_of(raw), now=lambda: AT)
        return [(u.unit_id, u.sha256, u.byte_count) for u in snapshot.units]

    walked, resumed = asyncio.run(once("walked", lambda _: PLAIN)), asyncio.run(once("resumed", drive))
    assert walked == resumed and walked
    assert files(tmp_path / "walked" / "store") == files(tmp_path / "resumed" / "store")


# -- 4.2 one page in memory -----------------------------------------------------------------------------------------


def test_one_page_is_read_at_a_time_while_several_hosts_are_asked(tmp_path: Path) -> None:
    guard, together = threading.Lock(), threading.Barrier(3)
    now = {"asked": 0, "read": 0}
    most = dict(now)

    def count(what: str, by: int) -> None:
        with guard:
            now[what] += by
            most[what] = max(most[what], now[what])

    class Host(FakeWfs):
        def get(self, url: str, params: Mapping[str, str | int] | None = None, **kw: Any) -> HttpResponse:
            count("asked", 1)
            if (params or {}).get("startIndex") == 0:
                together.wait(20)  # each host waits here for the others: no page holds up a request
            reply = super().get(url, params, **kw)
            count("asked", -1)
            return reply

    def pages(n: int) -> int:
        spec = source_spec("wfs", URL, None, type_name="mines:all", page_size=1, min_page_size=1)
        kind = cast("WfsConnector", connector(spec.model_copy(update={"source_id": f"xx_test_wfs{n}"}), None))
        after = kind.after

        def slowly(unit: Unit, body: bytes) -> Unit | None:
            count("read", 1)
            time.sleep(0.01)
            following = after(unit, body)
            count("read", -1)
            return following

        vars(kind)["after"] = slowly
        raw = store_raw(tmp_path)
        return len(list(drive(raw).go(kind, Getter(cast("HttpClient", Host(3))), Want(request="r"))))

    with ThreadPoolExecutor(3) as pool:
        assert list(pool.map(pages, range(3))) == [3, 3, 3]
    assert most == {"asked": 3, "read": 1}


# -- 3.1 a chain of pages -------------------------------------------------------------------------------------------


class Noted(FakeWfs):
    """Writes down each page it is asked for, first row and size, before it answers; dies with the process when asked
    for the page that starts at `deadly`."""

    def __init__(self, n: int, book: Path, deadly: int | None) -> None:
        super().__init__(n)
        self.book, self.deadly = book, deadly

    def get(self, url: str, params: Mapping[str, str | int] | None = None, **kw: Any) -> HttpResponse:
        if params and "startIndex" in params:
            with self.book.open("a") as file:
                file.write(f"{params['startIndex']},{params['count']}\n")
            if params["startIndex"] == self.deadly:
                os.kill(os.getpid(), signal.SIGKILL)
                time.sleep(60)  # the thread runs on for a moment, and would answer
        return super().get(url, params, **kw)


WFS = {"type_name": "mines:all", "page_size": 1, "min_page_size": 1}


def land_pages(folder: Path, size: int, failures: int, deadly: int | None) -> int:
    publisher = Noted(5, folder / "asked", deadly)
    publisher.fail = [transient() for _ in range(failures)]
    options = {**WFS, "page_size": size}
    raw = store_raw(folder)
    return len(asyncio.run(land(adapter(source_spec("wfs", URL, None, **options), publisher), raw, drive(raw))).units)


def _dying(folder: Path, size: int, failures: int, deadly: int) -> str:
    call = f"land_pages(Path({str(folder)!r}), {size}, {failures}, {deadly})"
    return f"from pathlib import Path\nfrom rebuild.test_engine_fetch import land_pages\n{call}"


def _child_env() -> dict[str, str]:
    path = os.pathsep.join([*(p for p in sys.path if p), str(Path(__file__).parents[1])])
    return {**os.environ, "PYTHONPATH": path}


def killed_then_again(folder: Path, size: int, failures: int, deadly: int) -> tuple[list[str], list[str]]:
    """The pages a child process asked for until it killed itself, and those the next run asked for."""
    code = _dying(folder, size, failures, deadly)
    done = subprocess.run([sys.executable, "-c", code], env=_child_env(), capture_output=True)
    assert done.returncode == -signal.SIGKILL, done.stderr.decode()[-3000:]
    book = folder / "asked"
    before = book.read_text().split()
    book.unlink()
    assert not (folder / "store").exists(), "nothing is stored of a fetch that was killed"
    units = land_pages(folder, size, 0, None)
    again = book.read_text().split()
    assert units == len(set(before) | set(again)) - failures
    return before, again


def test_a_killed_chain_asks_only_for_the_page_in_flight_and_later_ones(tmp_path: Path) -> None:
    before, again = killed_then_again(tmp_path, size=1, failures=0, deadly=3)
    assert before == ["0,1", "1,1", "2,1", "3,1"]
    assert again == ["3,1", "4,1"]


def test_a_record_that_a_kill_left_half_written_costs_its_own_unit_only(tmp_path: Path) -> None:
    """CocoIndex creates a file and then fills it, so a kill between the two leaves an empty record. It is of the unit
    in flight; the finished ones before it are kept."""
    killed = subprocess.run([sys.executable, "-c", _dying(tmp_path, size=1, failures=0, deadly=3)], env=_child_env())
    assert killed.returncode == -signal.SIGKILL
    (known,) = (tmp_path / "work").rglob(fetch_module.RECORDS)
    (first,) = cast("Kind", connector(source_spec("wfs", URL, None, **WFS), None)).units(cast("Any", None))
    in_flight = fetch_module._Wanted(replace(first, key="start-000000003"), "", "", known).record  # pyright: ignore[reportPrivateUsage]
    assert len(list(known.iterdir())) == 3 and not (known / in_flight).exists()
    (known / in_flight).touch()
    (tmp_path / "asked").unlink()
    land_pages(tmp_path, 1, 0, None)
    assert (tmp_path / "asked").read_text().split() == ["3,1", "4,1"]


def test_a_halved_page_size_survives_a_kill(tmp_path: Path) -> None:
    before, again = killed_then_again(tmp_path, size=4, failures=1, deadly=2)
    assert before == ["0,4", "0,2", "2,2"]
    assert again == ["2,2", "4,2"]


# -- 3.2 several layers ---------------------------------------------------------------------------------------------


class Layers:
    """A service of ArcGIS layers, each with its own edit date."""

    def __init__(self, *names: str) -> None:
        self.layers = {name: FakeArcgis() for name in names}
        for name in names:
            self.edited(name, 1)

    def edited(self, name: str, at: int) -> None:
        self.layers[name].layer["editingInfo"] = {"lastEditDate": 1_700_000_000_000 + at}

    def get(self, url: str, params: Mapping[str, str | int] | None = None, **kw: Any) -> HttpResponse:
        name = url.removesuffix("/query").rpartition("/")[2]
        return self.layers[name].get(url, params, **kw)

    def pages(self) -> dict[str, int]:
        found = {name: len(layer.page_calls) for name, layer in self.layers.items()}
        for layer in self.layers.values():
            layer.calls.clear()
        return found


def test_only_the_changed_layer_is_fetched(tmp_path: Path) -> None:
    raw, service = store_raw(tmp_path), Layers("1", "2")
    spec = source_spec("arcgis", LAYER_URL.rpartition("/")[0], "EPSG:4283", layers=["1", "2"], page_size=2)

    async def once() -> set[tuple[str, str]]:
        return {(u.unit_id, u.sha256) for u in (await land(adapter(spec, service), raw, drive(raw))).units}

    first = asyncio.run(once())
    assert service.pages() == {"1": 3, "2": 3}
    service.edited("2", 2)
    service.layers["2"].features.pop()
    second = asyncio.run(once())
    assert service.pages() == {"1": 0, "2": 3}
    assert {u for u, _ in first} == {u for u, _ in second} and first != second


def test_a_layer_that_never_changes_is_fetched_again_after_thirty_days(tmp_path: Path) -> None:
    """An equal marker is believed for thirty days. Another layer's changes, each a whole fetch, do not renew that."""
    raw, service = store_raw(tmp_path), Layers("1", "2")
    spec = source_spec("arcgis", LAYER_URL.rpartition("/")[0], "EPSG:4283", layers=["1", "2"], page_size=2)
    asked: list[dict[str, int]] = []
    for days in (0, 20, 31):
        service.edited("2", days)
        at = AT + timedelta(days=days)
        asyncio.run(land(adapter(spec, service), raw, drive(raw, at), now=lambda at=at: at))
        asked.append(service.pages())
    assert asked == [{"1": 3, "2": 3}, {"1": 0, "2": 3}, {"1": 3, "2": 3}]


class ById(FakeArcgis):
    """A layer of `n` rows that cannot page, so that it is read by object id, two at a time. `asked`: the chunks."""

    def __init__(self, ids: Iterable[int]) -> None:
        row = FakeArcgis().features[0]
        super().__init__([{**row, "attributes": {**row["attributes"], "objectid": i}} for i in ids])
        self.layer |= {"maxRecordCount": 2, "advancedQueryCapabilities": {"supportsPagination": False}}
        self.asked: list[str] = []

    def _query(self, params: dict[str, str | int]) -> HttpResponse:
        if params.get("returnIdsOnly"):
            return self._reply({"objectIds": [f["attributes"]["objectid"] for f in self.features]})
        self.asked.append(str(params["objectIds"]))
        wanted = {int(i) for i in self.asked[-1].split(",")}
        return self._reply({"features": [f for f in self.features if f["attributes"]["objectid"] in wanted]})


def by_id(raw: StoreRaw, layer: FakeArcgis, **options: Any) -> list[Page]:
    kind = cast("Kind", connector(source_spec("arcgis", LAYER_URL, "EPSG:4283", **options), layer))
    return list(drive(raw).go(kind, Getter(cast("HttpClient", layer)), Want(request="asked", version="1")))


@pytest.mark.parametrize("is_gappy", [False, True], ids=["by object id", "gappy"])
def test_what_is_kept_of_a_page_does_not_grow_with_the_number_of_pages(
    is_gappy: bool, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """CocoIndex keeps the unit that follows a page. One that named every row made it grow by the square."""
    kept: list[int] = []
    fetch = fetch_module._Fetcher.fetch  # pyright: ignore[reportPrivateUsage]

    async def noted(self: Any, wanted: Any) -> Any:
        record, following = await fetch(self, wanted)
        kept.append(len(pickle.dumps((wanted.unit, following))))
        return record, following

    monkeypatch.setattr(fetch_module._Fetcher, "fetch", noted)  # pyright: ignore[reportPrivateUsage]
    largest: list[int] = []
    for rows in (8, 160):
        kept.clear()
        if is_gappy:
            by_id(store_raw(tmp_path / str(rows)), GappyArcgis(rows, range(3, 7)), gappy=True, geometry_window=4)
        else:
            by_id(store_raw(tmp_path / str(rows)), ById(range(1, rows + 1)))
        assert len(kept) >= rows // 4
        largest.append(max(kept))
    assert largest[1] - largest[0] < 20, "a longer number here and there, and no list"


def test_chunks_of_another_id_list_are_other_chunks(tmp_path: Path) -> None:
    """A chunk is known by its place. When a row goes and another comes, under an equal marker, each place holds other
    rows, and a chunk of the old list beside one of the new would lose a row without a word."""
    raw, layer = store_raw(tmp_path), ById(range(1, 7))
    first = by_id(raw, layer)
    assert layer.asked == ["1,2", "3,4", "5,6"]
    assert by_id(raw, layer) == first and len(layer.asked) == 3
    changed = ById(range(2, 8))
    by_id(raw, changed)
    assert changed.asked == ["2,3", "4,5", "6,7"]


# -- 3.3 every kind -------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("name", WHOLE)
def test_a_sample_reads_the_pages_the_plain_driver_reads(name: str, tmp_path: Path) -> None:
    case = CASES[name]

    def pages(drive_of: Callable[[StoreRaw], Drive], folder: str) -> list[tuple[str, str, str]]:
        kind = cast("Kind", connector(case.spec, None))
        want, raw = Want(cap=1, request="r"), store_raw(tmp_path / folder)
        got = drive_of(raw).go(kind, Getter(cast("HttpClient", case.serve())), want)
        return [(p.table, p.part, p.sha256 if isinstance(p, Kept) else sha256_of_page(p)) for p in got]

    assert pages(lambda _: PLAIN, "plain") == pages(drive, "resumed")


def sha256_of_page(page: Page) -> str:
    return sha256_hex(page.path.read_bytes() if page.path else page.body)
