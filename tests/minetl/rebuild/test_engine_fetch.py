"""The driver that resumes: what CocoIndex 1.4.0 was seen to do (`cocoindex-sources`, design section 11), held on the
real module, and what is ours round it. No network."""

from __future__ import annotations

import asyncio
import os
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Iterable, Mapping
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, cast

import pyarrow as pa
import pytest
from test_minetl_wfs import CSV

import minetl.engine.fetch as fetch_module
from minetl.connectors import registry
from minetl.connectors.drive import Ask, Body, Fetched, Get, Getter, Unit, Want
from minetl.connectors.file import FileConnector
from minetl.connectors.kind import Kind
from minetl.connectors.pagecache import TWELVE_HOURS
from minetl.connectors.ports import ConnectorContext, ConnectorSpec, Options, Page, Probe
from minetl.core.errors import TransientError
from minetl.core.http import HttpClient, HttpResponse
from minetl.engine.fetch import driver
from minetl.landing.check import classify
from minetl.landing.connector import ConnectorAdapter
from minetl.landing.land import SuspiciousDropError, land
from minetl.landing.ports import PLAIN, Drive, FetchMark, Kept, LastFetch
from minetl.landing.raw import StoreRaw
from minetl.store.files import FsFiles
from rebuild.serving import CASES, Served, adapter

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


def drive(raw: StoreRaw) -> Drive:
    return driver(raw, "file")


def go(raw: StoreRaw, publisher: Publisher, **want: Any) -> list[Page]:
    """One pass of the driver, without `land`."""
    said: dict[str, Any] = {"request": "asked", "version": "1", "is_weak": False, **want}
    wanted = Want(**said)
    return list(drive(raw).go(Many(publisher), Getter(cast("HttpClient", publisher)), wanted))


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
    head = "    bodies = await coco.use_context(_FETCHER)"
    called = "        fetched = await asyncio.to_thread("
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
    next(p for p in raw.scratch(SOURCE).iterdir() if p.is_file()).unlink()
    assert go(raw, publisher) == pages and publisher.asked == ["a", "b", "c"] * 2
    waiting = {p.stem for p in raw.scratch(SOURCE).iterdir() if p.is_file()}
    assert waiting == {cast("Kept", p).sha256 for p in pages}


@pytest.mark.parametrize("left", [None, b'[{"sha'], ids=["gone", "cut short"])
def test_a_record_removed_by_hand_is_fetched_again(tmp_path: Path, left: bytes | None) -> None:
    raw, publisher = store_raw(tmp_path), Publisher()
    pages = go(raw, publisher)
    records(raw)[0].unlink() if left is None else records(raw)[0].write_bytes(left)
    assert go(raw, publisher) == pages and publisher.asked == ["a", "b", "c"] * 2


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


def test_under_a_weak_marker_what_waits_is_used_for_twelve_hours(tmp_path: Path) -> None:
    raw, publisher = store_raw(tmp_path), Publisher()
    go(raw, publisher, is_weak=True)
    old = time.time() - TWELVE_HOURS + 60
    os.utime(records(raw)[0], (old, old))
    go(raw, publisher, is_weak=True)
    assert publisher.asked == ["a", "b", "c"]
    os.utime(records(raw)[0], (old - 120, old - 120))
    go(raw, publisher, is_weak=False)
    assert publisher.asked == ["a", "b", "c"]
    go(raw, publisher, is_weak=True)
    assert publisher.asked == ["a", "b", "c"] * 2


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


SPOOLED = [name for name, case in CASES.items() if registry.registered()[case.spec.kind].spools]
WHOLE = [name for name in SPOOLED if not registry.is_collection(CASES[name].spec.kind)]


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


def test_only_a_kind_whose_bodies_are_files_goes_through_the_engine(tmp_path: Path) -> None:
    """Held until pages and collections are fetched here (3.1 to 3.4): the others resume by their page cache."""
    raw = store_raw(tmp_path)
    whole = [kind for kind in registry.registered() if not registry.is_collection(kind)]
    assert [kind for kind in whole if driver(raw, kind).is_resumable] == ["file"]
