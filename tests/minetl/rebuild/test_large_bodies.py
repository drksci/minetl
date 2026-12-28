"""Bodies larger than memory: they go to scratch as they arrive, enter the store whole or not at all, and the
adapter contract holds for the sources that have them."""

from __future__ import annotations

import asyncio
import io
import os
import shutil
import urllib.request
import zipfile
from collections.abc import AsyncIterator, Mapping
from contextlib import nullcontext
from pathlib import Path
from typing import Any, cast

import pytest
import yaml

from minetl.connectors import registry
from minetl.connectors.ports import ConnectorContext, ConnectorSpec, Limits
from minetl.contracts import sha256_hex, sizes, tables_prefix
from minetl.core.errors import TransientError
from minetl.core.http import HttpClient, HttpResponse
from minetl.core.paths import staged_path
from minetl.harness.adapter_contract import assert_adapter_contract
from minetl.landing.check import classify
from minetl.landing.connector import ConnectorAdapter
from minetl.landing.land import land
from minetl.landing.ports import FileBody, ScratchFullError
from minetl.landing.raw import StoreRaw
from minetl.publish.stores import LocalObjectStore
from minetl.runner.fill import fill
from minetl.services.http import Client
from minetl.store.files import FsFiles
from rebuild.serving import Down, resuming

URL = "https://files.test/extract"
CSV_OPTIONS = {"format": "csv"}
LARGE = ("ID,NAME\n" + "".join(f"{i},row {i:060d}\n" for i in range(150_000))).encode()  # over the unit target
OSM = b"""<?xml version="1.0"?><osm version="0.6">
<node id="1" lat="-27.5" lon="153.0"><tag k="place" v="town"/><tag k="name" v="A"/></node>
<node id="2" lat="-28.5" lon="152.0"><tag k="place" v="village"/><tag k="name" v="B"/></node></osm>"""


class Reply:
    """A response read piece by piece; it notes the largest piece asked for, and can stop part-way."""

    status = 200

    def __init__(self, body: bytes, stops_at: int | None = None) -> None:
        self.headers = {"Content-Length": str(len(body))}
        self._body = io.BytesIO(body if stops_at is None else body[:stops_at])
        self.largest = 0

    def read(self, amt: int = -1, /) -> bytes:
        assert amt > 0, "the whole body was asked for at once"
        self.largest = max(self.largest, amt)
        return self._body.read(amt)


def client(reply: Any) -> Client:
    def opener(request: urllib.request.Request, timeout: float) -> Any:
        return nullcontext(reply())

    return Client(opener=opener, retries=1, pause=0, sleep=lambda _: None, log=lambda _: None)


def adapter(
    http: HttpClient,
    options: Mapping[str, Any] = CSV_OPTIONS,
    source: str = "au_test_large",
    staging: Any = None,
    limits: Limits | None = None,
) -> ConnectorAdapter:
    spec = ConnectorSpec(source_id=source, kind="file", url=URL, crs="EPSG:4326", options=dict(options))
    return ConnectorAdapter(
        source, lambda h: registry.build(spec, ConnectorContext(http=h, staging=staging)), http, limits=limits
    )


def contract(body: bytes, options: Mapping[str, Any], tmp: Path, columns: tuple[str, ...]) -> None:
    asyncio.run(
        assert_adapter_contract(
            lambda: adapter(client(lambda: Reply(body)), options),
            lambda: adapter(Down(), options),
            tmp,
            expect_columns=columns,
        )
    )


def test_a_large_body_is_read_in_pieces_and_its_hash_is_that_of_the_whole(tmp_path: Path) -> None:
    replies: list[Reply] = []

    def reply() -> Reply:
        replies.append(Reply(LARGE))
        return replies[-1]

    async def go() -> None:
        raw = StoreRaw(FsFiles(f"file://{tmp_path / 'store'}"), tmp_path / "scratch")
        snapshot = await land(adapter(client(reply)), raw, resuming(raw))
        (unit,) = snapshot.units
        assert unit.sha256 == sha256_hex(LARGE) and unit.byte_count == len(LARGE) >= sizes.TARGET_UNIT_BYTES
        assert unit.pack is None
        assert (await raw.path("au_test_large", unit)).read_bytes() == LARGE

    asyncio.run(go())
    assert replies and max(r.largest for r in replies) <= 1 << 20


def test_a_download_lands_in_the_scratch_folder_is_taken_over_without_a_copy_and_waits_once(tmp_path: Path) -> None:
    seen: list[tuple[Path, int]] = []

    class Watched(StoreRaw):
        async def put(self, source: str, chunks: AsyncIterator[bytes], ext: str) -> tuple[str, int]:
            assert isinstance(chunks, FileBody) and chunks.path.is_relative_to(self.scratch(source))
            download, inode = chunks.path, chunks.path.stat().st_ino
            put = await super().put(source, chunks, ext)
            waiting = self.scratch(source) / f"{put[0]}.{ext}"
            assert not download.exists()
            seen.append((waiting, inode - waiting.stat().st_ino))
            return put

    class Fails(FsFiles):
        async def put_file(self, path: str, source: Path) -> None:
            raise OSError("the disk is full")

    async def go() -> None:
        raw = Watched(Fails(f"file://{tmp_path / 'store'}"), tmp_path / "scratch")
        with pytest.raises(OSError):
            await land(adapter(client(lambda: Reply(LARGE))), raw, resuming(raw))
        assert [moved for _, moved in seen] == [0]  # the same file, renamed
        # what failed is the store: the body waits under its hash for the next attempt, and nothing is left beside it
        assert [p for p in raw.scratch("au_test_large").rglob("*") if p.is_file()] == [waiting for waiting, _ in seen]

    asyncio.run(go())


def test_a_large_body_is_copied_in_from_a_store_that_has_no_local_paths(tmp_path: Path) -> None:
    class Remote(FsFiles):
        def local_path(self, path: str) -> str | None:
            return None

        async def read(self, path: str) -> bytes:
            assert not path.endswith(".csv"), "a large body was read whole"
            return await super().read(path)

    async def go() -> None:
        store = Remote(f"file://{tmp_path / 'store'}")
        snapshot = await land(adapter(client(lambda: Reply(LARGE))), (raw := StoreRaw(store)), resuming(raw))
        path = await StoreRaw(store, tmp_path / "other").path("au_test_large", snapshot.units[0])
        assert path.is_relative_to(tmp_path / "other") and path.read_bytes() == LARGE

    asyncio.run(go())


def test_a_download_that_stops_part_way_leaves_nothing_behind(tmp_path: Path) -> None:
    async def stopped() -> AsyncIterator[bytes]:
        yield b"half"
        raise TransientError("the connection dropped")

    async def go() -> None:
        store = FsFiles(f"file://{tmp_path / 'store'}")
        raw = StoreRaw(store, tmp_path / "scratch")
        with pytest.raises(TransientError):
            await land(adapter(client(lambda: Reply(LARGE, stops_at=3_000_000))), raw, resuming(raw))
        with pytest.raises(TransientError):
            await raw.put("au_test_large", stopped(), "csv")
        assert await store.list("") == [] and not [p for p in (tmp_path / "scratch").rglob("*") if p.is_file()]
        to = tmp_path / "file"
        with pytest.raises(TransientError):
            client(lambda: Reply(LARGE, stops_at=10)).get(URL, to=to)
        assert not list(tmp_path.glob("file*"))

    asyncio.run(go())


def test_more_than_the_scratch_cap_is_a_resource_error(tmp_path: Path) -> None:
    async def go() -> None:
        small = adapter(client(lambda: Reply(LARGE)), limits=Limits(max_scratch_bytes=1000))
        with pytest.raises(ScratchFullError) as downloading:
            await land(small, (raw := StoreRaw(FsFiles(f"file://{tmp_path}"))), resuming(raw))
        with pytest.raises(ScratchFullError):
            raw = StoreRaw(FsFiles(f"file://{tmp_path}"), max_scratch_bytes=1000)
            await land(adapter(client(lambda: Reply(LARGE))), raw, resuming(raw))
        assert classify(downloading.value).value == "resource"

    asyncio.run(go())


def test_a_source_past_the_scratch_cap_fails_and_stores_no_snapshot_and_no_table(tmp_path: Path) -> None:
    entry = {"kind": "file", "country": "AU", "options": {"format": "csv"}}
    entries = {name: {**entry, "url": f"https://{name}.test/a.csv"} for name in ("au_x_large", "au_x_small")}
    (tmp_path / "catalog" / "sources").mkdir(parents=True)
    (tmp_path / "catalog" / "sources" / "au.yaml").write_text(yaml.safe_dump(entries))
    (tmp_path / "catalog" / "countries.yaml").write_text("AU:\n  name: Australia\n")

    class Both:
        def get(self, url: str, params: Any = None, **kw: Any) -> HttpResponse:
            body = LARGE if "large" in url else b"ID\n1\n"
            return client(lambda: Reply(body)).get(url, params, **kw)

        def stats(self) -> Mapping[str, Any]:
            return {}

    store = FsFiles(f"file://{tmp_path / 'store'}")
    rows = asyncio.run(
        fill(
            store,
            StoreRaw(store, tmp_path / "scratch", max_scratch_bytes=1000),
            tmp_path / "work",
            tmp_path / "catalog",
            tuple(entries),
            http=lambda _: cast("HttpClient", Both()),
            staging=cast("Any", None),
            run_id="urn:minetl:run:fill/test",
        )
    )
    said = {r.source: (r.status, r.error_class) for r in rows}
    assert said == {"au_x_large": ("failed", "resource"), "au_x_small": ("ok", None)}
    stored = asyncio.run(store.list(""))
    assert not [p for p in stored if "au_x_large" in p], stored
    assert [p for p in stored if p.startswith(tables_prefix("au_x_small"))], "the other source goes on"


def test_a_larger_limit_in_an_entry_writes_nothing_past_the_source_cap(tmp_path: Path) -> None:
    cap, scratch = 3_000_000, tmp_path / "scratch"
    on_disk: list[int] = []

    class Watched(Reply):
        def read(self, amt: int = -1, /) -> bytes:
            on_disk.append(sum(p.stat().st_size for p in scratch.rglob("*") if p.is_file()))
            return super().read(amt)

    async def go() -> None:
        store = FsFiles(f"file://{tmp_path / 'store'}")
        larger = adapter(client(lambda: Watched(LARGE)), limits=Limits(max_scratch_bytes=2 * len(LARGE)))
        with pytest.raises(ScratchFullError):
            await land(larger, (raw := StoreRaw(store, scratch, max_scratch_bytes=cap)), resuming(raw))
        assert await store.list("") == []

    asyncio.run(go())
    assert 0 < max(on_disk) <= cap, max(on_disk)


def test_a_large_zip_passes_the_adapter_contract(tmp_path: Path) -> None:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_STORED) as z:
        z.writestr("a.csv", LARGE)
    options = {"format": "csv", "archive": "zip", "member": "a.csv"}
    contract(buffer.getvalue(), options, tmp_path, ("ID",))


def test_the_osm_format_passes_the_adapter_contract(tmp_path: Path) -> None:
    import osmium

    (tmp_path / "in.osm").write_bytes(OSM)
    with osmium.SimpleWriter(str(tmp_path / "in.osm.pbf")) as writer:
        for obj in osmium.FileProcessor(str(tmp_path / "in.osm")):
            writer.add(obj)
    body = (tmp_path / "in.osm.pbf").read_bytes()
    options = {
        "format": "osm_pbf",
        "refresh": "cadence",
        "tables": {"places": {"match": {"place": ["town", "village"]}, "keep": ["name"], "geometry": "point"}},
    }
    contract(body, options, tmp_path, ("osm_id", "name"))


@pytest.mark.slow
@pytest.mark.skipif(
    not os.environ.get("MINETL_ACCESS_PIN") or not shutil.which("mdb-export"),
    reason="needs the private pinned zip (MINETL_ACCESS_PIN) and mdbtools",
)
def test_the_pinned_access_database_passes_the_adapter_contract(tmp_path: Path) -> None:
    pin = Path(os.environ["MINETL_ACCESS_PIN"])
    source, sha256 = "au_qld_minocc_db", pin.stem
    staging = LocalObjectStore(tmp_path / "staging")
    staging.put(staged_path(source, "file", sha256, ".zip"), pin.read_bytes())
    options = {"format": "mdb", "archive": "zip", "pin": {"sha256": sha256}}
    asyncio.run(
        assert_adapter_contract(
            lambda: adapter(Down(), options, source, staging),
            lambda: adapter(Down(), options, source, LocalObjectStore(tmp_path / "nothing")),
            tmp_path,
            expect_columns=("SITE_NO",),
        )
    )


def test_an_answer_under_a_cap_that_stops_short_is_not_taken_for_the_whole() -> None:
    """A capped body is read with `read(n)`, which ends quietly when the connection drops: what the publisher said it
    would send is compared with what came, as it is for a body that goes to a file."""
    body = b"ID,NAME\n" + b"1,one\n" * 200
    assert client(lambda: Reply(body)).get(URL, max_bytes=len(body)).body == body
    with pytest.raises(TransientError):
        client(lambda: Reply(body, stops_at=400)).get(URL, max_bytes=len(body))
