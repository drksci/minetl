"""The browser step of the access ladder (D83) in the rebuild. No network: fake publishers, and for the real script a
server on 127.0.0.1, which needs node, playwright-core and Chrome and is skipped without them."""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
from collections.abc import Callable, Generator, Iterable, Mapping
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, ClassVar, cast

import pyarrow as pa
import pytest
from fakes import LAYER_URL, FakeArcgis
from test_minetl_documents import client
from typer.testing import CliRunner

from minetl.connectors.drive import Ask, Body, Get, Unit
from minetl.connectors.kind import Collection, CollectionOptions
from minetl.connectors.ports import ConnectorContext, ConnectorSpec
from minetl.contracts import unit_id
from minetl.core.errors import RefusedError, TransientError, UpstreamError
from minetl.landing.collection import CollectionAdapter
from minetl.landing.connector import adapter_of
from minetl.landing.land import land, land_collection
from minetl.landing.ports import PLAIN, Snapshot, Watermark
from minetl.landing.raw import StoreRaw
from minetl.runner import __main__ as commands
from minetl.services.browser import SessionBrowser
from minetl.services.http import Client
from minetl.store.files import FsFiles

REPO = Path(__file__).resolve().parents[3]
SCRIPT = REPO / "scripts" / "browser_session.mjs"


class Refusing:
    """The plain client's opener: every request is answered 403."""

    def __init__(self) -> None:
        self.asked: list[str] = []

    def __call__(self, req: Any, timeout: float) -> Any:
        self.asked.append(req.full_url)
        raise urllib.error.HTTPError(req.full_url, 403, "Forbidden", cast("Any", {}), None)


class Session:
    """A browser session that gives what `serve` returns for the whole address."""

    def __init__(self, serve: Callable[[str], bytes]) -> None:
        self.serve = serve
        self.asked: list[str] = []
        self.hosts: set[str] = set()

    def answers(self, host: str) -> bool:
        return host in self.hosts

    def fetch(self, url: str, *, max_bytes: int, to: Path | None = None) -> bytes:
        self.asked.append(url)
        body = self.serve(url)
        self.hosts.add(urllib.parse.urlsplit(url).netloc)
        if to is None:
            return body
        to.write_bytes(body)
        return b""


def test_a_request_in_the_browser_waits_its_hosts_pause_once() -> None:
    waits: list[float] = []
    http = Client(
        opener=cast("Any", Refusing()), session=Session(lambda _: b"x"), pause=5, sleep=waits.append, clock=lambda: 0.0
    )
    for _ in range(3):
        http.get("https://files.test/a")
    assert waits == [5.0] * 3, "the plain request that was refused, then three in the browser"


def arcgis(url: str) -> bytes:
    parts = urllib.parse.urlsplit(url)
    bare = f"{parts.scheme}://{parts.netloc}{parts.path}"
    return FakeArcgis().get(bare, dict(urllib.parse.parse_qsl(parts.query))).body


def store(tmp: Path) -> StoreRaw:
    return StoreRaw(FsFiles(f"file://{tmp / 'store'}"), tmp / "scratch")


def test_a_refused_source_is_landed_by_the_browser_and_the_snapshot_says_so(tmp_path: Path) -> None:
    opener, session = Refusing(), Session(arcgis)
    spec = ConnectorSpec(source_id="xx_test_browsed", kind="arcgis", url=LAYER_URL, crs="EPSG:4283", options={})
    http = client(cast("Any", opener), session=session)
    none: Any = None

    async def go() -> tuple[Snapshot, Snapshot, Snapshot]:
        raw = store(tmp_path)
        first = await land(adapter_of(spec, http, none), raw, PLAIN)
        again = await land(adapter_of(spec, http, none), raw, PLAIN)
        held = await store(tmp_path).snapshot(spec.source_id)
        assert held is not None
        return first, again, held

    first, again, held = asyncio.run(go())
    assert first.answered_by == held.answered_by == ("browser",) and first.to_json()["answered_by"] == ("browser",)
    assert again.snapshot_id == first.snapshot_id and "answered_by" not in first.params
    assert len(opener.asked) == 1, "after the browser answered, the host is not asked plainly again"
    queries = [u for u in session.asked if "/query?" in u]
    assert queries and all("where=" in u and "f=" in u for u in queries), "the browser is given the whole address"


def test_the_step_alone_makes_no_new_snapshot(tmp_path: Path) -> None:
    spec = ConnectorSpec(source_id="xx_test_browsed", kind="arcgis", url=LAYER_URL, crs="EPSG:4283", options={})
    none: Any = None

    async def go() -> tuple[Snapshot, Snapshot]:
        raw = store(tmp_path)
        plain = await land(adapter_of(spec, cast("Any", FakeArcgis()), none), raw, PLAIN)
        browsed = await land(
            adapter_of(spec, client(cast("Any", Refusing()), session=Session(arcgis)), none), raw, PLAIN
        )
        return plain, browsed

    plain, browsed = asyncio.run(go())
    assert "answered_by" not in plain.to_json() and browsed.snapshot_id == plain.snapshot_id


class Files(Collection):
    """The files at `urls`, with no listing source."""

    parse_version = "1"
    inputs: ClassVar[Mapping[str, tuple[str, ...]]] = {}
    urls: ClassVar[list[str]]

    def units(self, get: Get) -> Iterable[Unit]:
        return [Unit("files", str(n), Ask(url), "application/octet-stream") for n, url in enumerate(self.urls)]

    def parse(self, bodies: Iterable[Body]) -> Mapping[str, pa.Table]:
        return {}


class Listed(CollectionAdapter):
    """A collection of `urls`."""

    def __init__(self, http: Any, urls: list[str]) -> None:
        of = ConnectorSpec(source_id="xx_test_files", kind="files", url="https://files.test")
        kind = type("Urls", (Files,), {"urls": urls})
        context = ConnectorContext(http=http, staging=cast("Any", None))
        built = kind(of, CollectionOptions.model_validate({"from": "x"}), context)
        super().__init__("xx_test_files", built, {}, http, None)

    async def tables(self, columns: Mapping[str, tuple[str, ...]]) -> dict[str, list[pa.Table]]:
        return {}

    async def probe(self) -> Watermark:
        return Watermark("w")


def test_ten_files_ask_the_plain_client_once_and_each_batch_names_the_step(tmp_path: Path) -> None:
    opener, session = Refusing(), Session(lambda url: url.encode())
    http = client(cast("Any", opener), session=session)
    collection = Listed(http, [f"https://files.test/get?n={n}" for n in range(10)])

    async def go() -> list[Snapshot]:
        raw = store(tmp_path)
        assert (await land_collection(collection, raw, batch_bytes=100)).fetched == 10
        return await raw.chain("xx_test_files")

    chain = asyncio.run(go())
    assert len(chain) > 1 and all(s.answered_by == ("browser",) for s in chain)
    assert len(opener.asked) == 1 and len(session.asked) == 10
    other = client(cast("Any", opener), session=session)  # the run makes a client for each source
    assert other.get("https://files.test/get", {"n": 11}).body == b"https://files.test/get?n=11"
    assert len(opener.asked) == 1


def test_a_refusal_in_the_browser_is_the_ladders_refusal() -> None:
    def refuse(url: str) -> bytes:
        raise RefusedError("HTTP 403 in the browser")

    http = client(cast("Any", Refusing()), session=Session(refuse))
    with pytest.raises(RefusedError, match=r"plain: HTTP 403.*browser: HTTP 403"):
        http.get("https://files.test/a")


def test_the_current_pipelines_browser_is_asked_as_before() -> None:
    asked: list[str] = []

    class Old:
        def fetch(self, url: str, *, max_bytes: int) -> bytes:
            asked.append(url)
            return b"file"

    opener = Refusing()
    http = client(cast("Any", opener), browser=Old())
    for _ in range(2):
        reply = http.get("https://files.test/a", {"page": 1})
        assert reply.body == b"file" and reply.headers["x-minetl-rung"] == "browser"
    assert asked == ["https://files.test/a"] * 2, "no query, as today"
    assert len(opener.asked) == 2


def test_probe_has_no_browser_session(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[Any] = []

    def forbidden() -> Any:
        raise AssertionError("probe made a browser session")

    def compared(urls: Any, http: Any, *a: Any, **kw: Any) -> list[Any]:
        seen.append(http)
        return []

    def probed(url: str, http: Any, work: Path) -> Any:
        seen.append(http)
        raise RefusedError("enough")

    monkeypatch.setattr(commands, "_session", forbidden)
    monkeypatch.setattr(commands, "compare_urls", compared)
    monkeypatch.setattr(commands, "probe_url", probed)
    for args in (["--compare", "https://a.test/"], ["https://a.test/"]):
        CliRunner().invoke(commands.app, ["probe", *args, "--catalog", str(REPO / "catalog"), "--work", str(tmp_path)])
    assert [http._session for http in seen] == [None, None]  # pyright: ignore[reportPrivateUsage]


def test_a_machine_without_the_browser_refuses_and_says_why(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("PATH", str(tmp_path))  # no node
    with SessionBrowser(SCRIPT) as session:
        for _ in range(2):
            with pytest.raises(RefusedError, match="the browser step is not available"):
                session.fetch("https://files.test/a", max_bytes=9)


# -- the real script against a server on this machine ------------------------------------------------------------------

SECRET = "s3cretvalue0123456789"
LATIN = "name;état\nMine;fermée\n".encode("latin-1") + bytes(range(256))
LARGE = json.dumps({"rows": ["é" * 100] * 120_000}, ensure_ascii=False).encode()


class Publisher(BaseHTTPRequestHandler):
    """A host whose check is a page of script: it sets a cookie and loads the address again."""

    seen: ClassVar[list[tuple[str, str, str]]] = []  # path, User-Agent, Cookie

    def log_message(self, format: str, *args: Any) -> None:
        pass

    def send(self, status: int, body: bytes, kind: str, **headers: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        for name, value in headers.items():
            self.send_header(name.replace("_", "-"), value)
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        cookie = self.headers.get("Cookie") or ""
        self.seen.append((self.path, self.headers.get("User-Agent") or "", cookie))
        path = urllib.parse.urlsplit(self.path).path
        if path == "/shut":
            return self.send(403, b"<html><body>no</body></html>", "text/html")
        if SECRET not in cookie:
            check = f"<!doctype html><script>document.cookie='pass={SECRET}; path=/';location.reload()</script>"
            return self.send(403, check.encode(), "text/html")
        if path.startswith("/download/"):
            body = LATIN + path.encode()
            return self.send(200, body, "application/zip", Content_Disposition="attachment; filename=a.zip")
        if path == "/query":
            return self.send(200, json.dumps({"asked": self.path}).encode(), "application/json")
        if path == "/large":
            return self.send(200, LARGE, "application/json")
        if path == "/csv":
            return self.send(200, LATIN, "text/csv")
        if path == "/gone":
            return self.send(404, b"gone", "text/plain")
        if path == "/down":
            return self.send(503, b"{}", "application/json")
        return self.send(200, b"<!doctype html><title>A page</title><p>about the data", "text/html")


@contextmanager
def serving(handler: type[BaseHTTPRequestHandler] = Publisher) -> Generator[str]:
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}"
    finally:
        server.shutdown()
        server.server_close()


@pytest.fixture(scope="module")
def can_browse() -> None:
    look = (
        "require('playwright-core').chromium.launch({headless: true, channel: 'chrome'})"
        ".then((b) => b.close()).catch(() => process.exit(1))"
    )
    try:
        done = subprocess.run(["node", "-e", look], capture_output=True, timeout=60, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        pytest.skip(f"no node: {type(exc).__name__}")
    if done.returncode:
        pytest.skip("node cannot start Chrome with playwright-core (NODE_PATH)")


@pytest.mark.usefixtures("can_browse")
def test_one_session_runs_a_hosts_check_once_and_keeps_its_cookie(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    Publisher.seen = []
    with serving() as host, SessionBrowser(SCRIPT, settle_s=5) as session:
        http = client(cast("Any", Refusing()), session=session)
        urls = [f"{host}/download/{n}" for n in range(9)] + [f"{host}/query?where=1%3D1&n=9"]
        raw = store(tmp_path)

        async def go() -> tuple[list[bytes], list[Snapshot]]:
            assert (await land_collection(Listed(http, urls), raw, log=print)).fetched == 10
            units = await raw.units("xx_test_files")
            ids = [unit_id("xx_test_files", "files", "id", str(n)) for n in range(10)]
            stored = [await raw.open("xx_test_files", units[i]) for i in ids]
            return stored, await raw.chain("xx_test_files")

        bodies, chain = asyncio.run(go())
        assert bodies[:9] == [LATIN + f"/download/{n}".encode() for n in range(9)], "a download, byte for byte"
        assert json.loads(bodies[9]) == {"asked": "/query?where=1%3D1&n=9"}, "a body Chrome displays, with its query"
        challenged = [path for path, agent, cookie in Publisher.seen if "Chrome" in agent and SECRET not in cookie]
        assert challenged == ["/download/0"], "the check ran once for ten downloads"
        assert all("HeadlessChrome" in agent for _, agent, _ in Publisher.seen), "the browser says what it is"
        assert hashlib.sha256(http.get(f"{host}/large").body).digest() == hashlib.sha256(LARGE).digest()
        assert http.get(f"{host}/csv").body == LATIN
        assert chain[0].answered_by == ("browser",)
        process = session._process  # pyright: ignore[reportPrivateUsage]
        folder = session._folder  # pyright: ignore[reportPrivateUsage]
        assert process is not None and folder is not None and not list(Path(folder.name).iterdir())

    assert process.poll() == 0 and not Path(folder.name).exists(), "nothing is left when the run ends"
    kept = [p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()]
    said = "".join(capsys.readouterr())
    assert kept and SECRET not in said and SECRET not in json.dumps([s.to_json() for s in chain])
    assert not any(SECRET.encode() in body for body in kept)


@pytest.mark.usefixtures("can_browse")
def test_what_the_browser_is_shown_instead_of_a_file_is_never_data(tmp_path: Path) -> None:
    with serving() as host, SessionBrowser(SCRIPT, settle_s=3) as session:

        def fetch(path: str, cap: int = 10**6, to: Path | None = None) -> bytes:
            return session.fetch(f"{host}{path}", max_bytes=cap, to=to)

        with pytest.raises(RefusedError, match="HTTP 403"):
            fetch("/shut")
        with pytest.raises(RefusedError, match="a web page, not a file"):
            fetch("/about")
        with pytest.raises(UpstreamError) as gone:
            fetch("/gone")
        with pytest.raises(TransientError, match="HTTP 503"):
            fetch("/down")
        for path in ("/large", "/download/big"):
            with pytest.raises(UpstreamError) as large:
                fetch(path, cap=100)
            assert large.value.status == 413
        assert gone.value.status == 404 and not session.answers("elsewhere.test")
        assert fetch("/download/x", to=tmp_path / "x") == b"" and (tmp_path / "x").read_bytes().startswith(LATIN)


class Stalled(BaseHTTPRequestHandler):
    """A host that says nothing until `release` is set, and a file then."""

    asked: ClassVar[threading.Event]
    release: ClassVar[threading.Event]

    def log_message(self, format: str, *args: Any) -> None:
        pass

    def do_GET(self) -> None:
        self.asked.set()
        self.release.wait(60)
        self.send_response(200)
        self.send_header("Content-Type", "text/csv")
        self.send_header("Content-Length", str(len(LATIN)))
        self.end_headers()
        self.wfile.write(LATIN)


class Quick(Stalled):
    """A host that answers at once."""

    asked = threading.Event()
    release = threading.Event()
    release.set()


def stalled() -> type[Stalled]:
    return type("Held", (Stalled,), {"asked": threading.Event(), "release": threading.Event()})


@pytest.mark.usefixtures("can_browse")
def test_hosts_do_not_wait_for_one_another_in_one_session() -> None:
    held = stalled()
    with serving(held) as slow, serving(Quick) as quick, SessionBrowser(SCRIPT, settle_s=5) as session:

        def fetch(host: str) -> bytes:
            return session.fetch(f"{host}/a", max_bytes=10**6)

        with ThreadPoolExecutor(2) as pool:
            try:
                first = pool.submit(fetch, slow)
                assert held.asked.wait(30)
                assert pool.submit(fetch, quick).result(timeout=30) == LATIN
                assert not first.done(), "the first host has not answered yet"
            finally:
                held.release.set()
            assert first.result(timeout=30) == LATIN


def processes_under(pid: int) -> set[int]:
    """Every process started by `pid`, and by those."""
    listed = subprocess.run(["ps", "-A", "-o", "pid=,ppid="], capture_output=True, text=True, check=True).stdout
    parents = {int(a): int(b) for a, b in (line.split() for line in listed.splitlines())}
    found: set[int] = set()
    new = {pid}
    while new:
        new = {child for child, parent in parents.items() if parent in new} - found
        found |= new
    return found


def alive(pids: set[int]) -> set[int]:
    listed = subprocess.run(["ps", "-A", "-o", "pid=,stat="], capture_output=True, text=True, check=True).stdout
    return pids & {int(pid) for pid, stat in (line.split()[:2] for line in listed.splitlines()) if "Z" not in stat}


A_COMMAND = """
import sys
from pathlib import Path
from minetl.services.browser import SessionBrowser
with SessionBrowser(Path(sys.argv[1])) as session:
    session.fetch(sys.argv[2], max_bytes=9)
"""


@pytest.mark.usefixtures("can_browse")
def test_a_killed_command_leaves_no_browser() -> None:
    held = stalled()
    with serving(held) as host:
        env = {**os.environ, "PYTHONPATH": str(REPO / "src")}
        command = subprocess.Popen([sys.executable, "-c", A_COMMAND, str(SCRIPT), f"{host}/a"], env=env)
        try:
            assert held.asked.wait(60), "the browser is waiting for the host"
            started = processes_under(command.pid)
            assert len(started) > 1, "node and its browser"
            command.kill()
            command.wait(timeout=30)
            until = time.monotonic() + 15
            while (left := alive(started)) and time.monotonic() < until:
                time.sleep(0.2)
            assert not left, f"{len(left)} of {len(started)} processes are still there"
        finally:
            command.kill()
            held.release.set()
