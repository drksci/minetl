"""The mirror's failure modes, offline: a scripted transport stands in for the upstream servers (no network).

Covers: retries with backoff and Retry-After; 304; a JSON body cut short; page halving on 504 / ArcGIS 500 that
resumes at the same offset; resuming from pages kept by an earlier attempt; per-source isolation with last good data
kept and reported; count and shrink refusals; atomic raw; PROJ data whatever the environment says; staged sources
made self-sufficient from a (mocked) evidence bucket, or kept at last good without a token."""
from __future__ import annotations

import email.utils
import io
import json
import os
import pathlib
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import zipfile

import pytest

from ama import config, fetch
from ama.acquire import client as client_mod
from ama.acquire import staged as staged_mod
from ama.acquire.client import Client, FetchError

ROOT = pathlib.Path(__file__).resolve().parents[1]


# --------------------------------------------------------------------------------------------------
# a scripted transport


class _Resp:
    def __init__(self, status: int, body: bytes, headers: dict | None = None):
        self.status, self._body, self.headers = status, body, dict(headers or {})

    def read(self):
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def http_error(url, code, headers=None):
    return urllib.error.HTTPError(url, code, f"status {code}", headers or {}, io.BytesIO(b""))


class Transport:
    """`handler(url, query, headers) -> _Resp | Exception`; every request is recorded."""

    def __init__(self, handler):
        self.handler, self.calls = handler, []

    def __call__(self, req, timeout):
        url = req.full_url
        q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query))
        hdrs = {k.lower(): v for k, v in req.header_items()}
        self.calls.append((url, q, hdrs))
        out = self.handler(url, q, hdrs)
        if isinstance(out, BaseException):
            raise out
        return out


def make_client(transport, sleeps=None, **kw):
    return Client(opener=transport, sleep=(sleeps.append if sleeps is not None else (lambda s: None)),
                  pause=0, rand=lambda: 0.0, log=lambda m: None, **kw)


def js(obj, status=200, headers=None):
    return _Resp(status, json.dumps(obj).encode(), headers)


# --------------------------------------------------------------------------------------------------
# the client


def test_client_retries_transient_status_with_backoff_and_honours_retry_after():
    n = {"i": 0}

    def h(url, q, hd):
        n["i"] += 1
        if n["i"] == 1:
            return http_error(url, 503, {"Retry-After": "30"})
        if n["i"] == 2:
            return urllib.error.URLError(ConnectionResetError(54, "Connection reset by peer"))
        return js({"ok": True})

    sleeps = []
    c = make_client(Transport(h), sleeps, backoff=2.0)
    assert c.get_json("http://x/a") == {"ok": True}
    assert sleeps[0] == 30.0           # Retry-After is longer than the backoff, so it wins
    assert 2.0 <= sleeps[1] <= 4.0     # attempt 1: base 4 s, half fixed, half jitter
    assert c.stats["x"]["retries"] == 2 and c.stats["x"]["requests"] == 3


def test_retry_after_as_an_http_date_and_capped():
    now = time.time()
    when = email.utils.formatdate(now + 90, usegmt=True)
    assert 85 <= client_mod.retry_after_seconds(when, now=now) <= 91
    assert client_mod.retry_after_seconds("garbage") is None
    c = make_client(Transport(lambda *a: None), retry_after_cap=60)
    assert c.delay(0, retry_after=3600) == 60


def test_client_does_not_retry_a_404_and_marks_it_not_transient():
    t = Transport(lambda url, q, h: http_error(url, 404))
    with pytest.raises(FetchError) as e:
        make_client(t).get("http://x/missing")
    assert e.value.status == 404 and not e.value.transient and len(t.calls) == 1


def test_client_gives_up_after_its_retries_with_a_transient_error():
    t = Transport(lambda url, q, h: http_error(url, 504))
    with pytest.raises(FetchError) as e:
        make_client(t, retries=2).get("http://x/slow")
    assert e.value.transient and e.value.status == 504 and e.value.reason == "timeout" and len(t.calls) == 3


def test_client_sends_validators_and_returns_304():
    t = Transport(lambda url, q, h: http_error(url, 304) if h.get("if-none-match") == '"v1"' else _Resp(200, b"x"))
    c = make_client(t)
    r = c.get("http://x/f.zip", validators={"etag": '"v1"', "last_modified": "Sun, 20 Dec 2026 09:25:21 GMT"})
    assert r.status == 304 and t.calls[0][2]["if-modified-since"].startswith("Sun")
    assert c.stats["x"]["not_modified"] == 1


def test_a_json_body_cut_short_is_retried():
    bodies = [_Resp(200, b'{"features": [1, 2'), js({"features": []})]
    t = Transport(lambda *a: bodies.pop(0))
    assert make_client(t).get_json("http://x/q") == {"features": []}


def test_one_request_at_a_time_and_a_pause_per_host():
    clock = {"t": 0.0}
    sleeps = []

    def sleep(s):
        sleeps.append(s)
        clock["t"] += s

    c = Client(opener=Transport(lambda *a: js({})), sleep=sleep, clock=lambda: clock["t"], pause=0.5, log=lambda m: None)
    c.get("http://a/1")
    c.get("http://a/2")
    c.get("http://b/1")  # another host: no wait
    assert sleeps == [0.5]


# --------------------------------------------------------------------------------------------------
# an isolated catalogue and data directory


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "ROOT", tmp_path)
    monkeypatch.setattr(config, "RAW", tmp_path / "raw")
    monkeypatch.setattr(config, "DATA", tmp_path / "data")
    monkeypatch.setattr(config, "MANIFESTS", tmp_path / "data" / "manifests")
    cat: dict[str, dict] = {}
    monkeypatch.setattr(config, "all_sources", lambda: cat)
    monkeypatch.delenv("AMA_RUN_SUMMARY", raising=False)

    class Env:
        root, sources = tmp_path, cat

        def use(self, handler, **kw):
            t = Transport(handler)
            monkeypatch.setattr(fetch, "CLIENT", make_client(t, **kw))
            return t

        def silver(self, sid):
            d = tmp_path / "data" / "silver" / sid
            d.mkdir(parents=True, exist_ok=True)
            (d / "bucket-00.parquet").write_bytes(b"last good")

    return Env()


def wfs_src(**kw):
    return {"country": "XX", "kind": "wfs", "url": "http://wfs.test/ows", "type_name": "ns:T", "native_id": "code",
            "page_size": 4, "buckets": 2, **kw}


def wfs_handler(n_rows, fail=None):
    """A GeoServer-like WFS with n_rows rows; `fail(q) -> Exception | None` injects failures."""
    rows = [{"type": "Feature", "geometry": {"type": "Point", "coordinates": [140.0 + i / 100, -20.0]},
             "properties": {"code": i, "name": f"site {i}"}} for i in range(1, n_rows + 1)]

    def h(url, q, hd):
        if fail and (e := fail(q)):
            return e
        start, count = int(q.get("startIndex", 0)), int(q["count"])
        return js({"type": "FeatureCollection", "numberMatched": n_rows, "features": rows[start:start + count]})

    return h


def test_wfs_halves_the_page_on_504_and_carries_on_from_the_same_offset(env):
    env.sources["xx_nat_t"] = wfs_src(page_size=8)

    def fail(q):  # the server times out on any page bigger than 4 rows
        if "sortBy" in q and int(q["count"]) > 4:
            return http_error("u", 504)

    t = env.use(wfs_handler(18, fail))
    s = fetch.run(["xx_nat_t"], summary_path=env.root / "run.json", retry_pass=False)
    o = s["sources"]["xx_nat_t"]
    assert o["status"] == "ok" and o["rows"] == 18
    pages = [(int(q["startIndex"]), int(q["count"])) for _, q, _ in t.calls if "sortBy" in q]
    assert pages[0] == (0, 8) and (0, 4) in pages  # halved, same offset
    assert [p for p in pages if p[1] == 4][0][0] == 0
    assert sorted({p[0] for p in pages}) == [0, 4, 8, 12, 16]
    assert any("page size 8 -> 4" in n for n in o["notes"])
    assert json.loads((env.root / "run.json").read_text())["sources"]["xx_nat_t"]["rows"] == 18


def test_wfs_does_not_stop_early_when_the_server_caps_below_the_page_size(env):
    env.sources["xx_nat_t"] = wfs_src(page_size=10)
    base = wfs_handler(13)

    def capped(url, q, hd):
        if "sortBy" in q:
            q = {**q, "count": str(min(int(q["count"]), 5))}
        return base(url, q, hd)

    env.use(capped)
    s = fetch.run(["xx_nat_t"], summary_path=env.root / "run.json", retry_pass=False)
    assert s["sources"]["xx_nat_t"]["rows"] == 13


def test_arcgis_body_error_500_halves_the_page(env):
    rows = [{"attributes": {"id": i}, "geometry": {"x": 140.0, "y": -20.0}} for i in range(1, 11)]
    env.sources["xx_nat_a"] = {"country": "XX", "kind": "arcgis", "url": "http://ags.test/MapServer/1", "native_id": "id",
                               "page_size": 6, "buckets": 1}

    def h(url, q, hd):
        if q.get("returnCountOnly"):
            return js({"count": 10})
        off, n = int(q["resultOffset"]), int(q["resultRecordCount"])
        if n > 3:
            return js({"error": {"code": 500, "message": "Error performing query operation"}})
        page = rows[off:off + n]
        return js({"features": page, **({"exceededTransferLimit": True} if off + n < 10 else {})})

    env.use(h)
    s = fetch.run(["xx_nat_a"], summary_path=env.root / "run.json", retry_pass=False)
    assert s["sources"]["xx_nat_a"]["status"] == "ok" and s["sources"]["xx_nat_a"]["rows"] == 10


def test_an_arcgis_400_is_not_retried_and_fails_the_source(env):
    env.sources["xx_nat_a"] = {"country": "XX", "kind": "arcgis", "url": "http://ags.test/MapServer/1", "native_id": "id",
                               "page_size": 6, "buckets": 1}
    t = env.use(lambda url, q, h: js({"error": {"code": 400, "message": "Invalid field"}}))
    s = fetch.run(["xx_nat_a"], summary_path=env.root / "run.json")
    o = s["sources"]["xx_nat_a"]
    assert o["status"] == "failed-no-last-good" and o["error"]["reason"] == "upstream_error" and o["attempts"] == 1
    assert len(t.calls) == 1


def test_a_failed_attempt_keeps_its_pages_and_the_retry_resumes_without_refetching_them(env):
    env.sources["xx_nat_t"] = wfs_src(page_size=4)
    down = {"on": True}

    def fail(q):
        if down["on"] and "sortBy" in q and int(q["startIndex"]) >= 8:
            return urllib.error.URLError(ConnectionResetError(54, "Connection reset by peer"))

    t = env.use(wfs_handler(14, fail))
    sleeps = []

    def wait(s):
        sleeps.append(s)
        down["on"] = False  # the server recovers while the run waits before its retry pass

    s = fetch.run(["xx_nat_t"], summary_path=env.root / "run.json", retry_wait=5, sleep=wait)
    o = s["sources"]["xx_nat_t"]
    assert sleeps == [5] and o["status"] == "ok" and o["attempts"] == 2 and o["rows"] == 14
    assert o["resumed_rows"] == 8
    starts = [int(q["startIndex"]) for _, q, _ in t.calls if "sortBy" in q]
    assert starts.count(0) == 1 and starts.count(4) == 1  # pages 1 and 2 were asked for once only
    assert not (env.root / "raw" / "_partial" / "xx_nat_t").exists()  # cleared after success


def test_checkpoint_is_ignored_when_the_request_changed_or_it_is_old(env):
    cp = fetch.Checkpoint("s", "k1", ttl=100, now=lambda: 1000.0)
    cp.save([{"a": 1}], offset=1, size=4)
    assert fetch.Checkpoint("s", "k1", ttl=100, now=lambda: 1050.0).load()[1] == [{"a": 1}]
    assert fetch.Checkpoint("s", "k2", ttl=100, now=lambda: 1050.0).load() == (None, [])
    cp.save([{"a": 1}], offset=1, size=4)
    assert fetch.Checkpoint("s", "k1", ttl=100, now=lambda: 2000.0).load() == (None, [])


def test_one_source_failing_does_not_stop_the_others_and_keeps_its_last_good_data(env):
    env.sources["xx_nat_bad"] = wfs_src(url="http://down.test/ows")
    env.sources["xx_nat_good"] = wfs_src()
    good = wfs_handler(6)

    def h(url, q, hd):
        return http_error(url, 504) if "down.test" in url else good(url, q, hd)

    env.use(h, retries=1)
    # the bad source has last good data from an earlier run
    (env.root / "raw" / "xx_nat_bad").mkdir(parents=True)
    (env.root / "raw" / "xx_nat_bad" / "bucket-00.ndjson").write_text("old\n")
    env.silver("xx_nat_bad")
    old = {"source_id": "xx_nat_bad", "rows": 99, "content_sha256": "abc", "fetched_at": "2026-12-01T00:00:00Z", "schema": {}}
    (env.root / "data" / "manifests").mkdir(parents=True)
    (env.root / "data" / "manifests" / "xx_nat_bad.json").write_text(json.dumps(old))

    rc = fetch.main(["xx_nat_bad", "xx_nat_good", "--summary", str(env.root / "run.json"), "--retry-wait", "0"])
    s = json.loads((env.root / "run.json").read_text())
    assert rc == 3 and not s["ok"]
    assert s["sources"]["xx_nat_good"]["status"] == "ok" and s["sources"]["xx_nat_good"]["rows"] == 6
    bad = s["sources"]["xx_nat_bad"]
    assert bad["status"] == "failed-kept-last-good" and bad["attempts"] == 2
    assert bad["error"]["transient"] and bad["kept"]["rows"] == 99 and bad["kept"]["age_days"] > 0
    assert (env.root / "raw" / "xx_nat_bad" / "bucket-00.ndjson").read_text() == "old\n"  # raw untouched
    m = json.loads((env.root / "data" / "manifests" / "xx_nat_bad.json").read_text())
    assert m["content_sha256"] == "abc" and m["last_failure"]["kept_rows"] == 99
    assert s["counts"] == {"ok": 1, "unchanged": 0, "failed-kept-last-good": 1, "failed-no-last-good": 0}


def test_a_count_below_the_services_own_is_refused_and_raw_left_alone(env):
    env.sources["xx_nat_t"] = wfs_src()
    base = wfs_handler(10)

    def short(url, q, hd):  # the paged fetch silently loses the last page, the count says 10
        r = base(url, q, hd)
        if "sortBy" in q and int(q["startIndex"]) >= 8:
            return js({"numberMatched": 10, "features": []})
        return r

    env.use(short)
    s = fetch.run(["xx_nat_t"], summary_path=env.root / "run.json", retry_pass=False)
    o = s["sources"]["xx_nat_t"]
    assert o["status"] == "failed-no-last-good" and o["error"]["reason"] == "count_mismatch"
    assert not (env.root / "raw" / "xx_nat_t").exists()


def test_far_fewer_rows_than_last_time_is_refused_unless_allowed(env):
    env.sources["xx_nat_t"] = wfs_src()
    env.use(wfs_handler(5))
    env.silver("xx_nat_t")
    (env.root / "data" / "manifests").mkdir(parents=True)
    (env.root / "data" / "manifests" / "xx_nat_t.json").write_text(json.dumps(
        {"source_id": "xx_nat_t", "rows": 10, "fetched_rows": 10, "content_sha256": "old", "fetched_at": "2026-12-20T00:00:00Z"}))
    s = fetch.run(["xx_nat_t"], summary_path=env.root / "run.json", retry_pass=False)
    assert s["sources"]["xx_nat_t"]["status"] == "failed-kept-last-good"
    assert s["sources"]["xx_nat_t"]["error"]["reason"] == "shrink"
    s = fetch.run(["xx_nat_t"], summary_path=env.root / "run.json", retry_pass=False, allow_shrink={"xx_nat_t"})
    assert s["sources"]["xx_nat_t"]["status"] == "ok" and s["sources"]["xx_nat_t"]["rows"] == 5
    assert "last_failure" not in json.loads((env.root / "data" / "manifests" / "xx_nat_t.json").read_text())


def test_an_unchanged_source_rewrites_nothing(env):
    env.sources["xx_nat_t"] = wfs_src()
    env.use(wfs_handler(6))
    fetch.run(["xx_nat_t"], summary_path=env.root / "run.json")
    p = env.root / "data" / "manifests" / "xx_nat_t.json"
    before = p.read_text()
    s = fetch.run(["xx_nat_t"], summary_path=env.root / "run.json")
    assert s["sources"]["xx_nat_t"]["status"] == "unchanged" and s["ok"] and p.read_text() == before


def _zip(text: str) -> bytes:
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("d.csv", text.encode("utf-8-sig"))
    return b.getvalue()


def test_a_download_is_conditional_and_a_304_costs_one_request(env):
    env.sources["xx_nat_z"] = {"country": "XX", "kind": "csv_zip", "url": "http://files.test/d.zip", "member": "d.csv",
                               "coords": {"lon": "LON", "lat": "LAT"}, "native_id": "ID", "buckets": 1}
    body = _zip("ID,LON,LAT\n1,133.5,-23.5\n2,134,-24\n")

    def h(url, q, hd):
        if hd.get("if-none-match") == '"e1"':
            return http_error(url, 304)
        return _Resp(200, body, {"ETag": '"e1"', "Last-Modified": "Sun, 20 Dec 2026 09:25:21 GMT"})

    t = env.use(h)
    s = fetch.run(["xx_nat_z"], summary_path=env.root / "run.json")
    m = json.loads((env.root / "data" / "manifests" / "xx_nat_z.json").read_text())
    assert s["sources"]["xx_nat_z"]["status"] == "ok" and m["http_validators"]["etag"] == '"e1"'
    s = fetch.run(["xx_nat_z"], summary_path=env.root / "run.json")
    o = s["sources"]["xx_nat_z"]
    assert o["status"] == "unchanged" and not o["raw_written"] and o["requests"] == 1 and len(t.calls) == 2


def test_raw_is_swapped_whole(env, monkeypatch):
    env.sources["xx_nat_t"] = wfs_src()
    env.use(wfs_handler(6))
    fetch.run(["xx_nat_t"], summary_path=env.root / "run.json")
    raw = env.root / "raw" / "xx_nat_t"
    before = {p.name: p.read_bytes() for p in raw.iterdir()}

    def boom(*a, **k):
        raise OSError("disk full")

    monkeypatch.setattr(fetch, "_write_manifest", boom)
    env.use(wfs_handler(7))
    s = fetch.run(["xx_nat_t"], summary_path=env.root / "run.json", retry_pass=False)
    assert s["sources"]["xx_nat_t"]["status"].startswith("failed")
    assert sorted(p.name for p in raw.iterdir()) == sorted(before)
    assert not list((env.root / "raw").glob(".xx_nat_t.*"))


def test_an_unknown_source_is_reported_not_raised(env):
    s = fetch.run(["xx_nat_nope"], summary_path=env.root / "run.json")
    assert s["sources"]["xx_nat_nope"]["status"] == "failed-no-last-good" and s["sources"]["xx_nat_nope"]["error"]["reason"] == "config"


# --------------------------------------------------------------------------------------------------
# PROJ


def test_mga_conversion_ignores_a_proj_data_without_proj_db(tmp_path):
    """The runner's failure: PROJ_DATA / PROJ_LIB naming a directory with no proj.db. Run in a fresh interpreter so
    pyproj has not already settled on a data directory."""
    empty = tmp_path / "proj"
    empty.mkdir()
    code = ("from ama import fetch, zipfile_helper" if False else
            "import io, zipfile\nfrom ama import fetch\n"
            "b = io.BytesIO()\nz = zipfile.ZipFile(b, 'w'); z.writestr('d.csv', 'ID,E,N,Z\\n1,500000,7500000,53\\n'); z.close()\n"
            "src = {'member': 'd.csv', 'coords': {'easting': 'E', 'northing': 'N', 'zone': 'Z', 'epsg_base': 28300, 'to_epsg': 4283}}\n"
            "lon, lat = fetch.parse_csv_zip(b.getvalue(), src)[0]['geometry']\n"
            "assert abs(lon - 135.0) < 1e-6 and -23 < lat < -22, (lon, lat)\nprint('ok')\n")
    envv = {**os.environ, "PROJ_DATA": str(empty), "PROJ_LIB": str(empty)}
    r = subprocess.run([sys.executable, "-c", code], env=envv, capture_output=True, text=True, cwd=ROOT)
    assert r.returncode == 0 and r.stdout.strip() == "ok", r.stderr[-2000:]


def test_ensure_proj_data_searches_when_pyproj_has_no_data_of_its_own(monkeypatch, tmp_path):
    import pyproj.datadir as dd
    from pyproj.exceptions import DataDirError

    good = tmp_path / "share" / "proj"
    good.mkdir(parents=True)
    (good / "proj.db").write_bytes(b"")
    chosen = []

    def no_data():
        raise DataDirError("Valid PROJ data directory not found")

    monkeypatch.setattr(dd, "get_data_dir", no_data)
    monkeypatch.setattr(dd, "set_data_dir", chosen.append)
    monkeypatch.setenv("PROJ_DATA", os.pathsep.join([str(tmp_path / "nothing"), str(good)]))
    monkeypatch.delenv("PROJ_LIB", raising=False)
    assert fetch.ensure_proj_data() == str(good) and chosen == [str(good)]


# --------------------------------------------------------------------------------------------------
# staged sources in a fresh container


@pytest.fixture
def staged_env(env, monkeypatch):
    """A product `p` with one service table `7` (unit key u7) staged from one evidence object, and a source over it."""
    import pyarrow as pa

    from ama import transform
    man_dir = env.root / "data" / "manifests"
    (man_dir / "stage").mkdir(parents=True)
    (man_dir / "products").mkdir(parents=True)
    table = pa.table({"objectid": [1, 2, 3], "name": ["a", "b", "c"], "_lon": [140.0, 141.0, None], "_lat": [-20.0, -21.0, None]})
    part = transform.to_parquet(table)
    import hashlib
    sha = hashlib.sha256(part).hexdigest()
    (man_dir / "stage" / "p.json").write_text(json.dumps({"product": "p", "tables": {"7": {
        "dir": "7", "unit": "u7", "files": [{"name": "part-0000.parquet", "sha256": sha, "rows": 3}]}}}))
    (man_dir / "products" / "p.json").write_text(json.dumps({"product": "p", "adapter": "arcgis_service", "tables": {}, "originals": []}))

    from ama.stage import manifest_reader
    unit = manifest_reader.Unit(product="p", kind="service", key="u7", objects=("e" * 64,), table="7")
    monkeypatch.setattr(manifest_reader, "read", lambda ctx, p: {"product": p})
    monkeypatch.setattr(manifest_reader, "units", lambda m: [unit])
    env.sources["xx_nat_s"] = {"country": "XX", "kind": "staged", "product": "p", "tables": ["7"], "url": "http://ags.test/7",
                               "native_id": "objectid", "buckets": 1}
    calls = {"pull": [], "stage": []}

    def pull(paths):
        calls["pull"].append(list(paths))
        for p in paths:
            d = env.root / "evidence" / p
            d.parent.mkdir(parents=True, exist_ok=True)
            d.write_bytes(b"evidence")
        return len(paths)

    def stage_unit(ctx, u):
        calls["stage"].append(u.key)
        d = env.root / "stage" / "p" / "7"
        d.mkdir(parents=True, exist_ok=True)
        (d / "part-0000.parquet").write_bytes(part)

    real_ensure = staged_mod.ensure
    token = {"ok": True}
    monkeypatch.setattr(staged_mod, "ensure", lambda src, **kw: real_ensure(
        src, pull=pull, stage_unit=stage_unit, token=lambda: (token["ok"], "" if token["ok"] else "no Hugging Face token (set HF_TOKEN)"), **kw))
    from ama import store as store_mod
    monkeypatch.setattr(store_mod, "open_store", lambda *a, **k: store_mod.FsspecStore(
        {"layers": {"evidence": {"base": (env.root / "evidence").as_uri()}}}))
    return env, calls, token


def test_a_staged_source_pulls_only_the_evidence_it_needs_stages_it_and_mirrors(staged_env):
    env, calls, _ = staged_env
    s = fetch.run(["xx_nat_s"], summary_path=env.root / "run.json")
    o = s["sources"]["xx_nat_s"]
    assert o["status"] == "ok" and o["rows"] == 3, o
    assert calls["pull"] == [[f"p/7/{'e' * 64}.ndjson.zst"]] and calls["stage"] == ["u7"]
    m = json.loads((env.root / "data" / "manifests" / "xx_nat_s.json").read_text())
    assert m["input_sha256"] and m["positions"] == 2
    # the next run: inputs unchanged, nothing pulled, staged or read
    s = fetch.run(["xx_nat_s"], summary_path=env.root / "run.json")
    assert s["sources"]["xx_nat_s"]["status"] == "unchanged" and len(calls["pull"]) == 1 and len(calls["stage"]) == 1


def test_a_staged_source_without_a_token_keeps_its_last_good_data_and_says_why(staged_env):
    env, calls, token = staged_env
    token["ok"] = False
    env.silver("xx_nat_s")
    (env.root / "data" / "manifests" / "xx_nat_s.json").write_text(json.dumps(
        {"source_id": "xx_nat_s", "rows": 3, "content_sha256": "c", "fetched_at": "2026-12-14T00:00:00Z"}))
    s = fetch.run(["xx_nat_s"], summary_path=env.root / "run.json")
    o = s["sources"]["xx_nat_s"]
    assert o["status"] == "failed-kept-last-good" and o["error"]["reason"] == "no_token" and "HF_TOKEN" in o["error"]["message"]
    assert calls["pull"] == [] and o["attempts"] == 1  # not transient: no retry pass


def test_staged_tables_already_here_are_used_without_the_bucket(staged_env):
    env, calls, token = staged_env
    token["ok"] = False
    d = env.root / "stage" / "p" / "7"
    d.mkdir(parents=True)
    import pyarrow as pa

    from ama import transform
    (d / "part-0000.parquet").write_bytes(transform.to_parquet(pa.table({"objectid": [1], "_lon": [1.0], "_lat": [2.0]})))
    s = fetch.run(["xx_nat_s"], summary_path=env.root / "run.json")
    assert s["sources"]["xx_nat_s"]["status"] == "ok" and calls["pull"] == [] and calls["stage"] == []
