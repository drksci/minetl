"""`ama.sync` end to end against a local server: landing, counts, skipping, determinism, failures, budgets."""

import datetime as dt
import hashlib
import json

import pytest

from acquire_server import GAPPY, PKG, POINTS, TABLE, Upstream
from ama import sync
from ama.acquire import manifest
from ama.acquire.ladder import Http, Ladder
from ama.store import local_layer

NOW = dt.datetime(2026, 12, 13, 1, 2, 3, tzinfo=dt.timezone.utc)


@pytest.fixture(autouse=True)
def _no_proxy(monkeypatch):
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")


@pytest.fixture
def env(tmp_path):
    with Upstream() as up:
        yield up, local_layer("evidence", tmp_path / "evidence"), tmp_path / "manifests"


def run(env, adapter, now=NOW, **kw):
    up, store, root = env
    over = kw.pop("product", {})
    p = up.product(adapter, **{"page_size": 2, "geometry_window": 4, **over})
    lines: list[str] = []
    http = Http(pause=0, backoff=0, sleep=lambda s: None)
    r = sync.sync_product(
        p["id"],
        p,
        store,
        now=now,
        http=http,
        root=root,
        out=lines.append,
        ladder=Ladder(http, browser=lambda u, d: d.write_bytes(PKG)),
        **kw,
    )
    return r, lines, manifest.load(p["id"], root), p


def test_two_arcgis_layers_and_a_table_land_with_counts_equal_to_the_publishers(env):
    r, lines, m, p = run(env, "arcgis_service")
    assert (r["status"], r["landed"], r["failed"]) == ("complete", 3, 0)
    t = m["tables"]
    assert (t["1"]["rows_landed"], t["2"]["rows_landed"], t["3"]["rows_landed"]) == (POINTS, GAPPY, TABLE)
    assert all(t[i]["rows_landed"] == t[i]["rows_published"] for i in t)
    assert t["2"]["geometry_gaps"] == 3 and t["1"]["geometry_gaps"] == 0
    assert m["discovered"]["0"]["excluded"].startswith("group layer")
    assert {o["role"] for o in t["1"]["objects"]} == {"data", "meta"}
    assert t["1"]["access_step"] == 1 and t["1"]["crs"] == "EPSG:4283"
    assert any("landed 7 of 7 rows" in x and "3 without geometry" in x for x in lines)


def test_a_wfs_lands_two_types(env):
    r, _, m, _ = run(env, "wfs_service")
    assert r["status"] == "complete"
    assert {k: v["rows_landed"] for k, v in m["tables"].items()} == {"ns_Alpha": 5, "ns_Beta": 3}


def test_a_package_is_landed_byte_for_byte_by_the_browser_step(env):
    up, store, _ = env
    r, _, m, p = run(env, "package", product={"access_step": 3})
    (o,) = m["tables"]["file"]["objects"]
    assert o["role"] == "original" and o["sha256"] == hashlib.sha256(PKG).hexdigest()
    assert store.read(o["uri"]) == PKG and m["tables"]["file"]["access_step"] == 3


def test_a_second_run_fetches_nothing_and_leaves_manifest_and_evidence_unchanged(env):
    up, store, root = env
    run(env, "arcgis_service")
    before_manifest = manifest.path_of("xx_test_arcgis", root).read_text()
    before_objects = [(o.uri, o.etag) for o in store.list("ama://evidence/")]
    query_calls = sum(v for k, v in up.hits.items() if k.endswith("/query") and k.rsplit("/", 2)[1] in "123")
    r, lines, _, _ = run(env, "arcgis_service", now=NOW + dt.timedelta(days=1))
    assert (r["landed"], r["skipped"]) == (0, 3) and all("skipped" in x for x in lines)
    assert manifest.path_of("xx_test_arcgis", root).read_text() == before_manifest
    assert [(o.uri, o.etag) for o in store.list("ama://evidence/")] == before_objects
    # only counts were asked (discover); no row page was fetched
    assert sum(1 for x in up.requests if x.endswith("/query")) - query_calls <= 3


def test_a_forced_rerun_gives_identical_bytes_and_manifest(env):
    up, store, root = env
    run(env, "arcgis_service")
    m1 = manifest.path_of("xx_test_arcgis", root).read_text()
    objs = [(o.uri, o.etag) for o in store.list("ama://evidence/")]
    run(env, "arcgis_service", force=True)
    assert manifest.path_of("xx_test_arcgis", root).read_text() == m1
    assert [(o.uri, o.etag) for o in store.list("ama://evidence/")] == objs


def test_a_table_older_than_max_age_is_fetched_again(env):
    run(env, "wfs_service")
    r, *_ = run(env, "wfs_service", now=NOW + dt.timedelta(days=29))
    assert r["landed"] == 2 and r["skipped"] == 0


def test_a_changed_publisher_count_is_fetched_and_the_previous_count_kept(env):
    up, store, root = env
    run(env, "wfs_service")
    from acquire_server import WFS_ROWS, _wfs_rows

    WFS_ROWS["ns:Beta"] = _wfs_rows(4)
    try:
        r, _, m, _ = run(env, "wfs_service", now=NOW + dt.timedelta(days=1))
    finally:
        WFS_ROWS["ns:Beta"] = _wfs_rows(3)
    assert (r["landed"], r["skipped"]) == (1, 1)
    assert (m["tables"]["ns_Beta"]["rows_landed"], m["tables"]["ns_Beta"]["previous_rows"]) == (4, 3)


def test_a_count_mismatch_fails_the_table_and_lands_nothing_for_it(env):
    up, store, root = env
    up.arc_short = True
    r, lines, m, _ = run(env, "arcgis_service")
    assert (r["status"], r["failed"], r["landed"]) == ("failed", 1, 2)
    assert "1" not in m["tables"] and "landed 4 rows, the publisher counts 5" in m["failed"]["1"]
    assert not any("/1/" in o.uri for o in store.list("ama://evidence/"))


def test_a_written_reason_allows_a_count_mismatch(env):
    up, *_ = env
    up.arc_short = True
    r, _, m, _ = run(env, "arcgis_service", product={"count_mismatch_reason": {"1": "the service drops its last row"}})
    assert r["status"] == "complete" and m["tables"]["1"]["rows_landed"] == POINTS - 1
    assert m["tables"]["1"]["count_mismatch_reason"] == "the service drops its last row"


def test_an_excluded_table_is_recorded_with_its_reason_and_not_fetched(env):
    up, *_ = env
    r, _, m, _ = run(env, "wfs_service", product={"exclude": {"ns_Beta": "context family"}})
    assert set(m["tables"]) == {"ns_Alpha"} and m["discovered"]["ns_Beta"]["excluded"] == "context family"


def test_a_table_not_in_the_list_is_excluded_by_name(env):
    r, _, m, _ = run(env, "wfs_service", product={"tables": ["ns_Alpha"]})
    assert set(m["tables"]) == {"ns_Alpha"}


def test_a_budget_reached_records_partial_with_what_is_missing(env):
    r, _, m, _ = run(env, "arcgis_service", product={"budget": {"requests": 14, "bytes": 10**9, "minutes": 5}})
    assert r["status"] == "partial" and r["missing"] >= 1
    assert m["status"] == "partial" and m["missing"] and all(v.startswith("not reached") for v in m["missing"].values())


def test_discover_only_writes_no_evidence_but_records_what_the_publisher_lists(env):
    import json

    up, store, root = env
    r, *_ = run(env, "arcgis_service", discover_only=True)
    assert len(r["tables"]) == 4 and not list(store.list("ama://evidence/"))
    doc = json.loads(next(root.glob("*.json")).read_text())
    assert doc["status"] == "discovered" and doc["tables"] == {} and len(doc["discovered"]) == 4


def test_a_fresh_manifest_does_not_skip_a_table_whose_objects_are_absent_from_the_store_in_use(env, tmp_path):
    up, store, root = env
    run(env, "arcgis_service")
    empty = local_layer(
        "evidence", tmp_path / "another-empty-evidence-folder"
    )  # a new runner: manifest committed, store empty
    p = up.product("arcgis_service", page_size=2, geometry_window=4)
    http = Http(pause=0, backoff=0, sleep=lambda s: None)
    r = sync.sync_product(p["id"], p, empty, now=NOW + dt.timedelta(days=1), http=http, root=root, out=lambda *_: None)
    assert (r["landed"], r["skipped"]) == (3, 0)
    assert list(empty.list("ama://evidence/"))


def test_objects_the_bucket_already_holds_count_as_present_so_an_unchanged_table_is_skipped(env, tmp_path, monkeypatch):
    up, store, root = env
    run(env, "arcgis_service")
    doc = json.loads(next(root.glob("*.json")).read_text())
    held = tmp_path / "held.txt"  # what `ama.acquire.hub list` prints: one object path per line
    held.write_text(
        "\n".join(o["uri"].removeprefix("ama://evidence/") for t in doc["tables"].values() for o in t["objects"])
    )
    monkeypatch.setenv("AMA_EVIDENCE_HELD", str(held))
    sync._held_paths.cache_clear()
    empty = local_layer("evidence", tmp_path / "runner-evidence-folder")
    p = up.product("arcgis_service", page_size=2, geometry_window=4)
    http = Http(pause=0, backoff=0, sleep=lambda s: None)
    r = sync.sync_product(p["id"], p, empty, now=NOW + dt.timedelta(hours=1), http=http, root=root, out=lambda *_: None)
    sync._held_paths.cache_clear()
    assert (r["landed"], r["skipped"]) == (0, 3)


def test_a_failed_discovery_fails_the_product_and_others_continue(env):
    up, store, root = env
    p = up.product("arcgis_service", url=f"{up.url}/nowhere")
    lines = []
    r = sync.sync_product(
        p["id"], p, store, http=Http(pause=0, backoff=0, retries=0, sleep=lambda s: None), root=root, out=lines.append
    )
    assert r["status"] == "failed" and "discovery failed" in lines[0]


def test_a_discovery_that_fails_in_transport_is_tried_again_after_the_waits(env):
    # run 49191178838: SARIG's discovery failed on a TLS handshake timeout and a reset, both products lost
    up, store, root = env
    up.arc_down = 2
    p = up.product("arcgis_service", discovery_waits=[60, 120])
    lines, slept = [], []
    r = sync.sync_product(
        p["id"],
        p,
        store,
        http=Http(pause=0, backoff=0, retries=0, sleep=lambda s: None),
        root=root,
        out=lines.append,
        sleep=slept.append,
    )
    assert r["status"] == "complete" and slept == [60.0, 120.0]
    assert sum("trying again" in x for x in lines) == 2


def test_a_discovery_still_failing_after_the_waits_fails_the_product(env):
    up, store, root = env
    up.arc_down = 3
    p = up.product("arcgis_service", discovery_waits=[1, 2])
    lines, slept = [], []
    r = sync.sync_product(
        p["id"],
        p,
        store,
        http=Http(pause=0, backoff=0, retries=0, sleep=lambda s: None),
        root=root,
        out=lines.append,
        sleep=slept.append,
    )
    assert r["status"] == "failed" and slept == [1.0, 2.0] and "discovery failed, HttpError" in lines[-1]


def test_the_manifest_is_deterministic_and_has_no_run_time_but_the_fetch_time(env):
    _, _, m, _ = run(env, "wfs_service")
    assert m["tables"]["ns_Alpha"]["fetched"] == "2026-12-13T01:02:03Z"
    assert json.loads(manifest.dumps(m)) == m and manifest.dumps(m).endswith("}\n")


def test_a_type_that_declares_no_fields_gets_the_fields_seen_in_its_rows(env):
    up, *_ = env
    up.wfs_nofields = True
    r, _, m, _ = run(env, "wfs_service", product={"keys": {"ns_Alpha": "code", "ns_Beta": "code"}})
    t = m["tables"]["ns_Alpha"]
    assert t["fields"] == [] and t["fields_observed"] == [
        {"name": "code", "types": ["integer"]},
        {"name": "label", "types": ["string"]},
    ]


def test_repeating_ids_without_a_declared_key_fail_the_table(env):
    up, *_ = env
    up.wfs_nofields = True  # no declared fields, so no key can be found by name
    up.wfs_dupes = True
    r, _, m, _ = run(env, "wfs_service")
    assert r["status"] == "failed" and "repeat" in m["failed"]["ns_Alpha"] and not m["tables"]


def test_declared_key_allows_the_ids_to_be_trusted_to_the_server(env):
    up, *_ = env
    up.wfs_dupes = True
    r, *_ = run(env, "wfs_service", product={"keys": {"ns_Alpha": "code", "ns_Beta": "code"}})
    assert r["status"] == "complete"


def test_when_no_access_step_works_the_product_reports_a_pinned_copy_is_needed_and_the_run_continues(env):
    import hashlib
    from acquire_server import PKG

    up, *_ = env
    pin = {"sha256": hashlib.sha256(PKG).hexdigest(), "bytes": len(PKG)}
    p = up.product("package", pin=pin)
    from ama.acquire.ladder import HttpError

    lines = []
    http = Http(pause=0, backoff=0, sleep=lambda s: None)
    r = sync.sync_product(
        p["id"],
        p,
        env[1],
        now=NOW,
        http=http,
        root=env[2],
        out=lines.append,
        ladder=Ladder(http, browser=lambda u, d: (_ for _ in ()).throw(HttpError(403, "refused"))),
    )
    m = manifest.load(p["id"], env[2])
    assert (r["pin_needed"], r["status"], r["failed"]) == (True, "partial", 0)
    assert m["missing"]["file"].startswith("pinned copy needed") and any("pinned copy needed" in x for x in lines)


def test_an_owner_supplied_copy_is_stored_only_when_it_matches_the_pin(env):
    import hashlib
    from acquire_server import ALT

    up, store, _ = env
    good = up.product("package", pin={"sha256": hashlib.sha256(ALT).hexdigest(), "bytes": len(ALT)})
    uri = sync.store_pinned_copy(
        good["id"], good, f"{up.url}/pkg/alt.zip", store, Http(pause=0, backoff=0, sleep=lambda s: None)
    )
    assert store.read(uri) == ALT
    bad = up.product("package", pin={"sha256": "0" * 64, "bytes": 1})
    with pytest.raises(SystemExit, match="does not match the pin"):
        sync.store_pinned_copy(
            "xx_test_bad", bad, f"{up.url}/pkg/alt.zip", store, Http(pause=0, backoff=0, sleep=lambda s: None)
        )
    assert not store.exists(f"ama://evidence/xx_test_bad/{'0' * 64}.zip")


def test_the_hub_list_action_prints_one_object_path_per_line(monkeypatch, capsys):
    from ama.acquire import hub

    monkeypatch.setattr(hub, "held_paths", lambda bucket: ["a/1.zip", "b/t/2.ndjson.zst"])
    assert hub.main(["list", "owner/bucket"]) == 0
    assert capsys.readouterr().out.split() == ["a/1.zip", "b/t/2.ndjson.zst"]
