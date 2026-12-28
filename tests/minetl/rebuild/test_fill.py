"""The unattended fill: fair order, one source's failure is its own, a killed fetch resumes, history is kept.

A collection is filled the same way, a time slice at a time, and lands its files as served. The publishers are fakes,
the Word files are made here and the collection's catalogue is a fixture."""

from __future__ import annotations

import asyncio
import io
import json
import shutil
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from collections import Counter
from collections.abc import AsyncIterator, Callable, Container, Mapping
from contextlib import nullcontext
from datetime import UTC, datetime, timedelta
from email.message import Message
from itertools import pairwise
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
import yaml
from fakes import FakeArcgis, recorded_features, transient
from test_minetl_documents import Web, client, package

from minetl.connectors import registry
from minetl.connectors.ports import Backoff
from minetl.contracts import raw_prefix, snapshot_id, table_path
from minetl.contracts.records import RunRow
from minetl.core.arrow import parquet_bytes
from minetl.core.errors import HtmlAnswerError, RefusedError, UpstreamError
from minetl.core.http import FetchConfig, HttpResponse
from minetl.core.ids import document_urn
from minetl.engine.fetch import driver
from minetl.landing.collection import collection_of
from minetl.landing.land import Collected, land_collection
from minetl.landing.ports import Snapshot, UnitRecord, Watermark
from minetl.landing.raw import SOURCE_REPO, StoreRaw
from minetl.producers.docx_text import docx_pages
from minetl.producers.spec import Output
from minetl.runner import run as run_module
from minetl.runner.catalogue import Catalogue
from minetl.runner.compact import published_path
from minetl.runner.cycle import catalogue_sources
from minetl.runner.fill import CAPPED, Asking, fill, next_try, order
from minetl.runner.publish import publish, verify
from minetl.runner.run import run
from minetl.runner.selection import anchor_points, selection
from minetl.runner.status import states
from minetl.services.http import Client, Pace
from minetl.store.files import FsFiles
from minetl.store.publisher import FilePublisher
from rebuild.test_short_fetch import LAST_ID, Publisher

CATALOG = Path(__file__).resolve().parents[3] / "catalog"
GOOD, BAD = "au_qld_minocc", "au_qld_mineopenings"  # both ArcGIS layers; the fake serves one of them
WEEK = timedelta(days=7)
AT = datetime(2026, 12, 23, tzinfo=UTC)


def _entries(country: str) -> dict[str, Any]:
    return yaml.load((CATALOG / "sources" / f"{country}.yaml").read_text(), Loader=yaml.CSafeLoader)


ENTRIES: dict[str, Any] = _entries("au") | _entries("nz")


def _catalog(folder: Path, *sources: str) -> Path:
    """A catalogue of these real entries only: every lookup parses the files again, which is slow for the whole one."""
    (folder / "sources").mkdir(parents=True, exist_ok=True)
    (folder / "countries.yaml").write_text("AU:\n  name: Australia\n")
    for country in {s.split("_")[0] for s in sources}:
        entries = {s: ENTRIES[s] for s in sources if s.startswith(f"{country}_")}
        (folder / "sources" / f"{country}.yaml").write_text(yaml.safe_dump(entries))
    return folder


class Server(FakeArcgis):
    """One host for two sources: the good layer answers, the other is down."""

    def get(self, url: str, params: Any = None, **kw: Any) -> Any:
        if "MiningResources/MapServer/12" not in url:
            raise transient()
        return super().get(url, params, **kw)


def _fill(
    tmp: Path,
    server: Any,
    at: datetime,
    sources: tuple[str, ...] = (GOOD, BAD),
    *,
    catalog: Path | None = None,
    **options: Any,
) -> Any:
    store = FsFiles(f"file://{tmp / 'store'}")
    none: Any = None
    options.setdefault("now", lambda: at)
    options.setdefault("run_id", "urn:minetl:run:fill/test")

    def shared(_: Backoff) -> Any:
        return server

    options.setdefault("http", shared)
    catalog = catalog or _catalog(tmp / "real", GOOD, BAD, "nz_nzpam_permits")
    return asyncio.run(
        fill(
            store,
            StoreRaw(store, tmp / "work" / "scratch"),
            tmp / "work",
            catalog,
            sources,
            staging=none,
            **options,
        )
    )


def _states(tmp: Path, sources: tuple[str, ...], at: datetime) -> dict[str, Any]:
    store = FsFiles(f"file://{tmp / 'store'}")
    raw = StoreRaw(store, tmp / "work" / "scratch")
    found = asyncio.run(states(store, raw, tmp / "real", sources, None, at))
    return {s.source: s for s in found}


def waits(tmp: Path) -> dict[str, tuple[set[str], set[str]]]:
    """By source, the hashes of the bodies that wait in scratch and of those its records name; a source with none is
    left out."""
    found: dict[str, tuple[set[str], set[str]]] = {}
    for folder in (tmp / "work" / "scratch").glob("*/bodies"):
        records = [json.loads(p.read_bytes()) for p in (folder.parent / "files").glob("*.json")]
        named = {sha for record in records for sha, _, _ in record["bodies"]}
        if waiting := {p.stem for p in folder.rglob("*") if p.is_file()}:
            found[folder.parent.name] = waiting, named
    return found


def test_after_a_failure_only_what_a_record_names_waits_and_after_success_nothing(tmp_path: Path) -> None:
    class Drops(FakeArcgis):
        """Drops the connection at the third page."""

        max_per_page = 2

        def get(self, url: str, params: Any = None, **kw: Any) -> Any:
            if int(cast("dict[str, Any]", params or {}).get("resultOffset", 0)) == 4:
                raise transient()
            return super().get(url, params, **kw)

    server = Drops()
    server.max_per_page = 2
    (row,) = _fill(tmp_path, server, AT, (GOOD,))
    ((source, (waiting, named)),) = waits(tmp_path).items()
    assert row.status == "failed" and source == GOOD and waiting == named and len(waiting) == 2
    healthy = FakeArcgis()
    healthy.max_per_page = 2
    (row,) = _fill(tmp_path, healthy, AT + timedelta(days=1), (GOOD,))
    assert row.status == "ok" and waits(tmp_path) == {}


def test_each_source_fails_or_fills_on_its_own(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    at = datetime(2026, 12, 23, tzinfo=UTC)
    unknown = "au_qld_minobs"  # not in the catalogue; asked between the source that is down and the good one
    asked = (GOOD, unknown, BAD)

    def broken(_: Any) -> Any:
        raise ValueError("cannot decode")

    with monkeypatch.context() as patch:
        patch.setattr("minetl.runner.run.decode_tables", broken)
        rows = {r.source: r for r in _fill(tmp_path, Server(), at, asked)}
    assert set(rows) == set(asked) and {r.status for r in rows.values()} == {"failed"}
    assert list(rows).index(BAD) < list(rows).index(GOOD), "one host, one source at a time, in the fair order"
    assert rows[BAD].error_class == "transient" and "HTTP" not in (rows[BAD].message or "")
    assert rows[GOOD].snapshot_id and (rows[GOOD].message or "").startswith("decode:")
    assert waits(tmp_path) == {}, "no body waits once a snapshot is committed"

    again = {r.source: r for r in _fill(tmp_path, Server(), at + timedelta(days=1), asked)}
    assert again[GOOD].status == "unchanged" and again[GOOD].row_count > 0
    assert (tmp_path / "store" / table_path(GOOD, "data", 0)).is_file()

    shutil.rmtree(tmp_path / "work" / "decode")  # the engine's state is lost: what is published is not decoded again
    monkeypatch.setattr("minetl.runner.run.decode_tables", broken)
    later = {r.source: r for r in _fill(tmp_path, Server(), at + WEEK + timedelta(days=1), asked)}
    assert later[GOOD].status == "unchanged" and later[GOOD].row_count == again[GOOD].row_count

    assert [r.source for r in _fill(tmp_path, Server(), at + WEEK + timedelta(days=1, minutes=1), asked)] == []
    found = _states(tmp_path, asked, at + WEEK + timedelta(days=1, minutes=1))
    assert (found[GOOD].state, found[unknown].state, found[BAD].state) == ("stored", "no reader", "failing")
    assert "transient since" in found[BAD].reason and "(3 tries)" in found[BAD].reason


def test_a_damaged_stored_body_fails_one_run_by_name_and_the_next_repairs_it(tmp_path: Path) -> None:
    catalog = _catalog(tmp_path / "real", GOOD)

    def filled(hours: int) -> RunRow:
        (row,) = _fill(tmp_path, Server(), AT + timedelta(hours=hours), (GOOD,), catalog=catalog)
        return row

    first = filled(0)
    assert first.status == "ok"
    (pack,) = (tmp_path / "store" / "raw").rglob("*.parquet")
    whole = pack.read_bytes()
    data = bytearray(whole)
    data[-12:-8] = b"\xff" * 4  # nothing of the pack can be read
    pack.write_bytes(data)
    for folder in ("store/tables", "work/decode"):  # so that the bodies are read
        shutil.rmtree(tmp_path / folder)
    failed = filled(24 * 40)
    assert (failed.status, failed.error_class) == ("failed", "resource")
    assert failed.message == "decode: a stored body is damaged; the next fetch brings it again"
    mended = filled(24 * 41)
    assert mended.status in ("ok", "unchanged") and pack.read_bytes() == whole
    assert (mended.snapshot_id, mended.row_count) == (first.snapshot_id, first.row_count)


def test_a_hanging_fetch_holds_up_no_other_publisher_and_resumes_after_the_cap(tmp_path: Path) -> None:
    at = datetime(2026, 12, 23, tzinfo=UTC)
    elsewhere = "nz_nzpam_permits"  # another host, later in the order than the source that hangs
    asked_elsewhere, release = threading.Event(), threading.Event()
    overlapped: list[bool] = []
    there = [{**f, "geometry": {"x": 1_500_000, "y": 5_200_000}} for f in recorded_features()]  # in its entry's metres

    class Hanging(FakeArcgis):
        def get(self, url: str, params: Any = None, **kw: Any) -> Any:
            if "govt.nz" in url:
                asked_elsewhere.set()
                return FakeArcgis(there).get(url, params, **kw)
            if int(cast("dict[str, Any]", params or {}).get("resultOffset", 0)) > 0:
                overlapped.append(asked_elsewhere.wait(10))
                release.wait(2.5)  # past the cap; the run then waits for this thread to end
            return super().get(url, params, **kw)

    server = Hanging()
    server.max_per_page = 2
    try:
        began = time.monotonic()
        clock = lambda: at + timedelta(seconds=time.monotonic() - began)  # noqa: E731
        cap = timedelta(seconds=2)
        rows = {r.source: r for r in _fill(tmp_path, server, at, (GOOD, elsewhere), cap=cap, now=clock)}
    finally:
        release.set()
    assert overlapped == [True] and rows[elsewhere].status == "ok"
    assert rows[GOOD].status == "failed" and rows[GOOD].error_class == "transient" and rows[GOOD].snapshot_id is None
    assert rows[GOOD].message == CAPPED
    assert next_try([rows[GOOD]] * 9, Asking(WEEK)) is None, "a capped fetch goes on in the next run"

    healthy = FakeArcgis()
    healthy.max_per_page = 2
    second = _fill(tmp_path, healthy, at + timedelta(minutes=15), (GOOD,))
    assert second[0].status == "ok"
    assert 0 not in [offset for offset, _ in healthy.page_calls], "the page already received was not asked for again"


class Opener:
    """`urllib`'s opener over the fake layer, so the real client counts and paces. The requests named in `down`, by
    their number from 1, are answered 503."""

    def __init__(self, down: Container[int] = (), clock: Callable[[], float] = lambda: 0.0) -> None:
        self.layer, self.down, self.clock = FakeArcgis(), down, clock
        self.asked: list[tuple[float, str]] = []  # when, and the address

    def __call__(self, req: urllib.request.Request, timeout: float) -> Any:
        self.asked.append((self.clock(), req.full_url))
        if len(self.asked) in self.down:
            raise urllib.error.HTTPError(req.full_url, 503, "busy", Message(), None)
        address = urllib.parse.urlsplit(req.full_url)
        url = f"{address.scheme}://{address.netloc}{address.path}"
        reply = self.layer.get(url, dict(urllib.parse.parse_qsl(address.query)))
        body = io.BytesIO(reply.body)
        return nullcontext(SimpleNamespace(status=reply.status, headers=dict(reply.headers), read=body.read))


@pytest.mark.parametrize(
    ("down", "status", "retries"), [((2,), "ok", 1), (range(1, 100), "failed", 4)], ids=["once", "for good"]
)
def test_the_row_counts_every_request_and_retry_of_the_attempt(
    down: Container[int], status: str, retries: int, tmp_path: Path
) -> None:
    opener = Opener(down)

    def http(backoff: Backoff) -> Client:
        return Client(opener=opener, sleep=lambda _: None, log=lambda _: None, **backoff.client_arguments())

    (row,) = _fill(tmp_path, None, AT, (GOOD,), http=http)
    assert (row.status, row.request_count, row.retry_count) == (status, len(opener.asked), retries)


def test_a_hosts_pause_holds_from_one_source_to_the_next(tmp_path: Path) -> None:
    now = [0.0]

    def sleep(seconds: float) -> None:
        now[0] += seconds

    opener, pace = Opener(clock=lambda: now[0]), Pace()

    def http(_: Backoff) -> Client:  # a client for each source, as the `run` command makes them
        config = FetchConfig(default_interval_s=7)
        return Client(opener=opener, sleep=sleep, clock=lambda: now[0], config=config, pace=pace)

    rows = _fill(tmp_path, None, AT, (GOOD, BAD), http=http)
    assert len(rows) == 2
    times = [at for at, _ in opener.asked]
    assert {"MapServer/12" in url for _, url in opener.asked} == {True, False}
    assert all(b - a >= 7 for a, b in pairwise(times)), times


def test_a_collections_scratch_cap_is_the_entrys(tmp_path: Path) -> None:
    world = World(tmp_path, {"cr1": None})
    with (world.catalog / "sources" / "au.yaml").open("a") as file:
        file.write("  limits: {max_scratch_bytes: 5}\n")

    class Held(FileServer):
        """Holds a file to the caller's cap, as the shared client does."""

        def get(self, url: str, params: Any = None, **kw: Any) -> HttpResponse:
            if len(cast("bytes", self.files[url])) > kw["max_bytes"]:
                raise UpstreamError(f"body is over {kw['max_bytes']} bytes", status=413)
            return super().get(url, params, **kw)

    (row,) = world.fill(Held({"u/f-cr1": docx(para("one"))}))
    assert (row.status, row.error_class) == ("failed", "resource"), row.message


def test_a_row_from_a_time_that_has_not_come_does_not_stop_a_source() -> None:
    at = datetime(2026, 12, 23, tzinfo=UTC)
    then = (at + timedelta(days=3650)).isoformat()
    row = RunRow("s", "r", "run", then, then, "ok")
    assert order({"s": Asking(WEEK)}, [row], at) == ["s"]


def test_a_source_that_keeps_failing_is_tried_less_and_less_often() -> None:
    at = datetime(2026, 12, 23, tzinfo=UTC)

    def failed(n: int) -> list[RunRow]:
        return [RunRow("s", "r", "run", at.isoformat(), at.isoformat(), "failed", "transient") for _ in range(n)]

    assert next_try([], Asking(WEEK)) is None
    early = timedelta(hours=12)  # a timer never starts at quite the same time
    waits = [next_try(failed(n), Asking(WEEK)) for n in (1, 2, 3, 4, 5, 3000)]
    assert waits == [at + timedelta(days=n) - early for n in (1, 2, 4, 7, 7, 7)]
    good = [RunRow("s", "r", "run", at.isoformat(), at.isoformat(), "ok")]
    assert next_try(good, Asking(WEEK)) == at + WEEK - early
    assert next_try(good, Asking(timedelta(hours=6))) == at + timedelta(hours=3), "never more than half of a period"


@pytest.mark.parametrize(
    ("cadence", "days"),
    [
        ("weekly", 7),
        ("irregular", 7),
        ("semi-annual", 182),
        ("annual", 365),
        ("one-off (2012)", None),
        ("frozen", None),
    ],
)
def test_each_cadence_is_asked_after_its_own_period(cadence: str, days: int | None, tmp_path: Path) -> None:
    catalog = _catalog(tmp_path / "real", GOOD)
    file = catalog / "sources" / "au.yaml"

    def write(**changed: Any) -> None:
        file.write_text(yaml.safe_dump({GOOD: {**ENTRIES[GOOD], "cadence": cadence, **changed}}))

    def asked(day: int, **options: Any) -> int:
        at, run_id = AT + timedelta(days=day), f"urn:minetl:run:fill/{day}"
        return len(_fill(tmp_path, FakeArcgis(), at, (GOOD,), catalog=catalog, run_id=run_id, **options))

    write()
    assert asked(0) == 1
    if days is not None:
        assert (asked(days - 1), asked(days)) == (0, 1)
        return
    late = 365 * 20
    assert (asked(late), asked(late, accept=(GOOD,)), asked(late + 1)) == (0, 1, 0), "a person can ask"
    write(title="Another title")
    assert asked(late + 2) == 0, "what is asked of the publisher is the same"
    write(options={"page_size": 1000})
    (state,) = _states(tmp_path, (GOOD,), AT + timedelta(days=late + 2)).values()
    assert state.state == "due"
    assert (asked(late + 2), asked(late + 3)) == (1, 0), "a changed entry is asked once"


def test_a_fetch_held_for_its_drop_is_recorded_as_held_and_tried_again(tmp_path: Path) -> None:
    at = datetime(2026, 12, 23, tzinfo=UTC)
    _fill(tmp_path, FakeArcgis(), at, (GOOD,))
    gutted = FakeArcgis()
    gutted.features = gutted.features[:1]
    held = _fill(tmp_path, gutted, at + WEEK, (GOOD,))[0]
    assert held.status == "held" and held.snapshot_id is None and "held" in (held.message or "")
    assert _states(tmp_path, (GOOD,), at + WEEK)[GOOD].state == "held"
    assert _fill(tmp_path, gutted, at + WEEK + timedelta(hours=1), (GOOD,)) == [], "not twice in a day"
    assert [r.status for r in _fill(tmp_path, gutted, at + WEEK + timedelta(days=1), (GOOD,))] == ["held"]
    assert [r.status for r in _fill(tmp_path, FakeArcgis(), at + WEEK * 2, (GOOD,))] == ["unchanged"]


def test_a_fetch_short_of_the_publishers_count_fails_with_both_numbers_and_the_table_stays(tmp_path: Path) -> None:
    first = _fill(tmp_path, FakeArcgis(), AT, (GOOD,))[0]
    tables = {p: p.read_bytes() for p in (tmp_path / "store" / "tables").rglob("*.parquet")}
    short = Publisher("arcgis")
    short.leaves_out = True
    failed = _fill(tmp_path, short, AT + WEEK, (GOOD,))[0]
    assert (failed.status, failed.error_class) == ("failed", "changed_shape")
    said = f"{first.row_count - 1} of the {first.row_count} records the publisher counts arrived"
    assert failed.message == f"fetch: {said}; without {LAST_ID}; the last table stays"
    assert tables and all(path.read_bytes() == body for path, body in tables.items())


def test_every_table_kind_is_filled_without_being_listed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    class Tables: ...

    class Collection:
        is_whole = False

    registry.kinds()  # load the built kinds before adding to them
    for kind, cls in (("new_tables", Tables), ("new_collection", Collection)):
        monkeypatch.setitem(registry._KINDS, kind, cls)  # pyright: ignore[reportPrivateUsage]
    filled = registry.table_kinds()
    assert {"arcgis", "arcgis_image", "cog_grid", "wfs", "file", "ckan", "new_tables"} <= filled
    # `ckan_files` is a collection the runner registers, so it is there only once `runner.run` is imported
    collections = {"new_collection", "cog_grid_files", "arcgis_image_windows", "kml_link_files"}
    assert collections <= registry.kinds() - filled <= collections | {"ckan_files"}

    (tmp_path / "sources").mkdir()
    (tmp_path / "sources" / "au.yaml").write_text("au_x_new: {kind: new_tables}\nau_x_many: {kind: new_collection}\n")
    assert catalogue_sources(tmp_path) == ["au_x_new"]


# -- collections -----------------------------------------------------------------------------------------------------

LISTING, SOURCE = "au_qld_gsq_reports", "au_qld_gsq_report_files"
W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
MC = 'xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006"'
COLLECTION = """
au_qld_gsq_report_files:
  title: Report files
  publisher: A Survey
  country: AU
  kind: ckan_files
  url: https://example.org
  options: {OPTIONS}
  licence: CC-BY-4.0
  licence_url: https://creativecommons.org/licenses/by/4.0/
  attribution: (c) A Survey
  redistribute: true
  licence_evidence: confirmed
"""


def entry(select: str | None = None) -> str:
    options = f"{{from: {LISTING}{f', select: {select}' if select else ''}}}"
    return COLLECTION.replace("{OPTIONS}", options)


def docx(body: str) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        z.writestr("word/document.xml", f"<w:document {W}{MC}><w:body>{body}</w:body></w:document>")
    return out.getvalue()


def para(text: str, extra: str = "", section: str = "") -> str:
    props = f"<w:pPr><w:sectPr>{section}</w:sectPr></w:pPr>" if section else ""
    return f"<w:p>{props}<w:r><w:t>{text}</w:t>{extra}</w:r></w:p>"


def main_json(report: str, mines: Any) -> bytes:
    return json.dumps({"Open_Report": {"REPORT_ID": report, "REPORT_IS_OF_SITE_MINE": mines}}).encode()


class FileServer:
    """Serves each file from its URL and records what was asked."""

    def __init__(self, files: Mapping[str, bytes | BaseException]) -> None:
        self.files = dict(files)
        self.asked: list[str] = []

    def get(self, url: str, params: Any = None, *, to: Path | None = None, **kw: Any) -> HttpResponse:
        self.asked.append(url)
        reply = self.files[url]
        if isinstance(reply, BaseException):
            raise reply
        assert to is not None, "a file of a collection is downloaded to disk"
        to.write_bytes(reply)
        return HttpResponse(200, {}, b"")

    def stats(self) -> Mapping[str, Any]:
        return {}


class World:
    """A store holding the listing source's tables, and a catalogue with the collection."""

    def __init__(
        self,
        tmp: Path,
        reports: Mapping[str, list[float] | None],
        files: list[tuple[str, str, str, str]] | None = None,  # report, file id, format, name
        closed: frozenset[str] = frozenset(),
    ) -> None:
        self.tmp = tmp
        self.url = f"file://{tmp}/store"
        self.store = FsFiles(self.url)
        self.catalog = tmp / "catalog"
        (self.catalog / "sources").mkdir(parents=True)
        (self.catalog / "countries.yaml").write_text("AU:\n  name: Australia\n")
        self.select(None)
        self.reports = reports
        self.files = files or [(r, f"f-{r}", "docx", f"OCR extract of report {r}") for r in reports]
        self.closed = closed
        self.list_tables()
        asyncio.run(self.stored_listing())

    async def stored_listing(self) -> None:
        # a collection is due only once its listing source has a snapshot
        raw = StoreRaw(self.store, self.tmp / "work" / "scratch")

        async def chunks() -> AsyncIterator[bytes]:
            yield b"{}"

        sha, size = await raw.put(LISTING, chunks(), "json")
        unit_record = UnitRecord(
            f"{LISTING}/data/page:0", sha, size, "landed", "data", "data", "application/json", "json"
        )
        units = (unit_record,)
        identity = snapshot_id(LISTING, [(unit_record.unit_id, sha)], {}, None)
        await raw.commit(Snapshot(identity, LISTING, None, Watermark(None), AT.isoformat(), True, {}, units))

    def list_tables(self, sizes: Mapping[str, int] | None = None, snapshot: str = "s1") -> None:
        urns = {r: str(document_urn(LISTING, r)) for r in self.reports}
        docs = pa.table(
            {"urn": list(urns.values()), "native_id": list(self.reports), "bbox": list(self.reports.values())},
            schema=pa.schema([("urn", pa.string()), ("native_id", pa.string()), ("bbox", pa.list_(pa.float64()))]),
        )
        files = pa.table(
            {
                "document_urn": [urns[r] for r, *_ in self.files],
                "file_id": [f for _, f, *_ in self.files],
                "name": [n for *_, n in self.files],
                "format": [fmt for _, _, fmt, _ in self.files],
                "size_bytes": [(sizes or {}).get(f, 10) for _, f, *_ in self.files],
                "modified_at": ["2020-01-01"] * len(self.files),
                "urls": [[f"u/{f}"] for _, f, *_ in self.files],
                "is_open": [f not in self.closed for _, f, *_ in self.files],
            }
        )
        for name, table in (("documents", docs), ("document_files", files)):
            stamped = table.replace_schema_metadata({b"minetl.snapshot": snapshot.encode()})
            asyncio.run(
                self.store.write(table_path(LISTING, name, 0), parquet_bytes(stamped, {"minetl.snapshot": snapshot}))
            )

    def select(self, select: str | None) -> None:
        (self.catalog / "sources" / "au.yaml").write_text(entry(select))

    def sites(self, lon: list[float], lat: list[float], depth_m: list[float | None]) -> None:
        table = pa.table({"lon": lon, "lat": lat, "depth_m": depth_m})
        asyncio.run(self.store.write("facets/site/all/part-00000.parquet", parquet_bytes(table, {})))

    def fill(self, server: FileServer, at: datetime = AT, **options: Any) -> list[RunRow]:
        return _fill(self.tmp, server, at, (SOURCE,), catalog=self.catalog, **options)

    def land(self, server: FileServer, **options: Any) -> Collected:
        """The two stages `fill` runs for a collection, with the batch size or the dry run a test needs."""

        async def go() -> Collected:
            raw = StoreRaw(self.store, self.tmp / "work" / "scratch")
            none: Any = None
            spec = Catalogue(self.catalog).source(SOURCE).entry.spec
            collection = collection_of(spec, cast("Any", server), none, self.store)
            assert collection is not None
            pick = await selection(self.store, collection, {})
            collected = await land_collection(collection, raw, driver(raw), select=pick, **options)
            if not options.get("dry_run"):
                work = self.tmp / "work" / "decode" / SOURCE
                report = await run(self.store, raw, work, self.catalog, [SOURCE], stages=("tables",))
                assert report.error is None
            return collected

        return asyncio.run(go())

    @property
    def raw(self) -> StoreRaw:
        return StoreRaw(self.store, self.tmp / "read")

    def chain(self) -> list[Snapshot]:
        return asyncio.run(self.raw.chain(SOURCE))

    def body(self, unit_id: str) -> bytes:
        unit = asyncio.run(self.raw.units(SOURCE))[unit_id]
        return asyncio.run(self.raw.open(SOURCE, unit))

    def rows(self, resource: str = "ocr_text", part: int | None = None) -> list[dict[str, Any]]:
        paths = asyncio.run(self.store.list(f"tables/{SOURCE}/{resource}/"))
        if part is not None:
            paths = [table_path(SOURCE, resource, part)]
        return [r for p in sorted(paths) for r in pq.read_table(self.tmp / "store" / p).to_pylist()]


def unit(file_id: str, resource: str = "ocr_text") -> str:
    return f"{SOURCE}/{resource}/id:{file_id}"


def test_pages_follow_page_breaks_and_sections_and_a_text_box_is_read_once() -> None:
    box = "<w:txbxContent>" + para("boxed") + "</w:txbxContent>"
    body = (
        para("one", section='<w:type w:val="nextPage"/>')
        + para(
            "two",
            f"<mc:AlternateContent><mc:Choice>{box}</mc:Choice><mc:Fallback>{box}</mc:Fallback></mc:AlternateContent>",
        )
        + para("still two", '<w:br w:type="page"/><w:t>three</w:t>', section='<w:type w:val="nextPage"/>')
        + para("same page", section='<w:type w:val="continuous"/>')
    )
    assert docx_pages(docx(body)) == [(1, "one"), (2, "boxed\ntwo\nstill two"), (3, "three\nsame page")]
    assert docx_pages(docx(para("no markers") + para("at all"))) == [(None, "no markers\nat all")]


def test_files_are_stored_as_served_extracted_in_the_same_pass_and_never_fetched_twice(tmp_path: Path) -> None:
    paged = docx(para("one", section='<w:type w:val="nextPage"/>') + para("two", section='<w:type w:val="nextPage"/>'))
    main = main_json("cr1", ["mine/7"])
    world = World(
        tmp_path,
        {"cr1": None, "cr2": None},
        [
            ("cr1", "w1", "docx", "OCR extract of report cr1"),
            ("cr1", "m1", "json", "Report_Main_1"),
            ("cr1", "other", "json", "Something else"),
            ("cr2", "w2", "docx", "OCR extract of report cr2"),
            ("cr2", "shut", "docx", "OCR extract of report cr2"),
        ],
        closed=frozenset({"shut"}),
    )
    server = FileServer({"u/w1": paged, "u/m1": main, "u/w2": b"not a zip"})
    dry = world.land(server, dry_run=True)
    assert (dry.todo, server.asked) == (3, [])
    (first,) = world.fill(server)
    assert (first.status, first.changed_unit_count, sorted(server.asked)) == ("ok", 3, ["u/m1", "u/w1", "u/w2"])
    assert world.body(unit("w1")) == paged and world.body(unit("m1", "report_main")) == main
    assert world.body(unit("w2")) == b"not a zip", "a file that cannot be read is kept as served all the same"
    assert [(r["file_id"], r["word_page"], r["text"], r["text_missing"]) for r in world.rows()] == [
        ("w1", 1, "one", None),
        ("w1", 2, "two", None),
        ("w2", None, None, "invalid"),
    ]
    assert "page" not in world.rows()[0]
    (row,) = world.rows("report_main")
    assert (row["file_id"], row["REPORT_ID"], row["REPORT_IS_OF_SITE_MINE"]) == ("m1", "cr1", '["mine/7"]')
    assert json.loads(row["open_report"]) == json.loads(main)["Open_Report"]

    server.asked.clear()
    (again,) = world.fill(server, AT + WEEK)
    assert (again.status, again.unit_count, server.asked) == ("unchanged", 0, [])
    assert again.row_count == first.row_count == 4 and len(world.chain()) == 1
    assert waits(tmp_path) == {}


def test_the_catalogue_says_which_files_and_the_facet_orders_them(tmp_path: Path) -> None:
    boxes = {"cr1": None, "cr2": [150.0, -25.0, 150.01, -24.99], "cr3": [140.0, -20.0, 140.01, -19.99]}
    world = World(tmp_path, {**boxes, "cr4": [138.0, -28.0, 153.0, -10.0]})
    server = FileServer({f"u/f-cr{n}": docx(para(f"report {n}")) for n in range(1, 5)})
    world.select("{near: site, has: depth_m, within_km: 5}")
    assert world.fill(server) == [] and server.asked == [], "waiting: the facet is not built yet"
    world.sites([140.0, 150.0], [-20.0, -25.0], [30.0, None])
    world.fill(server)
    assert server.asked == ["u/f-cr3"]  # cr2's mine records no depth
    every, deep = (asyncio.run(anchor_points(world.store, "site", has)) for has in (None, "depth_m"))
    assert (len(every), deep) == (2, [(140.0, -20.0)])
    world.select("{near: site, has: depth_m}")
    world.fill(server, AT + WEEK)
    assert server.asked == ["u/f-cr3", "u/f-cr2", "u/f-cr4", "u/f-cr1"]  # cr4 covers the state; cr1 has no footprint
    assert len(world.rows()) == 4
    assert all(s.params == {} for s in world.chain()), "the selection is not part of a snapshot's identity"


def test_a_slice_that_reaches_the_cap_is_ok_and_the_next_goes_on(tmp_path: Path) -> None:
    world = World(tmp_path, {f"cr{n}": None for n in range(1, 6)})
    clock = [AT]

    class Slow(FileServer):
        def get(self, url: str, params: Any = None, **kw: Any) -> HttpResponse:
            clock[0] += timedelta(minutes=1)  # a file takes a minute
            return super().get(url, params, **kw)

    server = Slow({f"u/f-cr{n}": docx(para(f"report {n}")) for n in range(1, 6)})
    slices = [world.fill(server, now=lambda: clock[0], cap=timedelta(minutes=2))[0] for _ in range(3)]
    assert [(r.status, r.message, r.unit_count) for r in slices] == [
        ("ok", CAPPED, 2),
        ("ok", CAPPED, 2),
        ("ok", None, 1),
    ]
    assert server.asked == [f"u/f-cr{n}" for n in range(1, 6)] and slices[-1].row_count == 5
    assert world.fill(server, clock[0], now=lambda: clock[0]) == [], "complete: due again after its cadence"


def test_a_collection_waits_for_its_listing_and_is_fetched_after_it_in_the_same_pass(tmp_path: Path) -> None:
    with (_catalog(tmp_path, LISTING) / "sources" / "au.yaml").open("a") as file:
        file.write(entry())
    packages = [package(f"cr{n}", f"Report {n}") for n in (1, 2)]
    routes: dict[str, Any] = {}
    for p in packages:
        for r in p["resources"]:
            r["format"] = "docx"
            routes[r["download_url"]] = docx(para(p["name"]))
    http = client(Web(packages, routes))

    assert _fill(tmp_path, http, AT, (SOURCE,), catalog=tmp_path) == [], "its listing is not stored"
    rows = _fill(tmp_path, http, AT, (SOURCE, LISTING), catalog=tmp_path)
    assert [(r.source, r.status) for r in rows] == [(LISTING, "ok"), (SOURCE, "ok")]
    assert rows[1].changed_unit_count == 2 and rows[1].row_count == 2


def test_a_pass_killed_inside_a_batch_goes_on_with_that_batch(tmp_path: Path) -> None:
    world = World(tmp_path, {f"cr{n}": None for n in range(1, 6)})
    bodies = {f"u/f-cr{n}": docx(para(f"report {n}")) for n in range(1, 6)}
    two = len(bodies["u/f-cr1"]) * 2
    with pytest.raises(KeyboardInterrupt):
        world.land(FileServer({**bodies, "u/f-cr4": KeyboardInterrupt()}), batch_bytes=two)
    assert [len(s.units) for s in world.chain()] == [2]
    server = FileServer(bodies)
    world.land(server, batch_bytes=two)
    assert server.asked == ["u/f-cr4", "u/f-cr5"], "the third file was finished"
    assert [s.is_delta for s in world.chain()] == [True, True, True] and len(world.rows()) == 5
    assert [[r["file_id"] for r in world.rows(part=n)] for n in range(3)] == [
        ["f-cr1", "f-cr2"],
        ["f-cr3", "f-cr4"],
        ["f-cr5"],
    ]


def test_a_changed_file_goes_to_a_later_part_and_the_latest_row_wins(tmp_path: Path) -> None:
    world = World(tmp_path, {"cr1": None, "cr2": None})
    server = FileServer({"u/f-cr1": docx(para("first")), "u/f-cr2": docx(para("kept"))})
    world.fill(server)
    first = (tmp_path / "store" / table_path(SOURCE, "ocr_text", 0)).read_bytes()
    server.files["u/f-cr1"] = docx(para("second"))
    server.asked.clear()
    world.list_tables(sizes={"f-cr1": 11}, snapshot="s2")
    world.fill(server, AT + WEEK)
    assert server.asked == ["u/f-cr1"]
    assert (tmp_path / "store" / table_path(SOURCE, "ocr_text", 0)).read_bytes() == first
    assert world.body(unit("f-cr1")) == server.files["u/f-cr1"]
    assert world.body(unit("f-cr2")) == server.files["u/f-cr2"]
    latest = {r["file_id"]: r["text"] for r in world.rows()}  # parts in order: a later row replaces an earlier one
    assert latest == {"f-cr1": "second", "f-cr2": "kept"}


def test_a_failed_file_is_left_out_and_a_refusing_host_ends_the_pass(tmp_path: Path) -> None:
    world = World(tmp_path, {f"cr{n}": None for n in range(1, 7)})
    refused = RefusedError("403")
    good = {f"u/f-cr{n}": docx(para(f"report {n}")) for n in (1, 2, 6)}
    server = FileServer({**good, **{f"u/f-cr{n}": refused for n in (3, 4, 5)}})
    (row,) = world.fill(server)
    assert (row.status, row.error_class, row.changed_unit_count) == ("failed", "refused", 2)
    assert list(row.failed_units) == [unit(f"f-cr{n}") for n in (3, 4, 5)]
    assert "u/f-cr6" not in server.asked and len(asyncio.run(world.raw.units(SOURCE))) == 2 and row.row_count == 2
    server.asked.clear()
    world.fill(server, AT + timedelta(days=1))  # what failed before goes last, so the pass gets past the dead files
    assert server.asked == ["u/f-cr6", "u/f-cr3", "u/f-cr4", "u/f-cr5"]


def test_a_failed_file_is_named_though_the_update_returned(tmp_path: Path) -> None:
    """CocoIndex's `update()` returns normally when a component of `mount_each` fails: its handler is what tells."""
    world = World(tmp_path, {f"cr{n}": None for n in (1, 2, 3)})
    good = {f"u/f-cr{n}": docx(para(f"report {n}")) for n in (1, 3)}
    (row,) = world.fill(FileServer({**good, "u/f-cr2": UpstreamError("HTTP 404", status=404)}))
    assert (row.status, row.changed_unit_count, row.failed_units) == ("ok", 2, (unit("f-cr2"),))
    assert [len(s.units) for s in world.chain()] == [2], "the others are committed together"


@pytest.mark.parametrize(
    ("answer", "said"),
    [
        (UpstreamError("HTTP 404", status=404), "changed_shape"),
        (UpstreamError("HTTP 413", status=413), "resource"),
        (transient(), "transient"),
        (RefusedError("403"), "refused"),
    ],
    ids=["gone", "too large", "down", "refused"],
)
def test_a_slice_whose_every_file_failed_has_failed_and_one_that_got_some_says_what_it_did_not(
    tmp_path: Path, answer: Exception, said: str
) -> None:
    world = World(tmp_path, {"cr1": None, "cr2": None})
    server = FileServer({"u/f-cr1": answer, "u/f-cr2": answer})
    (none,) = world.fill(server)
    assert (none.status, none.error_class, len(none.failed_units)) == ("failed", said, 2)
    assert (none.message or "").startswith("fetch: ")

    server.files["u/f-cr1"] = docx(para("report 1"))
    (some,) = world.fill(server, AT + WEEK)
    assert (some.status, some.error_class, some.failed_units) == ("ok", said, (unit("f-cr2"),))
    (state,) = asyncio.run(states(world.store, world.raw, world.catalog, [SOURCE], None, AT + WEEK))
    assert state.state == "stored" and state.is_listed and not state.needs_person
    assert f"1 of the files asked for failed ({said})" in state.reason


@pytest.mark.parametrize(
    ("answers", "said"),
    [
        ((UpstreamError("HTTP 404", status=404), UpstreamError("HTTP 410", status=410)), "ok"),
        ((UpstreamError("HTTP 404", status=404), UpstreamError("HTTP 400", status=400)), "failed"),
        ((UpstreamError("HTTP 404", status=404), RefusedError("403")), "failed"),
        ((UpstreamError("HTTP 404", status=404), transient()), "failed"),
        ((UpstreamError("HTTP 404", status=404), HtmlAnswerError("a web page")), "failed"),
    ],
    ids=["gone", "another status", "refused", "down", "a web page"],
)
def test_a_collection_that_holds_files_is_not_failing_when_the_rest_are_gone(
    answers: tuple[Exception, Exception], said: str, tmp_path: Path
) -> None:
    world = World(tmp_path, {"cr1": None, "cr2": None, "cr3": None})
    lost = {f"u/f-cr{n}": answer for n, answer in zip((2, 3), answers, strict=True)}
    server = FileServer({"u/f-cr1": docx(para("report 1")), **lost})
    world.fill(server)
    rows = [row for n in range(1, 5) for row in world.fill(server, AT + WEEK * n)]  # more than the breaker allows
    assert [(r.status, r.changed_unit_count, len(r.failed_units)) for r in rows] == [(said, 0, 2)] * 4
    if said == "ok":
        assert {r.error_class for r in rows} == {"changed_shape"}
        assert world.fill(server, AT + WEEK * 4 + timedelta(days=6)) == [], "asked at its cadence, as any other"
        (state,) = asyncio.run(states(world.store, world.raw, world.catalog, [SOURCE], None, AT + WEEK * 4))
        assert state.state == "stored" and state.is_listed and not state.needs_person
        assert "2 of the files asked for failed (changed_shape)" in state.reason


def test_dead_files_at_the_head_of_the_order_do_not_stop_the_pass(tmp_path: Path) -> None:
    world = World(tmp_path, {f"cr{n}": None for n in range(1, 7)})
    gone = {f"u/f-cr{n}": UpstreamError("HTTP 404", status=404) for n in (1, 2, 3)}
    server = FileServer({**gone, **{f"u/f-cr{n}": docx(para(f"report {n}")) for n in (4, 5, 6)}})
    (row,) = world.fill(server)
    assert (row.status, row.changed_unit_count, len(row.failed_units)) == ("ok", 3, 3)
    server.files["u/f-cr1"] = transient()  # one file left to get and the host is down: nothing was filled
    world.list_tables(sizes={"f-cr1": 11}, snapshot="s2")
    server.files.update({f"u/f-cr{n}": docx(para(f"report {n}")) for n in (2, 3)})
    (later,) = world.fill(server, AT + WEEK)
    assert (later.status, later.changed_unit_count) == ("ok", 2), "the others answered"
    (down,) = world.fill(server, AT + WEEK * 2)
    assert (down.status, down.error_class) == ("failed", "transient")


def test_publish_and_verify_cover_the_whole_chain(tmp_path: Path) -> None:
    world = World(tmp_path, {"cr1": None, "cr2": None})
    world.land(FileServer({f"u/f-cr{n}": docx(para(f"report {n}")) for n in (1, 2)}), batch_bytes=1)
    assert len(world.chain()) == 2
    repo = FilePublisher(tmp_path / "remote", SOURCE_REPO)
    report = publish(world.url, world.catalog, repo, [SOURCE])
    assert not report.failed and not report.held
    checked = verify(world.url, world.catalog, repo, SOURCE)
    assert (checked.is_ok, checked.bodies_ok, checked.tables_ok) == (True, 2, 4)
    text = repo.fetch("README.md", tmp_path / "card").read_text()
    assert f"`{SOURCE}`: a file that changed is in more than one table part" in text
    assert [p for p in asyncio.run(world.store.list(raw_prefix(SOURCE)))], "the packs are what was published"


def test_reads_grow_with_the_batches_not_with_their_square(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    reads: Counter[str] = Counter()
    read, footer = FsFiles.read, run_module._footer  # pyright: ignore[reportPrivateUsage]

    async def counted_read(store: FsFiles, path: str) -> bytes:
        reads[path.split("/")[0]] += 1
        return await read(store, path)

    async def counted_footer(store: Any, path: str) -> Any:
        reads["footer"] += 1
        return await footer(store, path)

    monkeypatch.setattr(FsFiles, "read", counted_read)
    monkeypatch.setattr(run_module, "_footer", counted_footer)
    for batches in (2, 4):  # the counts are exact, so two sizes show the growth
        world = World(tmp_path / str(batches), {f"cr{n}": None for n in range(batches)})
        server = FileServer({f"u/f-cr{n}": docx(para(str(n))) for n in range(batches)})
        reads.clear()
        world.land(server, batch_bytes=1)
        assert (len(world.chain()), reads["snapshots"] - batches, reads["footer"]) == (batches, 0, 0)
        reads.clear()
        world.land(server)  # nothing new: each snapshot is read once, and each part's two footers once
        assert (reads["snapshots"], reads["footer"]) == (batches, 2 * batches)


def test_the_default_part_and_a_whole_listing_are_written_as_before() -> None:
    table = Output("data", kind="table")
    assert published_path(table, LISTING) == table_path(LISTING, "data", 0)
    assert published_path(table, LISTING, 3) == table_path(LISTING, "data", 3)
    recorded = {
        "snapshot_id": "abcdefghijklmnopqrstuv2345",
        "source": LISTING,
        "parent": None,
        "watermark": {"value": None, "is_strong": False, "modified_at": None},
        "fetched_at": "2026-12-23T00:00:00+00:00",
        "is_complete": True,
        "params": {},
        "units": [
            {
                **dict.fromkeys(("unit_id", "sha256", "status", "resource", "table", "media_type", "ext"), "x"),
                "byte_count": 1,
                "part": "rows",
                "index": 0,
                "pack": None,
            }
        ],
    }
    written = Snapshot.from_json(recorded).to_json()
    assert json.loads(json.dumps(written)) == recorded


def test_a_source_over_the_scratch_cap_names_the_cap_and_the_way_out(tmp_path: Path) -> None:
    store = FsFiles(f"file://{tmp_path / 'store'}")
    catalog = _catalog(tmp_path / "real", GOOD)
    none: Any = None
    (row,) = asyncio.run(
        fill(
            store,
            StoreRaw(store, tmp_path / "work" / "scratch", max_scratch_bytes=100),
            tmp_path / "work",
            catalog,
            (GOOD,),
            http=lambda _: Server(),
            staging=none,
            run_id="urn:minetl:run:fill/test",
            now=lambda: AT,
        )
    )
    said = "fetch: more than 100 bytes wait in scratch; make the source a collection"
    assert (row.status, row.error_class, row.message) == ("failed", "resource", said)
    found = _states(tmp_path, (GOOD,), AT)[GOOD]
    assert found.needs_person and found.is_listed and said in found.reason and not found.command
