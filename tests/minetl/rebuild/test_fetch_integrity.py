"""What an unattended run needs of the fetch besides resuming (`fetch-integrity`): damage on disk, a full scratch, a
kill or a cancel at a bad moment. Each test failed on the code the audit read. No network."""

from __future__ import annotations

import asyncio
import contextlib
import io
import signal
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Collection, Mapping
from contextlib import nullcontext
from datetime import UTC, datetime, timedelta
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from test_minetl_wfs import CSV

from minetl.connectors.drive import Ask, Get, Getter, Unit
from minetl.connectors.ports import UNFINISHED_FOR_S, Probe
from minetl.contracts import sha256_hex, sizes
from minetl.core.errors import TransientError
from minetl.core.http import HttpClient, HttpResponse
from minetl.engine.app import OPEN, Engine
from minetl.engine.fetch import APP
from minetl.engine.readable import is_readable
from minetl.landing.connector import ConnectorAdapter
from minetl.landing.land import SuspiciousDropError, land
from minetl.landing.ports import DamagedStoreError, Snapshot
from minetl.landing.raw import StoreRaw
from minetl.landing.transport import Recording
from minetl.services.http import Client, Pace
from minetl.store.files import FsFiles
from rebuild.serving import CASES, Served, adapter
from rebuild.test_engine import _step  # pyright: ignore[reportPrivateUsage]
from rebuild.test_engine_fetch import (
    AT,
    SOURCE,
    Many,
    Publisher,
    _child_env,  # pyright: ignore[reportPrivateUsage]
    _dying,  # pyright: ignore[reportPrivateUsage]
    drive,
    go,
    land_pages,
    many,
    records,
    store_raw,
)
from rebuild.test_fill import FileServer, World, docx, para

HOUR = timedelta(hours=1)


class Failing(FsFiles):
    """A store that takes nothing while `is_full`."""

    is_full = True

    async def write(self, path: str, data: bytes) -> None:
        if self.is_full:
            raise OSError("the disk is full")
        await super().write(path, data)

    async def put_file(self, path: str, source: Path) -> None:
        if self.is_full:
            raise OSError("the disk is full")
        await super().put_file(path, source)


def failing_raw(tmp: Path, **said: Any) -> tuple[Failing, StoreRaw]:
    files = Failing(f"file://{tmp / 'store'}")
    return files, StoreRaw(files, tmp / "work", **said)


def waiting(raw: StoreRaw, source: str = SOURCE) -> list[Path]:
    return sorted(p for p in raw.scratch(source).glob("*") if p.is_file())


def damage(path: Path) -> None:
    body = bytearray(path.read_bytes())
    body[0] ^= 1
    path.write_bytes(body)


async def readable(raw: StoreRaw, snapshot: Snapshot) -> int:
    """How many units there are; each body is read and has the hash that is recorded."""
    for unit in snapshot.units:
        await raw.body(snapshot.source, unit)
    return len(snapshot.units)


# -- 1 a damaged body


@pytest.mark.parametrize("largest_packed", [sizes.TARGET_UNIT_BYTES, 1], ids=["packed", "a file of its own"])
def test_a_damaged_waiting_body_is_never_stored_and_its_unit_alone_is_fetched_again(
    tmp_path: Path, largest_packed: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(sizes, "TARGET_UNIT_BYTES", largest_packed)
    publisher, (files, raw) = Publisher("acd"), failing_raw(tmp_path)
    with pytest.raises(OSError, match="full"):
        asyncio.run(land(many(publisher), raw, drive(raw)))
    (of_c,) = [p for p in waiting(raw) if p.read_bytes() == b"body of c"]
    damage(of_c)
    files.is_full = False
    publisher.asked.clear()

    async def again() -> int:
        return await readable(raw, await land(many(publisher), raw, drive(raw, AT + HOUR)))

    assert asyncio.run(again()) == 3 and publisher.asked == ["c"]


def test_a_damaged_single_file_is_downloaded_again(tmp_path: Path) -> None:
    files, raw = failing_raw(tmp_path)
    source = CASES["file"].spec.source_id

    def once() -> Snapshot:
        served = Served(CSV.encode())
        return asyncio.run(land(adapter(CASES["file"].spec, served), raw, drive(raw, datetime.now(UTC))))

    with pytest.raises(OSError, match="full"):
        once()
    (body,) = waiting(raw, source)
    damage(body)
    files.is_full = False
    snapshot = once()
    assert asyncio.run(raw.open(source, snapshot.units[0])) == CSV.encode()


def test_a_damaged_file_of_a_collection_is_fetched_again_and_the_others_are_kept(tmp_path: Path) -> None:
    world = World(tmp_path, {f"cr{n}": None for n in range(1, 5)})
    bodies = {f"u/f-cr{n}": docx(para(f"report {n}")) for n in range(1, 5)}
    with pytest.raises(KeyboardInterrupt):
        world.land(FileServer({**bodies, "u/f-cr4": KeyboardInterrupt()}))
    (first,) = [p for p in (tmp_path / "work").rglob("*.docx") if p.read_bytes() == bodies["u/f-cr1"]]
    damage(first)
    server = FileServer(bodies)
    done = world.land(server)
    assert sorted(server.asked) == ["u/f-cr1", "u/f-cr4"] and (done.fetched, done.failed) == (4, 0)
    units = asyncio.run(world.raw.units(world.chain()[0].source))
    assert len(units) == 4 and all(world.body(u) in bodies.values() for u in units)


# -- 1 a damaged body that is stored already


class Written(FsFiles):
    """A store that notes what is written."""

    def __init__(self, root: Path) -> None:
        super().__init__(f"file://{root}")
        self.paths: list[str] = []

    async def write(self, path: str, data: bytes) -> None:
        await super().write(path, data)
        self.paths.append(path)

    async def put_file(self, path: str, source: Path) -> None:
        await super().put_file(path, source)
        self.paths.append(path)


def spoil_body(path: Path, body: bytes) -> None:
    """Change one byte of a stored body, which is found in its file by how it begins."""
    data = bytearray(path.read_bytes())
    data[data.index(body)] ^= 1
    path.write_bytes(data)


def spoil_alone(path: Path, body: bytes) -> None:
    """Change one byte of a pack that is of this body and of no other. The first that is found: a pack also holds copies
    of its bodies' ends that nobody reads."""
    whole = path.read_bytes()
    held = {sha256_hex(b) for b in packed(whole)}
    for at in range(len(whole)):
        data = bytearray(whole)
        data[at] ^= 1
        with contextlib.suppress(pa.ArrowException, OSError, KeyError, TypeError):
            if held - {sha256_hex(b) for b in packed(bytes(data))} == {sha256_hex(body)}:
                path.write_bytes(data)
                return
    raise AssertionError("no byte is of this body alone")


def packed(pack: bytes) -> list[bytes]:
    return cast("list[bytes]", pq.read_table(io.BytesIO(pack), columns=["body"])["body"].to_pylist())


def spoil_footer(path: Path, _: bytes) -> None:
    """A pack of which nothing can be read."""
    data = bytearray(path.read_bytes())
    data[-12:-8] = b"\xff" * 4
    path.write_bytes(data)


@pytest.mark.parametrize(
    ("largest_packed", "spoiled", "again"),
    [
        (sizes.TARGET_UNIT_BYTES, spoil_body, ["a", "c", "d"]),  # compressed as one, so the byte is of all three
        (sizes.TARGET_UNIT_BYTES, spoil_footer, ["a", "c", "d"]),
        (1, spoil_body, ["a"]),
    ],
    ids=["packed", "a pack that cannot be read", "a file of its own"],
)
def test_a_damaged_stored_body_is_repaired_by_the_next_fetch_of_the_same_bytes(
    tmp_path: Path,
    largest_packed: int,
    spoiled: Callable[[Path, bytes], None],
    again: list[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(sizes, "TARGET_UNIT_BYTES", largest_packed)
    publisher, files = Publisher("acd"), Written(tmp_path / "store")

    def raw() -> StoreRaw:  # one a run
        return StoreRaw(files, tmp_path / "work")

    def fetched(hours: int) -> Snapshot:
        one = raw()
        return asyncio.run(land(many(publisher), one, drive(one, AT + hours * HOUR)))

    first = fetched(0)
    unit = first.units[0]
    (stored,) = (tmp_path / "store" / "raw").rglob(f"{unit.pack or unit.sha256}.*")
    whole = stored.read_bytes()
    spoiled(stored, b"body of ")
    assert fetched(1) == first and publisher.asked == ["a", "c", "d"], "nobody has read it yet"
    with pytest.raises(DamagedStoreError):
        asyncio.run(readable(raw(), first))
    files.paths.clear()
    assert fetched(2) == first and publisher.asked[3:] == again
    assert stored.read_bytes() == whole and asyncio.run(readable(raw(), first)) == 3
    assert files.paths == [stored.relative_to(tmp_path / "store").as_posix()], "nothing that was whole is written"
    files.paths.clear()
    assert fetched(3) == first and files.paths == [] and publisher.asked[3:] == again


def test_bodies_of_a_pack_that_cannot_be_made_again_are_stored_anew_and_found_there(tmp_path: Path) -> None:
    """One body of the damaged pack is no longer served, so the others get a place in the next snapshot's pack."""
    publisher, raw = Editions("acd"), store_raw(tmp_path)

    def fetched(marker: str, hours: int) -> Snapshot:
        return asyncio.run(land(many(publisher, marker), raw, drive(raw, AT + hours * HOUR)))

    first = fetched("1", 0)
    (pack,) = (tmp_path / "store" / "raw").rglob("*.parquet")
    spoil_body(pack, b"1 of ")
    with pytest.raises(DamagedStoreError):
        asyncio.run(readable(raw, first))
    publisher.changed = {"d"}
    second = fetched("2", 1)
    assert asyncio.run(readable(raw, second)) == 3 and fetched("2", 2) == second
    assert [asyncio.run(raw.open(SOURCE, u))[:6] for u in first.units[:2]] == [b"1 of a", b"1 of c"]
    with pytest.raises(DamagedStoreError):
        asyncio.run(raw.open(SOURCE, first.units[2]))


def test_wherever_a_byte_of_a_pack_is_changed_a_body_is_right_or_refused_by_name(tmp_path: Path) -> None:
    raw = store_raw(tmp_path)
    first = asyncio.run(land(many(Publisher("acd")), raw, drive(raw, AT)))
    (pack,) = (tmp_path / "store" / "raw").rglob("*.parquet")
    whole, refused = pack.read_bytes(), 0
    files = FsFiles(f"file://{tmp_path / 'store'}")

    async def read(work: Path) -> int:
        found = 0
        for unit in first.units:
            try:
                assert sha256_hex(await StoreRaw(files, work).open(SOURCE, unit)) == unit.sha256
            except DamagedStoreError:
                found += 1
        return found

    for at in range(len(whole)):
        data = bytearray(whole)
        data[at] ^= 1
        pack.write_bytes(data)
        refused += asyncio.run(read(tmp_path / "trials" / str(at))) > 0
    assert refused > 100


def test_a_damaged_stored_file_of_a_collection_is_fetched_again(tmp_path: Path) -> None:
    world = World(tmp_path, {f"cr{n}": None for n in range(1, 4)})
    bodies = {f"u/f-cr{n}": docx(para(f"report {n}")) for n in range(1, 4)}
    world.land(FileServer(bodies))
    (pack,) = (tmp_path / "store" / "raw" / world.chain()[0].source).rglob("*.parquet")
    whole = pack.read_bytes()
    spoil_alone(pack, bodies["u/f-cr1"])
    raw = StoreRaw(world.store, tmp_path / "work" / "scratch")
    source = world.chain()[0].source
    with pytest.raises(DamagedStoreError):
        asyncio.run(readable(raw, world.chain()[0]))
    server = FileServer(bodies)
    world.land(server)
    assert server.asked == ["u/f-cr1"]
    assert pack.read_bytes() == whole and len(asyncio.run(world.raw.units(source))) == 3
    server.asked.clear()
    world.land(server)
    assert server.asked == []


# -- 2 a full scratch


class Editions(Publisher):
    """Every body is another one in each edition."""

    edition = 1
    changed: Collection[str] = ()  # those that are of the second edition already

    def get(self, url: str, params: Mapping[str, str | int] | None = None, **kw: Any) -> HttpResponse:
        super().get(url, params, **{k: v for k, v in kw.items() if k != "to"})
        body = f"{2 if url in self.changed else self.edition} of {url}".encode() * 10
        if to := kw.get("to"):
            to.write_bytes(body)
            return HttpResponse(200, {}, b"")
        return HttpResponse(200, {}, body)


def test_bodies_of_a_superseded_fetch_do_not_count_against_the_scratch_cap(tmp_path: Path) -> None:
    publisher = Editions("acd")
    files, raw = failing_raw(tmp_path, max_scratch_bytes=200)  # one edition is 180 bytes
    for edition in (1, 2, 3):
        publisher.edition = edition
        with pytest.raises(OSError, match="full"):
            asyncio.run(land(many(publisher, str(edition)), raw, drive(raw)))
        assert {p.read_bytes()[:1] for p in waiting(raw)} == {str(edition).encode()}
    files.is_full = False
    publisher.asked.clear()
    assert len(asyncio.run(land(many(publisher, "3"), raw, drive(raw))).units) == 3
    assert publisher.asked == [], "what is current was kept"


def test_a_body_that_no_record_names_is_removed_before_the_fetch(tmp_path: Path) -> None:
    raw = store_raw(tmp_path)
    go(raw, Publisher("a"))
    left = raw.scratch(SOURCE) / f"{'0' * 64}.csv"
    left.write_bytes(b"of a fetch that was killed before its record")
    go(raw, Publisher("a"))
    assert not left.exists() and len(waiting(raw)) == 1


# -- 3 a state that kills the process


def spoil(state: Path) -> None:
    """Every page but the two that say where the others are, as an unclean stop of the machine can leave them."""
    (data,) = state.rglob("data.mdb")
    with data.open("r+b") as file:
        file.seek(2 * 4096)
        file.write(b"\xff" * (data.stat().st_size - 2 * 4096))


def in_a_child(code: str) -> subprocess.CompletedProcess[str]:
    head = "from pathlib import Path\nfrom rebuild.test_fetch_integrity import *\n"
    return subprocess.run([sys.executable, "-c", head + code], env=_child_env(), capture_output=True, text=True)


def fetch_both(tmp: Path) -> str:
    """Two sources of one run, one after the other: what was asked of each."""
    said: list[str] = []
    for name in ("one", "two"):
        publisher = Publisher("acd")
        go(store_raw(tmp / name), publisher)
        said.append("".join(publisher.asked) or "-")
    return " ".join(said)


def test_a_state_that_kills_the_process_costs_only_its_own_source(tmp_path: Path) -> None:
    assert fetch_both(tmp_path) == "acd acd"
    state = store_raw(tmp_path / "one").folder(SOURCE) / "state"
    spoil(state)
    (state / OPEN).touch()  # the run that met it was killed by it
    done = in_a_child(f"print(fetch_both(Path({str(tmp_path)!r})))")
    assert done.returncode == 0, (done.returncode, done.stderr[-2000:])
    assert done.stdout.split() == ["acd", "-"]
    assert fetch_both(tmp_path) == "- -"


def test_a_spoiled_state_ends_at_most_one_run(tmp_path: Path) -> None:
    fetch_both(tmp_path)
    spoil(store_raw(tmp_path / "one").folder(SOURCE) / "state")
    code = f"print(fetch_both(Path({str(tmp_path)!r})))"
    in_a_child(code)
    assert in_a_child(code).returncode == 0


def test_a_spoiled_state_that_the_trial_does_not_see_ends_two_runs_and_no_third(tmp_path: Path) -> None:
    """The first left no mark to find, and the second made no progress."""
    fetch_both(tmp_path)
    spoil(store_raw(tmp_path / "one").folder(SOURCE) / "state")
    code = f"import minetl.engine.app as a\na.is_readable = lambda *_: True\nprint(fetch_both(Path({str(tmp_path)!r})))"
    ended = [in_a_child(code) for _ in range(3)]
    assert [done.returncode == 0 for done in ended] == [False, False, True], ended[-1].stderr[-2000:]
    assert ended[-1].stdout.split() == ["acd", "-"]


def killed_at(tmp: Path, *pages: int) -> list[list[str]]:
    """The pages asked for by a run killed at each of these, one after the other, and by the run after them."""
    asked: list[list[str]] = []
    for page in pages:
        done = subprocess.run([sys.executable, "-c", _dying(tmp, size=1, failures=0, deadly=page)], env=_child_env())
        assert done.returncode == -signal.SIGKILL
        asked.append((tmp / "asked").read_text().split())
        (tmp / "asked").unlink()
    land_pages(tmp, 1, 0, None)
    return [*asked, (tmp / "asked").read_text().split()]


def test_a_fetch_killed_again_and_again_that_gets_further_keeps_its_state(tmp_path: Path) -> None:
    assert killed_at(tmp_path, 1, 2, 3) == [["0,1", "1,1"], ["1,1", "2,1"], ["2,1", "3,1"], ["3,1", "4,1"]]


def test_a_fetch_that_ends_twice_without_a_new_record_starts_again(tmp_path: Path) -> None:
    asked = killed_at(tmp_path, 2, 2, 2)
    assert asked[:3] == [["0,1", "1,1", "2,1"], ["2,1"], ["2,1"]]
    assert asked[3] == ["0,1", "1,1", "2,1", "3,1", "4,1"]


def step_once(work: Path) -> int:
    counts = Engine(work, "pages").update([_step(0), _step(1)])
    assert counts.error is None and not counts.failed
    return counts.total_calls


def test_a_decode_state_that_kills_the_process_is_made_again(tmp_path: Path) -> None:
    assert (step_once(tmp_path / "work"), step_once(tmp_path / "work")) == (2, 0)
    spoil(tmp_path / "work" / "state")
    (tmp_path / "work" / "state" / OPEN).touch()
    done = in_a_child(f"print(step_once(Path({str(tmp_path / 'work')!r})))")
    assert (done.returncode, done.stdout.strip()) == (0, "2"), done.stderr[-2000:]


@pytest.mark.parametrize("app", [APP, "minetl_never_run"])
def test_a_whole_state_passes_its_trial_and_is_not_changed_by_it(tmp_path: Path, app: str) -> None:
    raw = store_raw(tmp_path)
    go(raw, Publisher())
    state = raw.folder(SOURCE) / "state"
    before = next(state.rglob("data.mdb")).read_bytes()
    assert is_readable(state, app)
    assert next(state.rglob("data.mdb")).read_bytes() == before
    assert [p.name for p in state.parent.iterdir() if "tried" in p.name] == []


def test_a_state_left_open_by_a_kill_and_whole_is_gone_on_with(tmp_path: Path) -> None:
    raw, publisher = store_raw(tmp_path), Publisher()
    go(raw, publisher)
    left = raw.folder(SOURCE) / "state" / OPEN
    assert not left.exists(), "closed in order"
    left.touch()
    go(raw, publisher)
    assert publisher.asked == ["a", "b", "c"] and not left.exists()


# -- 5 a cancel during the marker


def test_a_cancel_during_the_marker_request_waits_for_it(tmp_path: Path) -> None:
    started, ended = threading.Event(), threading.Event()

    def slow(url: str) -> None:
        if url == "marker":
            started.set()
            time.sleep(0.5)
            ended.set()

    class Marked(Many):
        def mark(self, get: Get) -> Mapping[str, Probe]:
            get(Ask("marker"))
            return super().mark(get)

    publisher, raw = Publisher(during=slow), store_raw(tmp_path)
    source = ConnectorAdapter(SOURCE, lambda _: Marked(publisher), cast("HttpClient", publisher))

    async def cancelled() -> None:
        task = asyncio.create_task(land(source, raw, drive(raw)))
        await asyncio.to_thread(started.wait)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert ended.is_set(), "the host was given on during the request"

    asyncio.run(cancelled())


# -- 6 the deadline


class Clocked:
    """A client on a clock that only its pauses and the requests move, and a deadline."""

    def __init__(self, left_s: float, **client: Any) -> None:
        self.at, self.sent = 100.0, list[str]()
        client.setdefault("opener", self.opener)
        pace = Pace()
        self.http = Client(
            pause=30, pace=pace, clock=lambda: self.at, sleep=self.sleep, rand=lambda: 1.0, log=lambda _: None, **client
        )
        until = AT + timedelta(seconds=100 + left_s)
        self.recording = Recording(self.http, deadline=until, now=lambda: AT + timedelta(seconds=self.at))

    def sleep(self, seconds: float) -> None:
        self.at += seconds

    def opener(self, request: Any, timeout: float) -> Any:
        self.sent.append(request.full_url)
        return nullcontext(SimpleNamespace(status=200, headers={}, read=BytesIO(b"x").read))


def test_no_request_is_sent_when_the_deadline_passes_in_the_host_s_pause() -> None:
    one = Clocked(left_s=10)
    one.recording.get("https://x.test/a")
    with pytest.raises(TransientError):
        one.recording.get("https://x.test/b")
    assert one.sent == ["https://x.test/a"]
    one.http.get("https://x.test/c")  # nobody gave a deadline: as the frozen pipeline calls it
    assert one.sent[1:] == ["https://x.test/c"]


@pytest.mark.parametrize("is_browsed", [False, True])
def test_the_first_request_is_sent_although_the_deadline_passes_before_it(is_browsed: bool) -> None:
    class Session:
        def answers(self, host: str) -> bool:
            return True

        def fetch(self, url: str, *, max_bytes: int, to: Path | None = None) -> bytes:
            one.sent.append(url)
            return b"x"

    one = Clocked(left_s=10, **({"session": Session()} if is_browsed else {}))
    one.http.get("https://x.test/other")  # another source's request to the host, so that ours has to pause
    one.recording.get("https://x.test/a")
    assert one.sent[-1] == "https://x.test/a"
    sent = len(one.sent)
    with pytest.raises(TransientError):
        one.recording.get("https://x.test/b")
    assert len(one.sent) == sent


def test_the_browser_sends_nothing_after_the_deadline_either() -> None:
    class Session:
        def answers(self, host: str) -> bool:
            return True

        def fetch(self, url: str, *, max_bytes: int, to: Path | None = None) -> bytes:
            one.sent.append(url)
            return b"x"

    one = Clocked(left_s=10, session=Session())
    one.recording.get("https://x.test/a")
    with pytest.raises(TransientError):
        one.recording.get("https://x.test/b")
    assert one.sent == ["https://x.test/a"]


# -- 7 an empty listing, and the step that answered


def test_an_empty_listing_leaves_what_waits(tmp_path: Path) -> None:
    publisher, (files, raw) = Publisher(), failing_raw(tmp_path)
    files.is_full = False
    asyncio.run(land(many(publisher), raw, drive(raw)))
    files.is_full, publisher.names = True, ["a", "x", "y"]
    with pytest.raises(OSError, match="full"):
        asyncio.run(land(many(publisher, "2"), raw, drive(raw)))
    before, publisher.names = waiting(raw), []
    with pytest.raises(SuspiciousDropError, match="nothing is listed"):
        asyncio.run(land(many(publisher, "2"), raw, drive(raw)))
    assert waiting(raw) == before and len(before) == 3
    files.is_full, publisher.names = False, ["a", "x", "y"]
    publisher.asked.clear()
    assert len(asyncio.run(land(many(publisher, "2"), raw, drive(raw), accept_drop=True)).units) == 3
    assert publisher.asked == []


def test_a_snapshot_names_the_step_that_answered_before_a_resume(tmp_path: Path) -> None:
    class Browsed(Publisher):
        def get(self, url: str, params: Mapping[str, str | int] | None = None, **kw: Any) -> HttpResponse:
            reply = super().get(url, params, **kw)
            return reply._replace(headers={"x-minetl-rung": "browser"}) if url == "a" else reply

    publisher, (files, raw) = Browsed("ac"), failing_raw(tmp_path)
    with pytest.raises(OSError, match="full"):
        asyncio.run(land(many(publisher), raw, drive(raw)))
    files.is_full = False
    snapshot = asyncio.run(land(many(publisher), raw, drive(raw)))
    assert publisher.asked == ["a", "c"] and snapshot.answered_by == ("browser",)


# -- 9, 13 how long an unfinished fetch goes on


def test_a_weak_fetch_that_takes_longer_than_twelve_hours_finishes(tmp_path: Path) -> None:
    raw, publisher = store_raw(tmp_path), Publisher("acdefg")
    is_down = [True]

    def one_page(url: str) -> None:
        if is_down[0] and len(publisher.asked) % 2 == 0:  # each slice gets one page further
            raise TransientError("the time was up")

    publisher.during = one_page
    weak = frozenset({"1"})
    for n in range(5):
        with pytest.raises(TransientError):
            go(raw, publisher, AT + n * timedelta(hours=5), weak=weak)
    is_down[0] = False
    assert len(go(raw, publisher, AT + timedelta(hours=25), weak=weak)) == 6
    assert {name: publisher.asked.count(name) for name in "acdefg"} == {"a": 1, **dict.fromkeys("cdefg", 2)}


class _Endless:
    def answered(self) -> None: ...

    def failed(self, error: Exception) -> None: ...


@pytest.mark.parametrize(
    ("version", "after", "again"),
    [
        (None, timedelta(seconds=UNFINISHED_FOR_S), False),
        (None, timedelta(seconds=UNFINISHED_FOR_S + 60), True),
        ("v1", timedelta(days=20), False),
    ],
    ids=["no marker, in time", "no marker, too late", "a marker"],
)
def test_a_file_of_a_collection_without_a_marker_waits_twelve_hours(
    tmp_path: Path, version: str | None, after: timedelta, again: bool
) -> None:
    raw, publisher = store_raw(tmp_path), Publisher("ac")
    units = [Unit("data", name, Ask(name), "text/csv", version=version) for name in publisher.names]

    def batch(at: datetime) -> int:
        fetch: Callable[..., Any] | None = drive(raw, at).files
        assert fetch is not None
        return len(fetch(Many(publisher), Getter(cast("HttpClient", publisher)), units, 1 << 30, _Endless()))

    assert batch(AT) == batch(AT + after) == 2
    assert publisher.asked == ["a", "c"] * (2 if again else 1)
    assert len(records(raw)) == 2
