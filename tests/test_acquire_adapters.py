"""Adapters, the access ladder and the evidence store, against a local server (tests/acquire_server.py)."""

import hashlib
import json
import pathlib

import pytest

from acquire_server import ALT, GAP_IDS, GAPPY, PKG, POINTS, TABLE, Upstream
from ama.acquire import adapters, evidence
from ama.acquire.adapters import package, pinned
from ama.acquire.ladder import Budget, BudgetReached, Http, HttpError, Ladder
from ama.store import local_layer


@pytest.fixture(autouse=True)
def _no_proxy(monkeypatch):
    for k in ("NO_PROXY", "no_proxy"):
        monkeypatch.setenv(k, "127.0.0.1")


@pytest.fixture
def up():
    with Upstream() as u:
        yield u


def http(**kw) -> Http:
    return Http(pause=0, backoff=0, sleep=lambda s: None, **kw)


def rows_of(f) -> list[dict]:
    return list(f.rows)


# -- arcgis_service -------------------------------------------------------------


def test_arcgis_discovers_layers_and_tables_and_marks_groups(up):
    tables = {t.id: t for t in adapters.get("arcgis_service").discover(up.product("arcgis_service"), http())}
    assert set(tables) == {"0", "1", "2", "3"}
    assert tables["0"].kind == "group" and tables["0"].rows is None
    assert (tables["1"].rows, tables["2"].rows, tables["3"].rows) == (POINTS, GAPPY, TABLE)
    assert tables["3"].geometry is None and tables["1"].geometry == "esriGeometryPoint"
    assert tables["1"].key == "oid" and tables["1"].extra["crs"] == "EPSG:4283"
    assert tables["1"].modified == "2023-11-14T22:13:20Z"


def test_arcgis_pages_by_object_id_to_the_end_with_whole_geometry(up):
    a, p = adapters.get("arcgis_service"), up.product("arcgis_service", page_size=2)
    t = {t.id: t for t in a.discover(p, http())}["1"]
    rows = rows_of(a.fetch(p, t, http()))
    assert [r["attributes"]["oid"] for r in rows] == [1, 2, 3, 4, 5]
    assert rows[0]["geometry"] == {"x": 141.0, "y": -20.0}


def test_arcgis_geometry_gap_keeps_every_attribute_and_counts_the_gap(up):
    a, p = adapters.get("arcgis_service"), up.product("arcgis_service", page_size=4, geometry_window=4)
    t = {t.id: t for t in a.discover(p, http())}["2"]
    f = a.fetch(p, t, http())
    rows = rows_of(f)
    assert [r["attributes"]["oid"] for r in rows] == list(range(1, GAPPY + 1))
    assert [r["attributes"]["oid"] for r in rows if r["geometry"] is None] == sorted(GAP_IDS)
    assert f.gaps == len(GAP_IDS)  # counted after the rows were read
    assert all(r["geometry"] for r in rows if r["attributes"]["oid"] not in GAP_IDS)


def test_arcgis_retries_a_page_answered_with_an_error_body(up):
    # ArcGIS reports a passing overload as an error body with HTTP 200; two such answers are not a refusal
    up.arc_flaky = 2
    a, p = adapters.get("arcgis_service"), up.product("arcgis_service", page_size=3)
    t = {t.id: t for t in a.discover(p, http())}["1"]
    f = a.fetch(p, t, http())
    rows = rows_of(f)
    assert [r["attributes"]["oid"] for r in rows] == list(range(1, POINTS + 1))
    assert f.gaps == 0 and all(r["geometry"] for r in rows)


def test_arcgis_reads_a_refused_page_by_smaller_windows_of_object_ids(up):
    # run 49191178838: WAMEX layer 22 refused a page of 1,000 past object id 98,000, with and without geometry
    up.arc_big = (2, 1)  # past object id 2 the server serves one row at a time
    a, p = adapters.get("arcgis_service"), up.product("arcgis_service", page_size=3, geometry_window=2)
    t = {t.id: t for t in a.discover(p, http())}["1"]
    f = a.fetch(p, t, http())
    rows = rows_of(f)
    assert [r["attributes"]["oid"] for r in rows] == list(range(1, POINTS + 1))
    assert all(r["attributes"]["label"] for r in rows)
    assert f.gaps == 0 and all(r["geometry"] for r in rows)


def test_arcgis_a_row_refused_alone_fails_the_table_rather_than_leaving_it_out(up):
    up.arc_bad = frozenset({4})
    a, p = adapters.get("arcgis_service"), up.product("arcgis_service", page_size=3, geometry_window=2)
    t = {t.id: t for t in a.discover(p, http())}["1"]
    with pytest.raises(HttpError, match="oid 4 alone"):
        rows_of(a.fetch(p, t, http()))


def test_arcgis_table_has_no_geometry(up):
    a, p = adapters.get("arcgis_service"), up.product("arcgis_service")
    t = {t.id: t for t in a.discover(p, http())}["3"]
    rows = rows_of(a.fetch(p, t, http()))
    assert len(rows) == TABLE and all(r["geometry"] is None for r in rows)


# -- wfs_service ----------------------------------------------------------------


def test_wfs_discovers_types_with_counts_fields_and_geometry(up):
    tables = {t.id: t for t in adapters.get("wfs_service").discover(up.product("wfs_service"), http())}
    assert set(tables) == {"ns_Alpha", "ns_Beta"}
    t = tables["ns_Alpha"]
    assert (t.rows, t.geometry, t.name) == (5, "Point", "ns:Alpha")
    assert [f["name"] for f in t.fields] == ["code", "label"]
    assert t.key is None  # no field is called like a key; the catalogue can name one (`keys:`)
    assert t.extra["crs"].endswith("4283")


def test_wfs_pages_with_start_index_to_the_end(up):
    a, p = adapters.get("wfs_service"), up.product("wfs_service", page_size=2, keys={"ns_Alpha": "code"})
    t = {t.id: t for t in a.discover(p, http())}["ns_Alpha"]
    rows = rows_of(a.fetch(p, t, http()))
    assert [r["id"] for r in rows] == [f"T.{i}" for i in range(1, 6)]
    assert set(rows[0]) == {"id", "geometry", "properties"}


def test_wfs_namespace_filter(up):
    p = up.product("wfs_service", namespaces=["other"])
    assert adapters.get("wfs_service").discover(p, http()) == []


# -- package, the ladder, the pin -----------------------------------------------


def test_a_plain_request_that_is_challenged_falls_to_another_distribution(up):
    p = up.product("package", distributions=[f"{up.url}/pkg/alt.zip"])
    ladder = Ladder(
        http(), browser=lambda url, dest: (_ for _ in ()).throw(AssertionError("the browser step is not unit tested"))
    )
    f = package.fetch(p, adapters.get("package").discover(p, http())[0], http(), ladder=ladder)
    assert f.original == (ALT, "zip") and f.step == 2
    assert [(a["step"], a["ok"], a["status"]) for a in f.attempts] == [(1, False, 202), (2, True, 200)]


def test_the_browser_step_is_next_and_its_result_is_recorded(up):
    def browser(url, dest):
        pathlib.Path(dest).write_bytes(PKG)

    p = up.product("package")
    f = package.fetch(p, adapters.get("package").discover(p, http())[0], http(), ladder=Ladder(http(), browser=browser))
    assert f.original == (PKG, "zip") and f.step == 3
    assert [a["how"] for a in f.attempts] == ["plain", "browser"]


def test_access_step_hint_starts_at_the_browser(up):
    def browser(url, dest):
        pathlib.Path(dest).write_bytes(PKG)

    p = up.product("package", access_step=3)
    ladder = Ladder(http(), browser=browser)
    package.fetch(p, adapters.get("package").discover(p, http())[0], http(), ladder=ladder)
    assert "/pkg/file.zip" not in up.requests[2:]  # only the metadata-less discover; no plain download was tried
    assert [a["how"] for a in ladder.attempts] == ["browser"]


def test_when_every_step_fails_the_error_says_to_pin(up):
    p = up.product("package")
    ladder = Ladder(http(), browser=lambda url, dest: (_ for _ in ()).throw(HttpError(None, "no browser")))
    with pytest.raises(HttpError, match="pin it"):
        package.fetch(p, adapters.get("package").discover(p, http())[0], http(), ladder=ladder)
    assert [a["step"] for a in ladder.attempts] == [1, 3]


def test_a_stored_object_matching_the_pin_is_used_without_any_download(up, tmp_path):
    store = local_layer("evidence", tmp_path)
    pin = {"sha256": hashlib.sha256(PKG).hexdigest(), "bytes": len(PKG)}
    p = up.product("package", pin=pin)
    evidence.write_original(store, p["id"], PKG, "zip")
    before = len(up.requests)
    f = package.fetch(p, adapters.get("package").discover(p, http())[0], http(), store=store)
    assert f.step == 5 and f.original[0] == PKG
    assert up.requests[before:] == []  # nothing was requested


def test_a_download_that_differs_from_the_pin_is_refused(up):
    p = up.product("package", pin={"sha256": "0" * 64, "bytes": 1}, distributions=[f"{up.url}/pkg/alt.zip"])
    with pytest.raises(ValueError, match="differs from the pin"):
        package.fetch(p, adapters.get("package").discover(p, http())[0], http(), ladder=Ladder(http(), browser=None))


def test_pin_metadata_change_is_reported():
    pin = {"sha256": "a" * 64, "bytes": 100, "modified": "2024-01-01T00:00:00"}
    assert pinned.metadata_change(pin, {"size": 100, "modified": "2024-01-01T00:00:00"}) is None
    assert "101 bytes" in pinned.metadata_change(pin, {"size": 101})
    assert "modified" in pinned.metadata_change(pin, {"size": 100, "modified": "2025-01-01T00:00:00"})


# -- http: retries, budget, resume ------------------------------------------------


def test_retries_on_5xx_then_gives_up(up, monkeypatch):
    calls = []
    h = http(retries=2)
    monkeypatch.setattr(
        h,
        "_open",
        lambda url, headers: (
            calls.append(url),
            (_ for _ in ()).throw(__import__("urllib.error").error.HTTPError(url, 503, "busy", {}, None)),
        )[1],
    )
    with pytest.raises(HttpError, match="503"):
        h.request(f"{up.url}/x")
    assert len(calls) == 3


def test_a_budget_stops_the_run(up):
    h = http(budget=Budget(requests=2, bytes=10**9, minutes=5))
    h.get_bytes(f"{up.url}/pkg/alt.zip")
    h.get_bytes(f"{up.url}/pkg/alt.zip")
    with pytest.raises(BudgetReached, match="requests"):
        h.get_bytes(f"{up.url}/pkg/alt.zip")


def test_a_download_resumes_a_partial_file(up, tmp_path):
    dest = tmp_path / "f"
    (tmp_path / "f.part").write_bytes(ALT[:10])
    # the test server ignores Range and answers 200: the partial file is then discarded, not appended to
    assert http().download(f"{up.url}/pkg/alt.zip", dest) == len(ALT) and dest.read_bytes() == ALT


# -- evidence ---------------------------------------------------------------------


def test_a_table_hash_does_not_depend_on_paging_or_compression(tmp_path):
    rows = [{"b": 1, "a": i} for i in range(10)]
    w1, w2 = evidence.TableWriter(), evidence.TableWriter()
    w1.add(rows)
    for r in rows:
        w2.add([r])
    s1, s2 = local_layer("evidence", tmp_path / "1"), local_layer("evidence", tmp_path / "2")
    o1, o2 = w1.commit(s1, "p", "t"), w2.commit(s2, "p", "t")
    assert o1.sha256 == o2.sha256 and o1.rows == 10
    assert list(evidence.read_rows(s1, o1.uri)) == rows
    assert o1.uri == f"ama://evidence/p/t/{o1.sha256}.ndjson.zst"


def test_an_existing_object_is_never_rewritten(tmp_path):
    store = local_layer("evidence", tmp_path)
    first = evidence.write_original(store, "p", b"abc", "bin")
    path = next(tmp_path.rglob("*.bin"))
    mtime = path.stat().st_mtime_ns
    again = evidence.write_original(store, "p", b"abc", "bin")
    assert first.written and not again.written and first.uri == again.uri and path.stat().st_mtime_ns == mtime


# -- the stage layer reads what the ArcGIS adapter stores ----------------------------


def test_esri_geometry_becomes_geojson_with_holes_and_parts():
    from ama.stage.extract import esri_to_geojson as g

    assert g({"x": 1, "y": 2}) == {"type": "Point", "coordinates": [1, 2]}
    assert g({"paths": [[[0, 0], [1, 1]]]})["type"] == "LineString"
    outer = [[0, 0], [0, 10], [10, 10], [10, 0], [0, 0]]  # clockwise
    hole = [[2, 2], [8, 2], [8, 8], [2, 8], [2, 2]]  # counter-clockwise
    poly = g({"rings": [outer, hole]})
    assert poly["type"] == "Polygon" and len(poly["coordinates"]) == 2
    other = [[20, 0], [20, 5], [25, 5], [25, 0], [20, 0]]
    assert g({"rings": [outer, hole, other]})["type"] == "MultiPolygon"
    assert g({}) is None
