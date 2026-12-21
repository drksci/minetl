"""Terrain views (docs/SPEC-IMAGERY.md section 3a): shading, the three elevation adapters against canned answers, the
choice of source per site, the licence gate and the records. No network. Needs the `imagery` group; skipped without it."""

from __future__ import annotations

import copy
import json
import math
import urllib.parse

import pytest

rasterio = pytest.importorskip("rasterio")
np = pytest.importorskip("numpy")

from rasterio.io import MemoryFile  # noqa: E402
from rasterio.transform import from_origin  # noqa: E402

from ama.imagery import capture as cap  # noqa: E402
from ama.imagery import terrain as ter  # noqa: E402
from ama.imagery.elevation import ArcGISImageDem, CogDem, FakeDem, Grid, WcsDem, utm_epsg  # noqa: E402

A = {"ama_id": "AMA-TERRAIN0001", "name": "Covered", "lon": 145.3, "lat": -17.3}  # inside the fake LiDAR survey
B = {"ama_id": "AMA-TERRAIN0002", "name": "Uncovered", "lon": 144.6, "lat": -16.1}  # outside it


def tiff(a, crs, transform, nodata=None) -> bytes:
    a = np.asarray(a, dtype="float32")
    with MemoryFile() as mem:
        with mem.open(
            driver="GTiff",
            width=a.shape[1],
            height=a.shape[0],
            count=1,
            dtype="float32",
            crs=crs,
            transform=transform,
            nodata=nodata,
        ) as d:
            d.write(a, 1)
        return mem.read()


def shaft_field(dx, dy):
    """A gentle slope, a shaft collar (a spoil ring with a hollow) at the centre and a pit 150 m east."""
    r = np.hypot(dx, dy)
    ring = 3.0 * np.exp(-(((r - 12) / 5) ** 2)) - 4.0 * np.exp(-((r / 4) ** 2))
    pit = -6.0 * np.exp(-((dx - 150) ** 2 + dy**2) / 30**2)
    return 300 + 0.02 * dx + ring + pit


# ---- shading -------------------------------------------------------------------------------------------------------


def test_flat_ground_is_lit_at_the_sine_of_the_altitude():
    z = np.full((20, 20), 100.0, dtype="float32")
    assert np.allclose(ter.hillshade(z, 5), math.sin(math.radians(45)), atol=1e-6)
    assert np.allclose(ter.multi_hillshade(z, 5), math.sin(math.radians(45)), atol=1e-6)


def test_ground_facing_the_north_west_light_is_brighter():
    c = np.arange(40, dtype="float32") * 5
    xx, yy = np.meshgrid(c, c)  # x east, rows south
    faces_west = 0.5 * xx  # rising to the east
    faces_east = -0.5 * xx
    faces_north = 0.5 * yy  # rising to the south
    flat = math.sin(math.radians(45))
    assert ter.hillshade(faces_west, 5).mean() > flat > ter.hillshade(faces_east, 5).mean()
    assert ter.hillshade(faces_north, 5).mean() > flat


def test_a_hollow_is_dark_on_its_north_west_wall_and_lit_on_its_south_east_wall():
    g = Grid(145.0, -17.0, 200, 1)
    w = FakeDem("f", {"res_m": 1}, lambda dx, dy: -5.0 * np.exp(-(dx**2 + dy**2) / 20**2)).window(145.0, -17.0, 200, 1)
    s = ter.hillshade(w.elev, 1)
    c = g.n // 2
    assert s[c - 12, c - 12] < s[c + 12, c + 12]  # north-west inner wall faces south-east: in shadow


def test_no_data_stays_no_data_and_previews_are_square_and_stable():
    z = np.full((64, 64), 10.0, dtype="float32")
    z[:8] = np.nan
    s = ter.hillshade(z, 5)
    assert np.isnan(s[:8]).all() and not np.isnan(s[8:]).any()
    a, b = ter.preview(s, 256, 88), ter.preview(s, 256, 88)
    assert a == b and a[:2] == b"\xff\xd8"
    from PIL import Image
    import io

    img = Image.open(io.BytesIO(a))
    assert img.size == (256, 256) and img.mode == "L"
    assert ter.cover(z) == 0.875 and ter.stats(z)["relief_m"] == 0.0


def test_grid_is_a_utm_square_snapped_to_whole_metres():
    assert utm_epsg(145.3, -17.3) == 32755 and utm_epsg(144.6, -16.1) == 32755 and utm_epsg(150.1, -30) == 32756
    g = Grid(145.3, -17.3, 2560, 5)
    left, bottom, right, top = g.bounds()
    assert g.n == 512 and right - left == top - bottom == 2560 and left == int(left)
    assert g.transform().a == 5


# ---- adapters ------------------------------------------------------------------------------------------------------

CAPS = b"""<?xml version="1.0"?><WCS_Capabilities xmlns="http://www.opengis.net/wcs" version="1.0.0">
<Service><name>WCS</name></Service><ContentMetadata><CoverageOfferingBrief><name>1</name><label>DEM_LiDAR_5m_2025</label>
</CoverageOfferingBrief></ContentMetadata></WCS_Capabilities>"""


def wcs_server(zero_outside=False):
    """A fake GA WCS: capabilities, and GetCoverage of a plane rising 0.1 m per metre east, in EPSG:4283."""
    calls = []

    def get(url):
        calls.append(url)
        q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query))
        if q["request"] == "GetCapabilities":
            return CAPS
        w, s, e, n = (float(v) for v in q["bbox"].split(","))
        W, H = int(q["width"]), int(q["height"])
        lon = w + (np.arange(W) + 0.5) * (e - w) / W
        z = np.tile(200 + 0.1 * (lon - 145.3) * 111_320 * math.cos(math.radians(17.3)), (H, 1))
        if zero_outside:
            z[:] = 0
        return tiff(z, "EPSG:4283", from_origin(w, n, (e - w) / W, (n - s) / H))

    return get, calls


def test_wcs_discovers_its_coverage_and_returns_the_window_on_the_utm_grid():
    get, calls = wcs_server()
    tcfg = ter.config()
    src = WcsDem("ga_lidar_5m", tcfg["sources"]["ga_lidar_5m"], get)
    w = src.window(A["lon"], A["lat"], 2560, 5)
    q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(calls[-1]).query))
    assert q["coverage"] == "1" and q["crs"] == "EPSG:4283" and q["format"] == "GeoTIFF" and q["version"] == "1.0.0"
    assert w.elev.shape == (512, 512) and w.grid.crs == "EPSG:32755" and ter.cover(w.elev) == 1.0
    assert w.item_id == "coverage=1" and (w.captured_start, w.captured_end) == ("2001", "2015") and w.native_res_m == 5
    row = w.elev[256]
    assert abs((row[-10] - row[10]) / ((502 - 10) * 5) - 0.1) < 0.005  # 0.1 m per metre east, through the warp
    src.window(B["lon"], B["lat"], 2560, 5)
    assert sum("GetCapabilities" in c for c in calls) == 1  # asked once per run


def test_wcs_zero_means_no_survey_here():
    get, _ = wcs_server(zero_outside=True)
    w = WcsDem("ga_lidar_5m", ter.config()["sources"]["ga_lidar_5m"], get).window(A["lon"], A["lat"], 2560, 5)
    assert ter.cover(w.elev) == 0.0


def arcgis_server(items):
    calls = []

    def get(url):
        calls.append(url)
        parts = urllib.parse.urlsplit(url)
        q = dict(urllib.parse.parse_qsl(parts.query))
        if parts.path.endswith("/query"):
            return json.dumps({"features": [{"attributes": i} for i in items]}).encode()
        left, bottom, right, top = (float(v) for v in q["bbox"].split(","))
        n = int(q["size"].split(",")[0])
        z = np.full((n, n), 412.5, dtype="float32")
        return tiff(
            z, f"EPSG:{q['imageSR']}", from_origin(left, top, (right - left) / n, (top - bottom) / n), nodata=-9999
        )

    return get, calls


QLD_ITEMS = [
    {"objectid": 7, "name": "SRTM", "res_value": 30, "category": 1, "captureend": 951_000_000_000},
    {
        "objectid": 11,
        "title": "Herberton 2010 1m",
        "res_value": 1,
        "category": 1,
        "capturestart": 1_262_304_000_000,
        "captureend": 1_267_401_600_000,
    },
    {
        "objectid": 23,
        "title": "Herberton 2019 0.5m",
        "res_value": 0.5,
        "category": 1,
        "capturestart": 1_546_300_800_000,
        "captureend": 1_551_398_400_000,
    },
    {"objectid": 24, "title": "overview", "res_value": 0.5, "category": 2, "captureend": 1_700_000_000_000},
]


def test_arcgis_picks_the_newest_lidar_item_and_locks_the_export_to_it():
    get, calls = arcgis_server(QLD_ITEMS)
    src = ArcGISImageDem("qld_dem_lidar", ter.config()["sources"]["qld_dem_lidar"], get)
    w = src.window(A["lon"], A["lat"], 2560, 5)
    q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(calls[-1]).query))
    assert json.loads(q["mosaicRule"])["where"] == "objectid=23" and q["imageSR"] == "32755" and q["size"] == "512,512"
    assert w.item_id == "objectid=23" and w.item_title == "Herberton 2019 0.5m" and w.native_res_m == 0.5
    assert (w.captured_start, w.captured_end) == ("2019-01-01", "2019-03-01")
    assert float(np.nanmean(w.elev)) == pytest.approx(412.5) and ter.cover(w.elev) == 1.0
    d = src.window(A["lon"], A["lat"], 640, 1, item=w.item)  # the detail reuses the item: no second query
    assert d.grid.n == 640 and sum("/query" in c for c in calls) == 1


def test_arcgis_with_only_srtm_at_the_point_has_no_lidar():
    get, calls = arcgis_server(QLD_ITEMS[:1])
    assert (
        ArcGISImageDem("qld_dem_lidar", ter.config()["sources"]["qld_dem_lidar"], get).window(
            A["lon"], A["lat"], 2560, 5
        )
        is None
    )
    assert len(calls) == 1 and "exportImage" not in calls[0]


def test_cog_reads_a_window_through_a_warped_vrt(tmp_path):
    p = tmp_path / "dem.tif"
    deg = 1 / 3600
    z = np.full((600, 600), 87.0, dtype="float32")
    p.write_bytes(tiff(z, "EPSG:4283", from_origin(145.2, -17.2, deg, deg), nodata=-3.4e38))
    cfg = copy.deepcopy(ter.config()["sources"]["ga_dem_h"]) | {"url": str(p)}
    w = CogDem("ga_dem_h", cfg, env={}).window(A["lon"], A["lat"], 2560, 5)
    assert w.grid.res_m == 30 and w.grid.n == 85 and float(np.nanmean(w.elev)) == pytest.approx(87.0)
    assert (w.captured_start, w.captured_end) == ("2000-02-11", "2000-02-22")


# ---- the licence gate and capture ------------------------------------------------------------------------------------


def test_the_gate_takes_the_non_commercial_queensland_dem_only_while_the_owner_has_it_on():
    tcfg = ter.config()
    assert tcfg["sources"]["qld_dem_lidar"]["licence"] == "CC-BY-NC-4.0"
    # owner, 2026-12-17: "1m lidar" (D89): on for analysis and the terrain views
    assert list(ter.sources_from(tcfg)) == ["qld_dem_lidar", "ga_lidar_5m", "ga_dem_h"]
    off = copy.deepcopy(tcfg)
    off["sources"]["qld_dem_lidar"] |= {"analysis": False}
    assert list(ter.sources_from(off)) == ["ga_lidar_5m", "ga_dem_h"]
    on = copy.deepcopy(tcfg)
    assert list(ter.sources_from(on)) == ["qld_dem_lidar", "ga_lidar_5m", "ga_dem_h"]
    on["use_fallback"] = False
    assert list(ter.sources_from(on)) == ["qld_dem_lidar", "ga_lidar_5m"]
    assert all("mapbox" not in json.dumps(s).lower() for s in tcfg["sources"].values())


def fakes(tcfg):
    lidar = FakeDem("ga_lidar_5m", tcfg["sources"]["ga_lidar_5m"], shaft_field, covers=lambda lon, lat: lon > 145.0)
    fallback = FakeDem("ga_dem_h", tcfg["sources"]["ga_dem_h"], lambda dx, dy: 300 + 0.02 * dx)
    return {"ga_lidar_5m": lidar, "ga_dem_h": fallback}


def test_capture_uses_lidar_where_it_covers_and_marks_the_rest_plainly(tmp_path):
    tcfg = ter.config()
    srcs = fakes(tcfg)
    st = ter.capture([A, B], tcfg, srcs, tmp_path, tmp_path / "cogs", log=lambda *_: None)
    assert (st["lidar"], st["fallback"], st["none"]) == (1, 1, 0)
    recs = {(r["ama_id"], r["selection"]): r for r in cap._jsonl(tmp_path / "terrain.jsonl")}
    assert set(recs) == {(A["ama_id"], "hillshade"), (A["ama_id"], "hillshade_detail"), (B["ama_id"], "hillshade")}
    full, detail, fb = (
        recs[(A["ama_id"], "hillshade")],
        recs[(A["ama_id"], "hillshade_detail")],
        recs[(B["ama_id"], "hillshade")],
    )
    for r in (full, detail, fb):
        for k in (
            "chip_id",
            "source_id",
            "dataset",
            "asset_hrefs",
            "captured_start",
            "captured_end",
            "gsd_m",
            "crs",
            "bounds",
            "licence",
            "attribution",
            "licence_evidence",
            "properties_hash",
            "sha256",
            "preview_sha256",
            "inputs_id",
            "render",
        ):
            assert r[k] not in (None, "", []), k
        assert (tmp_path / r["preview"]).exists() and (tmp_path / "cogs" / "terrain" / f"{r['sha256']}.tif").exists()
    assert full["lidar"] and not full["fallback"] and full["size_m"] == 2560 and full["width"] == 512
    assert (
        detail["size_m"] == 640
        and detail["width"] == 128
        and detail["render"]["method"] == "multidirectional_hillshade"
    )
    assert (
        full["relief_m"] > 50
        and not fb["lidar"]
        and fb["fallback"]
        and fb["gsd_m"] == 30
        and fb["licence"] == "CC-BY-4.0"
    )
    sites = {r["ama_id"]: r for r in cap._jsonl(tmp_path / "terrain_sites.jsonl")}
    assert sites[A["ama_id"]] == {
        "ama_id": A["ama_id"],
        "lidar": True,
        "source_id": "ga_lidar_5m",
        "tried": [{"source_id": "ga_lidar_5m", "outcome": "used", "cover": 1.0}],
    }
    assert not sites[B["ama_id"]]["lidar"] and sites[B["ama_id"]]["tried"][0]["outcome"] == "no_item"
    assert srcs["ga_lidar_5m"].requests == 2  # the 5 m detail is cut from the full window: one read per site


def test_reruns_read_nothing_and_are_byte_identical(tmp_path):
    tcfg = ter.config()
    ter.capture([A, B], tcfg, fakes(tcfg), tmp_path, log=lambda *_: None)
    before = {p.name: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}
    again = fakes(tcfg)
    st = ter.capture([A, B], tcfg, again, tmp_path, log=lambda *_: None)
    assert st["reused"] == 2 and again["ga_lidar_5m"].requests == 0 and again["ga_dem_h"].requests == 0
    fresh = fakes(tcfg)
    ter.capture([A, B], tcfg, fresh, tmp_path, refresh=True, log=lambda *_: None)
    after = {p.name: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}
    assert after == before


def test_a_failing_source_is_recorded_and_the_next_tried(tmp_path):
    tcfg = ter.config()
    srcs = fakes(tcfg)

    class Down:
        requests = 0

        def window(self, *a, **k):
            raise TimeoutError("upstream slow")

    srcs = {"ga_lidar_5m": Down(), "ga_dem_h": srcs["ga_dem_h"]}
    st = ter.capture([A], tcfg, srcs, tmp_path, log=lambda *_: None)
    row = cap._jsonl(tmp_path / "terrain_sites.jsonl")[0]
    assert st["errors"] == 1 and row["source_id"] == "ga_dem_h" and row["tried"][0]["outcome"] == "error"


def test_without_fallback_a_site_with_no_lidar_has_no_view_but_is_listed(tmp_path):
    tcfg = copy.deepcopy(ter.config()) | {"use_fallback": False}
    srcs = {"ga_lidar_5m": fakes(tcfg)["ga_lidar_5m"]}
    st = ter.capture([B], tcfg, srcs, tmp_path, log=lambda *_: None)
    assert st["none"] == 1 and cap._jsonl(tmp_path / "terrain.jsonl") == []
    assert cap._jsonl(tmp_path / "terrain_sites.jsonl")[0]["source_id"] is None
