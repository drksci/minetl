"""The publisher port's two backends, and a rehearsal. Publishing itself is in `test_publish.py`."""

from __future__ import annotations

import hashlib
import tempfile
from pathlib import Path
from typing import Any

import httpx2
import pytest
from hub_fake import Add, Delete, Hub
from huggingface_hub import _commit_api  # pyright: ignore[reportPrivateUsage]
from huggingface_hub.errors import HfHubHTTPError
from huggingface_hub.utils import are_progress_bars_disabled, enable_progress_bars
from typer.testing import CliRunner

from minetl.contracts import ErrorClass
from minetl.core.errors import TransientError
from minetl.core.remote import RemoteFile, git_blob_id
from minetl.landing.check import classify
from minetl.runner import __main__ as cli
from minetl.runner import cycle, rehearse
from minetl.runner import publish as pub
from minetl.runner.fill import LOCK
from minetl.runner.hub import HubPublisher
from minetl.services.hf import client
from minetl.store import publisher as folder_module
from minetl.store.ports import Publisher, Stale
from minetl.store.publisher import FilePublisher
from rebuild.test_publish import OPEN, REPO, World
from rebuild.test_run import CATALOG
from rebuild.test_run import _run as run_the_pin  # pyright: ignore[reportPrivateUsage]


def test_a_file_and_its_bytes_have_the_blob_id_git_gives(tmp_path: Path) -> None:
    for name, data in (("known", b"hello\n"), ("large", bytes(range(256)) * 5000)):  # the large one takes many reads
        (tmp_path / name).write_bytes(data)
        assert git_blob_id(tmp_path / name) == git_blob_id(data)
    assert git_blob_id(b"hello\n") == "ce013625030ba8dba906f756967f9e9ca394464a"  # `git hash-object`


def _hashes(root: Path) -> dict[str, str]:
    """Every file under `root` but a run's empty lock, which the store's root holds."""
    return {
        p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in root.rglob("*")
        if p.is_file() and p != root / LOCK
    }


def _file(tmp: Path, name: str, data: bytes) -> Path:
    (tmp / name).write_bytes(data)
    return tmp / name


def _folder(tmp: Path) -> Publisher:
    return FilePublisher(tmp / "remote", "a/b")


def _hub(tmp: Path) -> Publisher:
    hub = Hub()
    return HubPublisher(hub, "a/b", add_op=Add, delete_op=Delete, filesystem=hub)


@pytest.mark.parametrize("make", [_folder, _hub])
def test_a_commit_with_a_stale_parent_raises_and_changes_nothing(tmp_path: Path, make: Any) -> None:
    repo: Publisher = make(tmp_path)
    repo.ensure()
    start = repo.head()
    first = repo.commit(start, {"x/one": _file(tmp_path, "one", b"1")}, [], "one")
    before = repo.tree()
    with pytest.raises(Stale):
        repo.commit(start, {"two": _file(tmp_path, "two", b"2")}, ["x/one"], "two")
    assert repo.head() == first and repo.tree() == before and repo.read("x/one") == b"1"
    with repo.open("x/one") as f:
        assert f.read() == b"1"
    with pytest.raises(FileNotFoundError):
        repo.read("two")


@pytest.mark.parametrize("status", [400, 401, 403, 404])
def test_only_a_moved_parent_is_stale(tmp_path: Path, status: int) -> None:
    class Refusing(Hub):
        def create_commit(self, *_: Any, **__: Any) -> Any:
            response = httpx2.Response(status, request=httpx2.Request("POST", "https://huggingface.co/api/fake"))
            raise HfHubHTTPError(f"{status}", response=response)

    repo = HubPublisher(Refusing(), "a/b", add_op=Add, delete_op=Delete)
    repo.ensure()
    with pytest.raises(HfHubHTTPError) as raised:
        repo.commit(repo.head(), {"one": _file(tmp_path, "one", b"1")}, [], "one")
    assert raised.value.response.status_code == status


def _no_clone(source: Path, target: Path) -> bool:
    return False


def _cloned(source: Path, target: Path) -> bool:
    """A clone as the publisher sees one, whatever this file system can do."""
    target.write_bytes(source.read_bytes())
    return True


def test_only_a_file_that_cannot_be_cloned_is_counted_before_it_is_copied(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    counted: list[int] = []
    repo = FilePublisher(tmp_path / "remote", before_copy=counted.append)
    monkeypatch.setattr(folder_module, "_reflink", _cloned)
    head = repo.commit(None, {"one": _file(tmp_path, "one", b"1")}, [], "one")
    assert counted == []
    monkeypatch.setattr(folder_module, "_reflink", _no_clone)
    repo.commit(head, {"two": _file(tmp_path, "two", b"22")}, [], "two")
    assert counted == [2] and repo.read("two") == b"22"


def test_the_folder_shares_no_bytes_with_the_store_and_a_cut_commit_shows_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = FilePublisher(tmp_path / "remote")
    source = _file(tmp_path, "one", b"first")
    head = repo.commit(None, {"one": source}, [], "one")
    source.write_bytes(b"written over")
    copy = repo.fetch("one", tmp_path / "out")
    copy.write_bytes(b"written through")
    assert repo.read("one") == b"first" and source.read_bytes() == b"written over"

    def cut(*_: object) -> None:
        raise KeyboardInterrupt

    with monkeypatch.context() as patch:
        patch.setattr(FilePublisher, "_replace", cut)
        with pytest.raises(KeyboardInterrupt):
            repo.commit(head, {"one": source}, [], "two")
    assert repo.head() == head and repo.read("one") == b"first"
    repo.commit(head, {}, [], "three")
    assert [p.name for p in (repo.folder / "objects").iterdir()] == [hashlib.sha256(b"first").hexdigest()]


def test_a_hub_that_lists_no_lfs_hash_is_compared_by_blob_id(tmp_path: Path) -> None:
    path = _file(tmp_path, "one", b"small")
    assert pub._same(path, RemoteFile("one", 5, git_blob_id(b"small"), None))  # pyright: ignore[reportPrivateUsage]
    assert not pub._same(path, RemoteFile("one", 5, git_blob_id(b"other"), None))  # pyright: ignore[reportPrivateUsage]


def test_a_client_built_for_the_hub_refuses_to_write_under_pytest(tmp_path: Path) -> None:
    repo = HubPublisher(client(None), "a/b")
    with pytest.raises(RuntimeError, match="may not write"):
        repo.ensure()
    with pytest.raises(RuntimeError, match="may not write"):
        repo.commit("0" * 40, {"one": _file(tmp_path, "one", b"1")}, [], "one")


def test_an_upload_draws_no_progress_bar_in_the_log() -> None:
    enable_progress_bars()
    client(None)
    assert are_progress_bars_disabled()


@pytest.fixture
def temp(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The system temporary directory, so that no test meets a rehearsal folder of this machine."""
    folder = tmp_path / "temp"
    folder.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(folder))
    monkeypatch.delenv("HF_TOKEN", raising=False)

    def no_hub(*_: object) -> None:
        raise AssertionError("a rehearsal makes no Hub client")

    monkeypatch.setattr(cli, "client", no_hub)
    return folder


def _rehearse(store: str, catalog: Path, *more: str) -> Any:
    work = Path(store.removeprefix("file://")).parent / "rehearsal-work"
    args = ["run", "--rehearse", "--store", store, "--catalog", str(catalog), "--work", str(work), *more]
    return CliRunner().invoke(cli.app, args)


def _rehearsals(temp: Path) -> list[Path]:
    return sorted(temp.glob("minetl-rehearsal-*"))


def test_a_rehearsal_reads_back_and_leaves_nothing_but_with_keep(tmp_path: Path, temp: Path) -> None:
    world = World(tmp_path)
    world.fetch(OPEN, b"small")
    before = _hashes(world.root)
    leftover, other = temp / "minetl-rehearsal-old", temp / "not-ours"
    for folder in (leftover, other):
        folder.mkdir()
    (leftover / rehearse.MARKER).touch()

    done = _rehearse(world.url, world.catalog)
    assert done.exit_code == 0, done.output
    assert "read back: sources=1 bad=0" in done.output and "rehearsal passed" in done.output
    assert _rehearsals(temp) == [] and other.is_dir()
    assert _hashes(world.root) == before  # nothing is cleared

    assert _rehearse(world.url, world.catalog, "--keep").exit_code == 0
    [kept] = _rehearsals(temp)
    assert FilePublisher(kept / REPO.rsplit("/", 1)[-1]).head()


def _unreadable(*_: object) -> pub.Check:
    return pub.Check()


def test_a_rehearsal_that_fails_or_would_pass_the_cap_leaves_nothing(
    tmp_path: Path, temp: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    world = World(tmp_path)
    world.fetch(OPEN, b"small")
    with monkeypatch.context() as patch:
        patch.setattr(cycle, "verify", _unreadable)  # what was read back is not what was sent
        failed = _rehearse(world.url, world.catalog)
    assert failed.exit_code == 1 and "failed to read back" in failed.output and _rehearsals(temp) == []
    monkeypatch.setattr(rehearse, "CAP_BYTES", 100)
    with monkeypatch.context() as patch:
        patch.setattr(folder_module, "_reflink", _cloned)
        assert _rehearse(world.url, world.catalog).exit_code == 0  # clones do not count
    monkeypatch.setattr(folder_module, "_reflink", _no_clone)
    full = _rehearse(world.url, world.catalog)
    assert full.exit_code == 1 and "the cap is 100" in full.output and _rehearsals(temp) == []
    with pytest.raises(KeyError), rehearse.rehearsal():
        raise KeyError
    assert _rehearsals(temp) == []


def test_replacing_a_table_in_a_rehearsal_leaves_the_store_as_it_was(tmp_path: Path, temp: Path) -> None:
    world = World(tmp_path)
    world.fetch(OPEN, b"small")
    with rehearse.rehearsal() as trial:
        repo = trial.publisher(REPO)
        pub.publish(world.url, world.catalog, repo, buffer_bytes=None)
        path = world.table(OPEN, 9)
        before = _hashes(world.root)
        assert pub.publish(world.url, world.catalog, repo, buffer_bytes=None).commits
        assert repo.read(path) == (world.root / path).read_bytes()
        assert _hashes(world.root) == before


def test_the_facets_are_rehearsed_and_read_back(tmp_path: Path, temp: Path) -> None:
    run_the_pin(tmp_path)
    before = _hashes(tmp_path / "store")
    done = _rehearse(f"file://{tmp_path / 'store'}", CATALOG)
    assert done.exit_code == 0, done.output
    assert "every file is as listed" in done.output and _rehearsals(temp) == []
    assert _hashes(tmp_path / "store") == before


@pytest.mark.parametrize(
    ("headers", "wait"),
    [({"retry-after": "90"}, 90.0), ({"ratelimit": '"api";r=0;t=55'}, 55.0), ({}, None)],
)
@pytest.mark.parametrize("call", ["commit", "head"])
def test_a_429_is_rate_limited_with_the_time_the_hub_gives(
    tmp_path: Path, headers: dict[str, str], wait: float | None, call: str
) -> None:
    class Limited(Hub):
        def _refuse(self) -> Any:
            request = httpx2.Request("POST", "https://huggingface.co/api/fake")
            raise HfHubHTTPError("429", response=httpx2.Response(429, request=request, headers=headers))

        def create_commit(self, *_: Any, **__: Any) -> Any:
            self._refuse()

        def dataset_info(self, *args: Any, **kw: Any) -> Any:
            return self._refuse() if call == "head" else super().dataset_info(*args, **kw)

    repo = HubPublisher(Limited(), "a/b", add_op=Add, delete_op=Delete)
    repo.ensure()
    with pytest.raises(pub.RateLimited) as raised:
        repo.commit(repo.head(), {"one": _file(tmp_path, "one", b"1")}, [], "one")
    assert (raised.value.status, raised.value.retry_after) == (429, wait)


@pytest.mark.parametrize("error", [httpx2.ConnectError, httpx2.ReadTimeout])
@pytest.mark.parametrize("call", ["ensure", "head", "tree", "read", "open", "fetch", "commit"])
def test_a_connection_to_the_hub_that_fails_is_transient(
    tmp_path: Path, error: type[httpx2.TransportError], call: str
) -> None:
    is_down = False

    class Down(Hub):
        def __getattribute__(self, name: str) -> Any:
            if is_down and not name.startswith("_"):
                raise error("no answer")
            return super().__getattribute__(name)

    hub = Down()
    repo = HubPublisher(hub, "a/b", add_op=Add, delete_op=Delete, filesystem=hub)
    repo.ensure()
    one = _file(tmp_path, "one", b"1")
    head = repo.commit(repo.head(), {"one": one}, [], "one")
    calls = {
        "ensure": repo.ensure,
        "head": repo.head,
        "tree": repo.tree,
        "read": lambda: repo.read("one"),
        "open": lambda: repo.open("one"),
        "fetch": lambda: repo.fetch("one", tmp_path / "got"),
        "commit": lambda: repo.commit(head, {"two": one}, [], "two"),
    }
    is_down = True
    with pytest.raises(TransientError) as raised:
        calls[call]()
    assert classify(raised.value) is ErrorClass.TRANSIENT


def test_a_server_error_to_a_commit_keeps_its_status_and_the_lines_after_the_first_describe(tmp_path: Path) -> None:
    said: list[tuple[str, str]] = []

    class Failing(Hub):
        def create_commit(self, *_: Any, commit_message: str, commit_description: str = "", **__: Any) -> Any:
            said.append((commit_message, commit_description))
            request = httpx2.Request("POST", "https://huggingface.co/api/fake")
            raise HfHubHTTPError("503", response=httpx2.Response(503, request=request))

    repo = HubPublisher(Failing(), "a/b", add_op=Add, delete_op=Delete)
    repo.ensure()
    with pytest.raises(TransientError) as raised:
        repo.commit(repo.head(), {"one": _file(tmp_path, "one", b"1")}, [], "2 sources\na\nb")
    assert raised.value.status == 503 and said == [("2 sources", "a\nb")]


def _answers(status: int, **headers: str) -> HfHubHTTPError:
    response = httpx2.Response(status, request=httpx2.Request("PUT", "https://storage.test/x"), headers=headers)
    return HfHubHTTPError(str(status), response=response)


@pytest.mark.parametrize("is_one", [True, False], ids=["one file", "two files"])
@pytest.mark.parametrize(
    "error",
    [_answers(503), _answers(403), _answers(429, **{"retry-after": "90"}), httpx2.ConnectError("no answer")],
    ids=["503", "403", "429", "no answer"],
)
def test_a_file_that_cannot_be_uploaded_is_the_hubs_fault(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, error: Exception, is_one: bool
) -> None:
    """`huggingface_hub`'s own uploader, with a transfer that fails: it raises a bare `RuntimeError`."""

    def transfer(**_: Any) -> None:
        raise error

    class Uploading(Hub):
        def create_commit(self, repo_id: str, operations: Any, **_: Any) -> Any:
            named = {str(n): op for n, op in enumerate(operations)}
            actions: list[dict[str, Any]] = [{"oid": oid, "actions": {"upload": {}}} for oid in named]
            _commit_api._upload_lfs_files(  # pyright: ignore[reportPrivateUsage]
                actions=actions, oid2addop=named, headers={}, num_threads=1
            )

    monkeypatch.setattr(_commit_api, "lfs_upload", transfer)
    repo = HubPublisher(Uploading(), "a/b", add_op=Add, delete_op=Delete)
    repo.ensure()
    files = {name: _file(tmp_path, name, b"1") for name in (("one",) if is_one else ("one", "two"))}
    with pytest.raises(TransientError) as raised:
        repo.commit(repo.head(), files, [], "files")
    assert pub.is_hub_away(raised.value) and not pub.is_one_sources_fault(raised.value)
    is_limited = isinstance(error, HfHubHTTPError) and error.response.status_code == 429
    assert isinstance(raised.value, pub.RateLimited) is is_limited
    if isinstance(raised.value, pub.RateLimited):
        assert raised.value.retry_after == 90


def test_a_file_that_cannot_be_read_here_is_not_the_hubs_fault(tmp_path: Path) -> None:
    class Uploading(Hub):
        def create_commit(self, *_: Any, **__: Any) -> Any:
            raise RuntimeError("Error while uploading") from FileNotFoundError("one")

    repo = HubPublisher(Uploading(), "a/b", add_op=Add, delete_op=Delete)
    repo.ensure()
    with pytest.raises(RuntimeError) as raised:
        repo.commit(repo.head(), {"one": _file(tmp_path, "one", b"1")}, [], "files")
    assert pub.is_one_sources_fault(raised.value)
