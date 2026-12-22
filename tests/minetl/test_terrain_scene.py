"""The site scene facet (terrain/site_scene) and the elevation tiles it reads, on synthetic inputs: no network."""

from __future__ import annotations

import json
import math
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pyarrow as pa
import pytest
from pyproj import Transformer
from shapely import wkb
from shapely.geometry import Point

from minetl.connectors.arcgis_image import ViewOptions
from minetl.facets.ports import RunContext
from minetl.facets.terrain.scene import effective_cell, site_scene
from minetl.jobs.views import decode_dm, encode_dm, tiles_for

LON, LAT = 145.2233, -17.4281
VIEW = ViewOptions(cell=5.0, tile_px=384)


def test_decimetres_round_trip_and_nodata():
    band = np.array([[100.04, 101.26], [np.nan, -3.0]], dtype=np.float64)
    out = decode_dm(encode_dm(band), 2)
    assert out[0, 0] == np.float32(100.0) and out[0, 1] == np.float32(101.3) and out[1, 1] == np.float32(-3.0)
    assert np.isnan(out[1, 0])


def test_a_window_needs_the_tiles_it_overlaps():
    span = VIEW.cell * VIEW.tile_px
    keys = tiles_for(span * 10 + 5, -(span * 10 + 5), 300.0, VIEW)
    assert len(keys) == 4  # a window straddling a tile corner reads its four tiles


def test_effective_cell_is_the_run_of_equal_values():
    fine = np.arange(64, dtype=np.float32).reshape(8, 8)
    coarse = np.repeat(np.repeat(np.arange(4, dtype=np.float32).reshape(2, 2), 6, 0), 6, 1)
    assert effective_cell(fine, 5.0) == 5.0
    assert effective_cell(coarse, 5.0) >= 25.0


def _tiles() -> pa.Table:
    """Every tile around the site: a plane rising 0.1 m a metre to the east from 400 m."""
    to_merc = Transformer.from_crs(4326, 3857, always_xy=True)
    x, y = to_merc.transform(LON, LAT)
    rows = []
    span = VIEW.cell * VIEW.tile_px
    for tx, ty in tiles_for(x, y, 400.0, VIEW):
        cols = (tx * span + (np.arange(VIEW.tile_px) + 0.5) * VIEW.cell)[None, :]
        band = np.repeat(400 + 0.1 * (cols - x), VIEW.tile_px, axis=0)
        rows.append(
            {
                "source_id": "dem",
                "wkid": 3857,
                "cell": VIEW.cell,
                "tile_px": VIEW.tile_px,
                "tx": tx,
                "ty": ty,
                "status": "ok",
                "nodata_share": 0.0,
                "elev_min_m": float(band.min()),
                "elev_max_m": float(band.max()),
                "elev_dm": encode_dm(band),
                "licence": "CC-BY-4.0",
                "commercial_use": True,
            }  # fmt: skip
        )
    return pa.Table.from_pylist(rows)


def _sites(**extra: object) -> pa.Table:
    row = {"site_id": "AMA-TEST000001", "site_namespace": "ns", "site_key": "1", "name": "TEST MINE", "lon": LON, "lat": LAT,
           "depth_m": 80.0, "length_m": 120.0, "width_m": None, "coord_accuracy_m": 50.0}  # fmt: skip
    row.update(extra)
    return pa.Table.from_pylist([row])


def _features(points: list[tuple[str, float, float]]) -> pa.Table:
    return pa.Table.from_pylist(
        [
            {
                "feature_uid": f"f{i}",
                "source_id": "src",
                "source_table": "63",
                "native_id": str(i),
                "working_type": kind,
                "working_type_raw": kind.title(),
                "working_name": None,
                "working_direction": None,
                "working_ref": None,
                "geometry_wkb": wkb.dumps(Point(lon, lat)),
            }  # fmt: skip
            for i, (kind, lon, lat) in enumerate(points)
        ]
    )


def _flags(**f: bool) -> pa.Table:
    return pa.Table.from_pylist([{"SITE_NO": "1", "SHAFTS": f.get("shaft", False), "ADIT": f.get("adit", False),
                                  "OPEN_CUT": f.get("open_cut", False)}])  # fmt: skip


def _run(
    sites: pa.Table, features: pa.Table, flags: pa.Table, enhanced: pa.Table | None = None, orebody: bool = False
) -> list[dict]:
    params = {
        "subject": "sites", "all_sites": "sites", "tiles": "tiles", "features": ["features"], "terrain_source": ["dem"], "namespace": "ns",
        "flags": {"binding": "flags", "key": "SITE_NO", "columns": {"SHAFTS": "shaft", "ADIT": "adit", "OPEN_CUT": "open_cut"}},
        "window_px": 64, "coarse_px": 16, "main_radius_m": 150,
        "defaults": {"shaft_depth_m": 10, "adit_length_m": 20, "decline_dip_deg": 8, "incline_dip_deg": 60},
    }  # fmt: skip
    inputs = {"sites": sites, "tiles": _tiles(), "features": features, "flags": flags}
    if enhanced is not None:
        params["enhancements"], inputs["enhanced"] = "enhanced", enhanced
    if orebody:  # a recorded orebody orientation, so the site has a lode sized by rule
        params["orientation"] = {"binding": "orient", "key": "SITE_NO", "type": "T", "dip": "DIP", "dip_azimuth": "AZ",
                                 "strike": "STRIKE", "orebody": "OREBODY", "workings": "WORKINGS"}  # fmt: skip
        inputs["orient"] = pa.Table.from_pylist(
            [{"SITE_NO": "1", "T": "OREBODY", "DIP": 70.0, "AZ": 100.0, "STRIKE": 10.0}]
        )
    ctx = RunContext(
        facet="terrain/site_scene", catalog_dir=Path("."), now=datetime(2026, 12, 22, tzinfo=UTC), params=params
    )
    out = site_scene(ctx, inputs)
    return [json.loads(s) for s in out["scene"].to_pylist()]


def test_a_recorded_shaft_carries_the_site_depth_on_its_ground():
    near = LAT + 20 / 111_000  # a shaft 20 m north of the site point
    (scene,) = _run(_sites(), _features([("SHAFT", LON, near)]), _flags(shaft=True, adit=True))
    assert scene["schema"] == "minetl.site_scene/1"
    shaft = next(e for e in scene["elements"] if e["kind"] == "shaft")
    assert shaft["depth_m"] == 80.0 and shaft["basis"]["position"] == "recorded"
    assert shaft["basis"]["depth"] == "rule:work_extent_depth"
    assert math.isclose(shaft["z"], 400.0, abs_tol=1.0)
    # the adit has no position: drawn at an estimate with its recorded length, and marked so
    adit = next(e for e in scene["elements"] if e["kind"] == "adit")
    assert adit["length_m"] == 120.0 and adit["position_basis"] == "estimated"
    assert "position_basis" not in shaft and not scene["unplaced"]
    assert scene["terrain"]["effective_cell_m"] <= 10


def test_an_unplaced_working_of_a_site_with_no_lode_is_drawn_at_the_site_point_with_the_wider_radius():
    (scene,) = _run(_sites(), _features([]), _flags(shaft=True, adit=True, open_cut=True))
    by = {e["kind"]: e for e in scene["elements"] if e["kind"] != "lode"}
    assert set(by) == {"shaft", "adit", "open_cut"} and not scene["unplaced"]
    assert by["shaft"]["depth_m"] == 80.0 and by["adit"]["length_m"] == 120.0
    for el in by.values():
        assert el["position_basis"] == "estimated" and el["position_radius_m"] == 100.0
        assert el["basis"]["position"] == "rule:estimated_site_point"
    assert "ring" in scene["rules"]["estimated_site_point"]
    points = [(e["x"], e["y"]) for e in by.values()]
    assert all(math.dist(a, b) >= 3 for i, a in enumerate(points) for b in points[i + 1 :]), points
    assert by["adit"]["portal"]["status"] == "inferred"
    _drawn_once(scene)


def test_an_unplaced_working_of_a_site_with_a_lode_is_drawn_on_it():
    (scene,) = _run(_sites(depth_m=252.0, length_m=60.0), _features([]), _flags(shaft=True, adit=True), orebody=True)
    by = {e["kind"]: e for e in scene["elements"]}
    shaft, adit = by["shaft"], by["adit"]
    assert shaft["depth_m"] == 252.0 and shaft["basis"]["position"] == "rule:estimated_on_lode"
    assert shaft["position_radius_m"] == 50.0 and (shaft["x"], shaft["y"]) == (by["lode"]["x"], by["lode"]["y"])
    # strike 10 degrees: the two portals along it differ in the east, and the ground rises eastward, so the western
    # one (bearing 190) is downslope; the adit runs back from it toward the site point
    assert adit["basis"]["position"] == "rule:estimated_portal_downslope" and adit["x"] < shaft["x"]
    assert adit["azimuth_deg"] == 10 and adit["length_m"] == 60.0
    assert math.isclose(math.dist((adit["x"], adit["y"]), (shaft["x"], shaft["y"])), 60.0, abs_tol=0.5)
    assert not scene["unplaced"]


def _adit(ident: str, z: float, end: float, x: float = 0.0, y: float = 0.0, **extra: object) -> dict:
    """A dossier adit driven `end` metres east (+) or west (-) from its portal, its floor `z` below the collar."""
    return {"id": ident, "kind": "adit", "x": x, "y": y, "z": z, "basis": {"position": "model:t", "z": "model:t"},
            "path": [[x, y, z], [x + end, y, z]], **extra}  # fmt: skip


def _with_dossier(els: list[dict]) -> dict:
    enhanced = pa.Table.from_pylist(
        [{"site_id": "AMA-TEST000001", "elements": json.dumps(els), "unplaced": "[]", "rules": "{}"}]
    )
    (scene,) = _run(_sites(depth_m=None, length_m=None), _features([]), _flags(), enhanced=enhanced)
    return scene


def test_adits_below_the_ground_are_carried_out_to_it_and_their_levels_stay():
    """The ground rises eastward 0.1 m a metre: adits 8 and 12 m under it, driven east, surface 80 and 120 m west."""
    level = {"id": "level", "kind": "level", "x": 0.0, "y": 0.0, "z": -8.0, "basis": {}}
    scene = _with_dossier(
        [
            {"id": "main", "kind": "shaft", "x": 0.0, "y": 0.0, "z": 0.0, "basis": {}},
            _adit("low", -8.0, 40.0),
            _adit("lower", -12.0, 40.0, y=20.0, name="caved adit"),
            _adit("at-grass", 0.0, 30.0, y=-30.0),
            level,
        ]
    )
    by = {e["id"]: e for e in scene["elements"]}
    collar = by["main"]["z"]
    assert math.isclose(by["level"]["z"], collar - 8.0, abs_tol=0.1) and by["low"]["path"][0][2] == by["level"]["z"]
    for name, depth, status in (("low", 8.0, "inferred"), ("lower", 12.0, "caved")):
        tail, portal = by[f"{name}/projected"], by[name]["portal"]
        assert tail["basis"] == {"position": "projected", "path": "projected"}
        assert portal["status"] == status and portal["basis"] == "projected"
        assert math.isclose(tail["length_m"], depth / 0.1, abs_tol=8.0) and portal["x"] < by[name]["x"]
        assert math.isclose(portal["z"], collar - depth, abs_tol=0.6)  # on the surface, at the adit's level
        assert tail["path"][-1] == [portal["x"], portal["y"], portal["z"]]
    assert by["at-grass"]["portal"]["status"] == "recorded" and "at-grass/projected" not in by
    assert "projected" in scene["rules"]
    _drawn_once(scene)


def test_an_adit_that_never_meets_the_ground_is_reported():
    scene = _with_dossier(
        [
            {"id": "main", "kind": "shaft", "x": 0.0, "y": 0.0, "z": 0.0, "basis": {}},
            _adit("deep", -60.0, 40.0),  # 60 m under: the ground would be 600 m away, beyond the window
        ]
    )
    deep = next(e for e in scene["elements"] if e["id"] == "deep")
    assert "portal" not in deep and math.isclose(deep["surface_gap_m"], 60.0, abs_tol=1.0)
    assert not [e for e in scene["elements"] if e["id"].endswith("/projected")]


def test_the_same_inputs_give_the_same_bytes():
    a = _run(_sites(), _features([("SHAFT", LON, LAT)]), _flags(shaft=True))
    b = _run(_sites(), _features([("SHAFT", LON, LAT)]), _flags(shaft=True))
    assert a == b


def test_a_procedural_run_withholds_the_ai_port():
    from minetl.facets.terrain.scene import _NoModel

    seen = []

    class Port:
        def __getattr__(self, name):
            seen.append(name)
            raise AssertionError("the AI port was called")

    ctx = RunContext(facet="terrain/site_scene", catalog_dir=Path("."), now=datetime(2026, 12, 22, tzinfo=UTC), ai=Port(),
                     params={"subject": "s"})  # fmt: skip
    import minetl.facets.terrain.scene as scene

    captured = {}
    real = scene.SceneBuilder

    class Spy(real):
        def __init__(self, c, inputs):
            captured["ai"] = c.ai
            raise StopIteration

    scene.SceneBuilder = Spy
    try:
        try:
            scene.site_scene(ctx, {})
        except StopIteration:
            pass
    finally:
        scene.SceneBuilder = real
    assert isinstance(captured["ai"], _NoModel) and not seen
    try:
        captured["ai"].complete
    except RuntimeError as e:
        assert "procedural" in str(e)
    else:
        raise AssertionError("the stand-in let a call through")


def test_a_flat_or_vertical_lode_is_drawn_not_divided_by_zero():
    from minetl.facets.terrain.scene import SceneBuilder

    b = object.__new__(SceneBuilder)
    b.lode_extent = 50.0

    class F:
        def z(self, e, n):
            return 100.0

    me = {"lon": 145.0, "lat": -17.0, "site_id": "s", "depth_m": 30.0, "length_m": 40.0}
    for dip, drop in ((0.0, 0.0), (90.0, 30.0), (45.0, 30.0)):
        lode = b._lode({"strike": 10.0, "dip": dip, "dip_azimuth": 100.0}, me, lambda lon, lat: (0.0, 0.0), F())
        assert lode is not None
        zs = [p[2] for p in lode["path"]]
        assert max(zs) - min(zs) == drop
    flat = b._lode({"strike": 10.0, "dip": 0.0}, me, lambda lon, lat: (0.0, 0.0), F())
    assert flat is not None and flat["basis"]["depth"] == "rule:flat_lode"


def test_a_dossier_scene_is_moved_into_the_scene_frame_and_replaces_its_stand_ins():
    near = LAT + 10 / 111_000  # the recorded shaft, 10 m north of the site point
    els = [
        {"id": "shaft-main", "kind": "shaft", "x": 0.0, "y": 0.0, "z": 0.0, "depth_m": 300.0, "basis": {}},
        {"id": "level-100", "kind": "level", "x": 0.0, "y": 0.0, "z": -30.0, "length_m": 50.0, "basis": {}},
        {"id": "dump", "kind": "dump", "x": 40.0, "y": 0.0, "z": 0.0, "basis": {"position": "model"}},
    ]  # fmt: skip
    enhanced = pa.Table.from_pylist(
        [{"site_id": "AMA-TEST000001", "elements": json.dumps(els), "unplaced": "[]", "rules": "{}"}]
    )
    (scene,) = _run(_sites(), _features([("SHAFT", LON, near)]), _flags(shaft=True), enhanced=enhanced)
    shafts = [e for e in scene["elements"] if e["kind"] == "shaft"]
    assert [e["id"] for e in shafts] == ["shaft-main"]  # the recorded shaft 10 m away was its stand-in
    by = {e["id"]: e for e in scene["elements"]}
    ox = by["shaft-main"]["x"]
    collar = by["shaft-main"]["z"]
    assert math.isclose(collar, 400.0 + 0.1 * ox, abs_tol=1.0)  # on the surface at the collar, not at 0
    assert math.isclose(by["level-100"]["z"], collar - 30.0, abs_tol=0.1)
    assert math.isclose(by["dump"]["x"], ox + 40.0, abs_tol=0.1)
    assert math.isclose(by["dump"]["z"], collar + 4.0, abs_tol=1.0)  # on its own ground, 40 m up the eastward rise
    assert by["level-100"]["site_id"] == "AMA-TEST000001"


def test_a_grid_is_found_for_any_position():
    from minetl.facets.terrain.scene import _grid_crs

    assert _grid_crs(145.2, -17.4) == "EPSG:7855"  # MGA zone 55
    assert _grid_crs(-75.0, -17.4) == "EPSG:32718"  # outside MGA: UTM south, never the missing EPSG:7818
    assert _grid_crs(145.2, 17.4) == "EPSG:32655"
    assert _grid_crs(180.0, -10.0) == "EPSG:32760"


def _drawn_once(scene: dict) -> None:
    """No working is drawn twice: ids are unique, and no two elements of one kind and name lie within 25 m of each
    other at different heights (a copy left in another frame)."""
    els = scene["elements"]
    ids = [e["id"] for e in els]
    assert len(ids) == len(set(ids)), ids
    for a_i, a in enumerate(els):
        for b in els[a_i + 1 :]:
            if a["kind"] != b["kind"] or a.get("name") != b.get("name") or a.get("name") is None:
                continue
            near = math.hypot(a["x"] - b["x"], a["y"] - b["y"]) <= 25
            assert not (near and a.get("z") != b.get("z")), (a["id"], b["id"])


def test_a_scene_with_a_dossier_draws_each_working_once():
    near = LAT + 10 / 111_000
    els = [
        {"id": "shaft-main", "kind": "shaft", "name": "Main shaft", "x": 0.0, "y": 0.0, "z": 0.0, "basis": {}},
        {"id": "level-100", "kind": "level", "name": "100 level", "x": 0.0, "y": 0.0, "z": -30.0, "basis": {}},
    ]
    enhanced = pa.Table.from_pylist(
        [{"site_id": "AMA-TEST000001", "elements": json.dumps(els), "unplaced": "[]", "rules": "{}"}]
    )
    (scene,) = _run(_sites(), _features([("SHAFT", LON, near)]), _flags(shaft=True), enhanced=enhanced)
    _drawn_once(scene)
    (plain,) = _run(_sites(), _features([("SHAFT", LON, near), ("ADIT", LON, LAT)]), _flags(shaft=True, adit=True))
    _drawn_once(plain)


def test_an_enhanced_row_drops_every_stand_in_of_its_workings():
    """Vulcan: a recorded shaft 27 m from the modelled main shaft, attached to no site, and the site's lode sized by
    rule from its point both stood beside the model. Each is a stand-in for what the model now draws."""
    near = LAT + 27 / 111_000
    far = LAT + 120 / 111_000
    els = [
        {"id": "shaft-main", "kind": "shaft", "x": 0.0, "y": 0.0, "z": 0.0, "depth_m": 300.0, "basis": {}},
        {"id": "orebody", "kind": "stope", "x": -10.0, "y": 5.0, "z": -50.0,
         "path": [[-10.0, 5.0, -50.0], [-5.0, 0.0, -50.0], [-5.0, 0.0, -150.0]], "basis": {}},
    ]  # fmt: skip
    enhanced = pa.Table.from_pylist(
        [{"site_id": "AMA-TEST000001", "elements": json.dumps(els), "unplaced": "[]", "rules": "{}"}]
    )
    feats = _features([("SHAFT", LON, near), ("SHAFT", LON, far)])
    (plain,) = _run(_sites(), feats, _flags(shaft=True), orebody=True)
    assert any(e["kind"] == "lode" for e in plain["elements"])  # without the model, the rule-sized lode is drawn
    (scene,) = _run(_sites(), feats, _flags(shaft=True), enhanced=enhanced, orebody=True)
    kinds = [(e["id"], e["kind"]) for e in scene["elements"]]
    assert not [k for k in kinds if k[1] == "lode"], kinds  # the model's orebody supersedes the rule's lode
    shafts = [e for e in scene["elements"] if e["kind"] == "shaft"]
    assert len(shafts) == 2 and "shaft-main" in [e["id"] for e in shafts]  # the 27 m stand-in gone, the 120 m one kept
    _drawn_once(scene)


def test_a_scene_is_built_again_only_when_its_inputs_change(monkeypatch: pytest.MonkeyPatch):
    """D79: site_scene keeps a site's row while its inputs hash as before; an edition with one new enhanced row
    builds that one site's scene."""
    from minetl.facets.terrain import scene as mod

    far = LON + 0.5  # a second site, outside the first one's window
    sites = pa.Table.from_pylist(
        [
            {**_sites().to_pylist()[0]},
            {**_sites().to_pylist()[0], "site_id": "AMA-TEST000002", "site_key": "2", "lon": far},
        ]
    )
    feats = _features([("SHAFT", LON, LAT + 10 / 111_000)])
    built: list[str] = []
    real = mod.SceneBuilder.build

    def counting(self: mod.SceneBuilder, site: dict) -> dict:
        built.append(str(site["site_id"]))
        return real(self, site)

    monkeypatch.setattr(mod.SceneBuilder, "build", counting)

    no_rows = pa.Table.from_pylist([], schema=pa.schema([("site_id", pa.string()), ("elements", pa.string()),
                                                         ("unplaced", pa.string()), ("rules", pa.string())]))  # fmt: skip

    def run(prior: pa.Table | None, enhanced: pa.Table = no_rows, entries: dict | None = None) -> pa.Table:
        params = {
            "subject": "sites", "all_sites": "sites", "tiles": "tiles", "features": ["features"], "terrain_source": ["dem"],
            "namespace": "ns", "flags": {"binding": "flags", "key": "SITE_NO", "columns": {"SHAFTS": "shaft"}},
            "window_px": 64, "coarse_px": 16, "main_radius_m": 150, "defaults": {"shaft_depth_m": 10},
        }  # fmt: skip
        inputs = {
            "sites": sites,
            "tiles": _tiles(),
            "features": feats,
            "flags": _flags(shaft=True),
            "enhanced": enhanced,
        }
        params["enhancements"] = "enhanced"
        if entries is not None:
            params["entries"] = "entries"
            inputs["entries"] = pa.table({"text": [json.dumps(entries)]})
        ctx = RunContext(
            facet="terrain/site_scene", catalog_dir=Path("."), now=datetime(2026, 12, 22, tzinfo=UTC),
            params=params, prior=prior,
        )  # fmt: skip
        return site_scene(ctx, inputs)

    first = run(None)
    assert sorted(built) == ["AMA-TEST000001", "AMA-TEST000002"]
    built.clear()
    again = run(first)
    assert built == [], "nothing changed: every row kept"
    assert again.equals(first)
    els = [{"id": "shaft-main", "kind": "shaft", "x": 0.0, "y": 0.0, "z": 0.0, "depth_m": 300.0, "basis": {}}]
    enhanced = pa.Table.from_pylist(
        [{"site_id": "AMA-TEST000002", "elements": json.dumps(els), "unplaced": "[]", "rules": "{}"}]
    )
    third = run(first, enhanced)
    assert built == ["AMA-TEST000002"], "only the site with a new enhanced row is built"
    assert third["site_id"].to_pylist() == ["AMA-TEST000001", "AMA-TEST000002"]
    assert third["scene"][0] == first["scene"][0] and third["scene"][1] != first["scene"][1]

    # the catalogue: only the entries of the sources a scene cites are its inputs
    cat = {"src": {"kind": "arcgis", "url": "https://example.test/1"}, "dem": {"licence": "CC-BY-4.0"}}
    base = run(None, entries=cat)
    built.clear()
    run(base, entries={**cat, "other": {"kind": "ckan", "url": "https://example.test/new"}})
    assert built == [], "a source no scene reads was added: every row kept"
    run(base, entries={**cat, "dem": {"licence": "CC-BY-NC-4.0"}})
    assert sorted(built) == ["AMA-TEST000001", "AMA-TEST000002"], "the terrain's entry changed: every scene built"


def test_a_group_members_working_in_a_dossier_replaces_the_members_stand_in():
    """A group dossier (a reviewer's `members`) draws a member's shaft with the member's `site_id`: the recorded
    stand-in for it (here within the lead's main radius, so taken as the lead's) is dropped, and it is drawn once."""
    dy = 100.0  # the member site and its recorded shaft, 100 m north of the lead
    member = {"site_id": "AMA-TEST000002", "site_namespace": "ns", "site_key": "2", "name": "MEMBER", "lon": LON,
              "lat": LAT + dy / 111_320, "depth_m": 8.0, "length_m": None, "width_m": None,
              "coord_accuracy_m": 10.0}  # fmt: skip
    sites = pa.concat_tables([_sites(), pa.Table.from_pylist([member], schema=_sites().schema)])
    feats = _features([("SHAFT", LON, LAT + dy / 111_320)])
    els = [{"id": "member-shaft", "kind": "shaft", "x": 0.0, "y": dy, "z": 0.0, "depth_m": 8.0, "basis": {},
            "site_id": "AMA-TEST000002"}]  # fmt: skip
    enhanced = pa.Table.from_pylist(
        [{"site_id": "AMA-TEST000001", "elements": json.dumps(els), "unplaced": "[]", "rules": "{}"}]
    )
    scenes = _run(sites, feats, _flags(shaft=True), enhanced=enhanced)
    lead = next(s for s in scenes if s["site_id"] == "AMA-TEST000001")
    mine = next(e for e in lead["elements"] if e["id"] == "member-shaft")
    assert mine["site_id"] == "AMA-TEST000002"
    near = [
        e["id"]
        for e in lead["elements"]
        if e["kind"] == "shaft" and math.dist((e["x"], e["y"]), (mine["x"], mine["y"])) < 15
    ]
    assert near == ["member-shaft"], near  # the recorded stand-in 100 m north is gone
    _drawn_once(lead)


def _coarse_tiles() -> pa.Table:
    """A 30 m source around the site: a plane rising 0.1 m a metre to the north from 500 m."""
    to_merc = Transformer.from_crs(4326, 3857, always_xy=True)
    x, y = to_merc.transform(LON, LAT)
    view = ViewOptions(cell=30.0, tile_px=64)
    span = view.cell * view.tile_px
    rows = []
    for tx, ty in tiles_for(x, y, 700.0, view):
        northing = (ty + 1) * span - (np.arange(view.tile_px) + 0.5) * view.cell
        band = np.repeat((500 + 0.1 * (northing - y))[:, None], view.tile_px, axis=1)
        rows.append({**_tiles().to_pylist()[0], "source_id": "coarse", "cell": view.cell, "tile_px": view.tile_px,
                     "tx": tx, "ty": ty, "elev_dm": encode_dm(band)})  # fmt: skip
    return pa.Table.from_pylist(rows)


def _surfaces(sites: pa.Table, features: pa.Table, tiles: pa.Table) -> tuple[dict, str | None]:
    params = {
        "subject": "sites", "all_sites": "sites", "tiles": "tiles", "features": ["features"],
        "terrain_source": ["dem", "coarse"], "namespace": "ns", "window_px": 128, "coarse_px": 16,
        "entries": "entries",
    }  # fmt: skip
    entries = {"coarse": {"licence": "OPEN", "attribution": "c", "options": {"views": {"native_m": 30.0}}}}
    ctx = RunContext(
        facet="terrain/site_scene", catalog_dir=Path("."), now=datetime(2026, 12, 22, tzinfo=UTC), params=params
    )
    out = site_scene(
        ctx,
        {"sites": sites, "tiles": tiles, "features": features, "entries": pa.table({"text": [json.dumps(entries)]})},
    )
    return json.loads(out["scene"][0].as_py()), out["terrain_source"][0].as_py()


def test_a_site_outside_the_fine_source_takes_the_coarse_one():
    scene, source = _surfaces(_sites(), _features([("SHAFT", LON, LAT)]), _coarse_tiles())
    assert source == scene["terrain"]["source_id"] == "coarse"
    assert scene["terrain"]["licence"] == "OPEN" and scene["terrain"]["attribution"] == "c"
    assert scene["terrain"]["effective_cell_m"] == 30.0 and scene["frame"]["cell_m"] < 5
    assert scene["terrain"]["nodata_share"] == 0 and "interpolation" in scene["terrain"]["note"]
    shaft = next(e for e in scene["elements"] if e["kind"] == "shaft")
    assert math.isclose(shaft["z"], 500.0, abs_tol=0.5)


def test_a_site_inside_both_takes_the_fine_one():
    both = pa.concat_tables([_tiles(), _coarse_tiles().cast(_tiles().schema)])
    scene, source = _surfaces(_sites(), _features([]), both)
    assert source == scene["terrain"]["source_id"] == "dem"


@pytest.mark.parametrize(("tiles", "azimuth"), [(_tiles, 90), (_coarse_tiles, 0)])
def test_an_adit_with_no_direction_is_driven_up_the_slope(tiles, azimuth):
    scene, _ = _surfaces(_sites(), _features([("ADIT", LON, LAT)]), tiles())
    adit = next(e for e in scene["elements"] if e["kind"] == "adit")
    assert adit["basis"]["azimuth"] == "rule:into_slope" and "into the hill" in scene["rules"]["into_slope"]
    assert abs((adit["azimuth_deg"] - azimuth + 180) % 360 - 180) <= 2


def test_the_scene_check_counts_workings_that_reach_no_portal_and_only_warns():
    from minetl.checks.scene import run_scene_checks
    from minetl.core.status import Level

    ok = json.dumps({"elements": [{"kind": "adit"}]})
    off = json.dumps({"elements": [{"kind": "adit", "surface_gap_m": 30.0}, {"kind": "shaft", "surface_gap_m": 9.0}]})
    found = {f.check.id: f for f in run_scene_checks(pa.table({"scene": [ok, off]}))}
    assert found["scene/portals"].level is Level.WARN and found["scene/portals"].message.startswith("1 adits")
    assert found["scene/collars"].level is Level.WARN and "at 1 sites" in found["scene/collars"].message
    clean = run_scene_checks(pa.table({"scene": [ok]}))
    assert all(f.level is Level.PASS for f in clean)


def test_every_scene_element_is_of_the_published_schema():
    from jsonschema import Draft202012Validator

    schema = json.loads(
        (Path(__file__).resolve().parents[2] / "catalog/minetl/schemas/site_scene.schema.json").read_text()
    )
    (estimated,) = _run(_sites(), _features([]), _flags(shaft=True, adit=True, open_cut=True), orebody=True)
    collar = {"id": "main", "kind": "shaft", "x": 0.0, "y": 0.0, "z": 0.0, "basis": {"position": "model:t"}}
    projected = _with_dossier([collar, _adit("low", -8.0, 40.0)])
    for scene in (estimated, projected):
        errors = [e.message for e in Draft202012Validator(schema).iter_errors(scene)]
        assert not errors, errors[:3]
