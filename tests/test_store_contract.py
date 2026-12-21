"""Contract tests for the storage port (SPEC section 8), run on every backend we ship.

Backends: `memory://` and a temporary `file://`. No network backend is tested; add one by
adding a fixture param that yields a base URL.
"""

from __future__ import annotations

import hashlib
import io
import itertools
import uuid

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from ama import store as store_mod
from ama.store import FsspecStore, ObjectInfo, ReadOnlyError

PUBLIC = "https://data.example.test"


def sha(data: bytes) -> str:
    return "sha256:" + hashlib.sha256(data).hexdigest()


def parquet_bytes(n: int = 5) -> bytes:
    buf = io.BytesIO()
    pq.write_table(pa.table({"id": list(range(n)), "name": [f"site-{i}" for i in range(n)]}), buf)
    return buf.getvalue()


@pytest.fixture(params=["memory", "file"])
def make_base(request, tmp_path):
    """Returns a function that makes a fresh, empty base URL for this backend."""
    counter = itertools.count()
    created = []

    def make() -> str:
        if request.param == "memory":
            base = f"memory://ama-test-{uuid.uuid4().hex}"
        else:
            d = tmp_path / f"base{next(counter)}"
            d.mkdir()
            base = d.as_uri()
        created.append(base)
        return base

    yield make
    import fsspec

    for base in created:
        fs, root = fsspec.core.url_to_fs(base)
        if fs.exists(root):
            fs.rm(root, recursive=True)


def make_store(base: str, layers: dict | None = None) -> FsspecStore:
    return FsspecStore({"default": {"base": base, "public": PUBLIC}, "layers": layers or {}})


@pytest.fixture
def store(make_base) -> FsspecStore:
    return make_store(make_base())


# 1
def test_write_then_read_identical_bytes(store):
    data = bytes(range(256)) * 3
    info = store.write("ama://gold/sites/XX/a.bin", data)
    assert isinstance(info, ObjectInfo)
    assert (info.uri, info.size, info.etag) == ("ama://gold/sites/XX/a.bin", len(data), sha(data))
    assert store.read("ama://gold/sites/XX/a.bin") == data


# 2
def test_exists_false_then_true(store):
    uri = "ama://silver/s/bucket-00.parquet"
    assert store.exists(uri) is False
    store.write(uri, b"x")
    assert store.exists(uri) is True
    assert store.exists("ama://silver/s") is False  # a directory is not an object


# 3
def test_list_exact_keys_sorted_no_directories(store):
    keys = ["s/b/two.parquet", "s/a/one.parquet", "s/a/zz.parquet", "other/x.parquet", "s/top.json"]
    for k in keys:
        store.write(f"ama://silver/{k}", k.encode())
    listed = list(store.list("ama://silver/s/"))
    expected = sorted(f"ama://silver/{k}" for k in keys if k.startswith("s/"))
    assert [o.uri for o in listed] == expected
    assert all(
        isinstance(o, ObjectInfo) and o.etag == sha(o.uri.removeprefix("ama://silver/").encode()) for o in listed
    )
    assert [o.uri for o in store.list("ama://silver/s/a/")] == [
        "ama://silver/s/a/one.parquet",
        "ama://silver/s/a/zz.parquet",
    ]
    assert [o.uri for o in store.list("ama://silver/s/a/o")] == ["ama://silver/s/a/one.parquet"]  # string prefix
    assert len(list(store.list("ama://silver/"))) == len(keys)
    assert list(store.list("ama://silver/nothing/")) == []
    assert list(store.list("ama://bronze/")) == []


# 4
def test_read_range_parquet_magic_and_bounds(store):
    data = parquet_bytes()
    uri = "ama://gold/p.parquet"
    store.write(uri, data)
    assert store.read_range(uri, 0, 4) == b"PAR1"
    assert store.read_range(uri, len(data) - 4, len(data)) == b"PAR1"
    assert store.read_range(uri, 2, 2) == b""
    for bad in [(0, len(data) + 1), (-1, 4), (5, 4), (len(data) + 1, len(data) + 2)]:
        with pytest.raises(ValueError):
            store.read_range(uri, *bad)


# 5
def test_etag_is_sha256_changes_on_overwrite_stable_on_rewrite(store):
    uri = "ama://gold/e.bin"
    store.write(uri, b"one")
    assert store.etag(uri) == sha(b"one")
    store.write(uri, b"two")
    assert store.etag(uri) == sha(b"two") != sha(b"one")
    first = store.write(uri, b"two")
    assert first.etag == store.etag(uri) == sha(b"two")


# 6
def test_if_absent_raises_on_existing(store):
    uri = "ama://gold/once.bin"
    store.write(uri, b"first", if_absent=True)
    with pytest.raises(FileExistsError):
        store.write(uri, b"second", if_absent=True)
    assert store.read(uri) == b"first"
    store.write(uri, b"third")  # plain write still overwrites
    assert store.read(uri) == b"third"


# 7
def test_missing_key_raises_file_not_found(store):
    uri = "ama://gold/missing.bin"
    with pytest.raises(FileNotFoundError):
        store.read(uri)
    with pytest.raises(FileNotFoundError):
        store.read_range(uri, 0, 1)
    with pytest.raises(FileNotFoundError):
        store.etag(uri)


# 8
def test_parquet_round_trip_through_resolve_and_pyarrow(store):
    table = pa.table({"id": [1, 2, 3], "name": ["a", "b", "c"]})
    buf = io.BytesIO()
    pq.write_table(table, buf)
    store.write("ama://silver/src/bucket-00.parquet", buf.getvalue())
    fs, path = store.resolve("ama://silver/src/bucket-00.parquet")
    assert pq.read_table(path, filesystem=fs).equals(table)
    # and writing through the filesystem that resolve() returned is seen by the port
    out_fs, out_path = store.resolve("ama://silver/src/bucket-01.parquet")
    pq.write_table(table, out_path, filesystem=out_fs)
    assert store.exists("ama://silver/src/bucket-01.parquet")
    assert store.read_range("ama://silver/src/bucket-01.parquet", 0, 4) == b"PAR1"


# 9
def test_duckdb_read_parquet_through_registered_filesystem(store):
    store.write("ama://silver/src/bucket-00.parquet", parquet_bytes(7))
    fs, path = store.resolve("ama://silver/src/bucket-00.parquet")
    protocol = fs.protocol if isinstance(fs.protocol, str) else fs.protocol[0]
    con = duckdb.connect()
    con.register_filesystem(fs)
    rows = con.execute(f"SELECT count(*), max(id) FROM read_parquet('{protocol}://{path}')").fetchall()
    assert rows == [(7, 6)]


# 10 (the worked example: move a layer by configuration only)
def test_same_uri_resolves_after_layer_base_is_swapped(make_base):
    base_a, base_b = make_base(), make_base()
    uri = "ama://gold/sites/XX/XX-A.parquet"
    data = parquet_bytes(3)
    before = make_store(base_a)
    before.write(uri, data)

    # Configuration only: the gold layer now lives somewhere else.
    cfg_after = {"default": {"base": base_a, "public": PUBLIC}, "layers": {"gold": {"base": base_b}}}
    after = FsspecStore(cfg_after)
    assert after.exists(uri) is False  # nothing copied yet
    fs_a, path_a = before.resolve(uri)
    fs_b, path_b = after.resolve(uri)
    assert (type(fs_a), path_a) != (type(fs_b), path_b) or fs_a is not fs_b
    after.write(uri, before.read(uri))  # the move is a copy through the port

    assert after.read(uri) == data
    assert pq.read_table(path_b, filesystem=fs_b).num_rows == 3
    assert after.etag(uri) == before.etag(uri)
    assert [o.uri for o in after.list("ama://gold/")] == [uri]
    # Other layers still follow the default base
    other = "ama://silver/s/b.parquet"
    after.write(other, b"x")
    assert before.exists(other) and before.read(other) == b"x"
    assert after.resolve(other)[1] == before.resolve(other)[1]


# 11
def test_public_url_follows_configured_public_base(make_base):
    s = make_store(
        make_base(),
        layers={
            "bronze": {"base": make_base(), "public": "https://bronze.example.test/b"},
            "private": {"base": make_base(), "public": None},
        },
    )
    assert s.public_url("ama://gold/sites/XX/a.parquet") == f"{PUBLIC}/gold/sites/XX/a.parquet"
    assert s.public_url("ama://bronze/s/bucket-00.parquet") == "https://bronze.example.test/b/s/bucket-00.parquet"
    assert s.public_url("ama://private/x") is None
    relative = FsspecStore({"default": {"base": make_base(), "public": "data"}})
    assert relative.public_url("ama://gold/index.json") == "data/gold/index.json"
    assert FsspecStore({"default": {"base": make_base()}}).public_url("ama://gold/index.json") is None


# 12
def test_read_only_backend_raises_typed_error_on_write(make_base):
    base = make_base()
    rw = make_store(base)
    rw.write("ama://gold/r.bin", b"data")
    ro = make_store(base, layers={"gold": {"base": f"{base}/gold", "readonly": True}})
    assert ro.read("ama://gold/r.bin") == b"data"  # reads still work
    with pytest.raises(ReadOnlyError):
        ro.write("ama://gold/new.bin", b"x")
    with pytest.raises(ReadOnlyError):
        ro.delete("ama://gold/r.bin")
    assert issubclass(ReadOnlyError, PermissionError)
    assert rw.exists("ama://gold/new.bin") is False and rw.read("ama://gold/r.bin") == b"data"


def test_http_base_is_read_only_without_touching_network():
    http = FsspecStore({"default": {"base": "https://data.example.invalid"}})
    # The write check happens before any filesystem is built, so no request is made.
    with pytest.raises(ReadOnlyError):
        http.write("ama://gold/x.bin", b"x")


# ---- configuration and URIs (not numbered in the spec) ------------------------------


def test_uri_validation(store):
    for bad in ["gold/x", "http://x/y", "ama://", "ama:///x", "ama://gold/../x", "ama://gold//x"]:
        with pytest.raises(ValueError):
            store.read(bad)


def test_env_expansion_and_repo_default(tmp_path):
    cfg = {"default": {"base": "file://${REPO}/data", "public": "${PUB}"}}
    s = FsspecStore(cfg, env={"REPO": str(tmp_path), "PUB": "https://p.example.test"})
    s.write("ama://gold/a.txt", b"hi")
    assert (tmp_path / "data" / "gold" / "a.txt").read_bytes() == b"hi"
    assert s.public_url("ama://gold/a.txt") == "https://p.example.test/gold/a.txt"
    # REPO falls back to the repository root when not in the environment
    assert store_mod.expand("${REPO}/x", env={}) == f"{store_mod.config.ROOT}/x"
    # any other missing variable is an error, and only when its layer is used
    lazy = FsspecStore(
        {
            "default": {"base": f"file://{tmp_path}/d"},
            "layers": {"r2": {"base": "s3://b", "options": {"endpoint_url": "https://${NOPE}.example"}}},
        },
        env={},
    )
    lazy.write("ama://gold/ok.txt", b"ok")
    with pytest.raises(KeyError, match="NOPE"):
        lazy.exists("ama://r2/x")


def test_committed_storage_yaml_maps_layers_into_data_dir():
    s = store_mod.open_store()
    fs, path = s.resolve("ama://gold/index.json")
    assert path == str(store_mod.config.DATA / "gold" / "index.json")
    assert s.public_url("ama://gold/index.json") == "data/gold/index.json"
    assert s.exists("ama://gold/index.json")
