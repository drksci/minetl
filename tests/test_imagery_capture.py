"""Imagery capture: the port, the stac_cog adapter and capture (docs/SPEC-IMAGERY.md section 6), against fixtures:
no network. Needs the `imagery` dependency group (uv sync --group imagery); skipped without it."""

from __future__ import annotations

import copy
import json
import pathlib
from datetime import date

import pytest

rasterio = pytest.importorskip("rasterio")
np = pytest.importorskip("numpy")

from ama.imagery import capture as cap  # noqa: E402
from ama.imagery.port import FakeSource, Scene  # noqa: E402
from ama.imagery.stac_cog import StacCogSource, rewrite  # noqa: E402

FIX = pathlib.Path(__file__).parent / "fixtures" / "imagery"

SITE = {"ama_id": "AMA-FIXTURE0001", "name": "Fixture", "lon": 145.4, "lat": -17.1}
CODES = {"nodata": [0], "clear": [1, 4, 5], "cloud": [2, 3]}


def _scene(item_id, when, collection="ga_s2bm_ard_3", gsd=10.0, cloud=5.0, source="dea_s2_ard"):
    return Scene(
        source_id=source,
        collection=collection,
        item_id=item_id,
        item_href=f"https://stac.example/items/{item_id}",
        acquired_at=when,
        platform="fixture",
        instrument="fixture",
        gsd_m=gsd,
        cloud_cover=cloud,
        bounds=(144.9, -17.6, 145.9, -16.6),
        assets={b: f"/fixture/{item_id}/{b}.tif" for b in cap.BANDS},
        properties_hash=f"hash-{item_id}",
    )


def _pixels(cloudy: set[str]):
    def px(scene, band, shape):
        if band == "mask":
            return np.full(shape, 2 if scene.item_id in cloudy else 1, dtype="int16")
        base = {"red": 900, "green": 700, "blue": 500}[band]
        yy, xx = np.mgrid[0 : shape[0], 0 : shape[1]]
        return (base + (yy * 7 + xx * 3) % 400).astype("int16")

    return px


def _cfg():
    c = copy.deepcopy(cap.load_config())
    c["chip"]["concurrency"] = 2
    return c


def _fakes(cloudy=frozenset({"s2-new-cloudy"})):
    s2 = FakeSource(
        "dea_s2_ard",
        [
            _scene("s2-new-cloudy", "2026-11-30T00:10:00Z"),
            _scene("s2-clear", "2026-10-02T00:10:00Z"),
            _scene("s2-old", "2025-06-01T00:10:00Z"),
        ],
        _pixels(set(cloudy)),
    )
    ls = FakeSource(
        "dea_landsat_ard",
        [
            _scene("ls5-1988", "1988-07-12T23:40:00Z", "ga_ls5t_ard_3", 30.0, 10.0, "dea_landsat_ard"),
            _scene("ls5-1990", "1990-07-12T23:40:00Z", "ga_ls5t_ard_3", 30.0, 10.0, "dea_landsat_ard"),
        ],
        _pixels(set(cloudy)),
    )
    return {"dea_s2_ard": s2, "dea_landsat_ard": ls}


def test_capture_picks_newest_clear_and_oldest_clear_with_full_provenance(tmp_path):
    srcs = _fakes()
    run = cap.capture(
        [SITE], _cfg(), srcs, date(2026, 12, 16), tmp_path / "out", tmp_path / "cogs", log=lambda *_: None
    )
    recs = {r["selection"]: r for r in cap._jsonl(tmp_path / "out" / "chips.jsonl")}
    assert recs["current"]["item_id"] == "s2-clear"  # the newer scene is cloudy over the chip
    assert recs["earliest"]["item_id"] == "ls5-1988"
    for r in recs.values():
        for col in (
            "chip_id",
            "ama_id",
            "source_id",
            "collection",
            "item_id",
            "item_href",
            "asset_hrefs",
            "acquired_at",
            "platform",
            "instrument",
            "processing_level",
            "bands",
            "gsd_m",
            "crs",
            "bounds",
            "width",
            "height",
            "cloud_cover_scene",
            "cloud_cover_chip",
            "selection",
            "licence",
            "attribution",
            "licence_evidence",
            "properties_hash",
            "sha256",
            "bytes",
            "analysis_id",
            "inputs_id",
        ):
            assert r[col] not in (None, "", []), col
        w, s, e, n = r["bounds_lonlat"]
        assert w < SITE["lon"] < e and s < SITE["lat"] < n
        assert r["licence"] == "CC-BY-4.0" and r["chip_id"] == f"ama://artifact/sha256/{r['sha256']}"
        cog = (tmp_path / "cogs" / r["collection"] / f"{r['sha256']}.tif").read_bytes()
        with rasterio.io.MemoryFile(cog) as m, m.open() as ds:
            assert ds.crs.to_string() == r["crs"] and ds.count == 4 and ds.width == r["width"]
        assert (tmp_path / "out" / r["preview"]).read_bytes()[:2] == b"\xff\xd8"
    assert recs["current"]["width"] == 256 and recs["earliest"]["width"] == 85  # 2,560 m at 10 m and at 30 m
    # one search per cell and capture, never per site
    assert srcs["dea_s2_ard"].searches == 1 and srcs["dea_landsat_ard"].searches == 1
    assert run["roles"]["current"]["captured"] == 1
    scenes = cap._jsonl(tmp_path / "out" / "scenes.jsonl")
    assert {s["item_id"] for s in scenes} >= {"s2-new-cloudy", "s2-clear", "ls5-1988"}


def test_rerun_with_unchanged_provider_records_reads_nothing_and_changes_nothing(tmp_path):
    out = tmp_path / "out"
    cap.capture([SITE], _cfg(), _fakes(), date(2026, 12, 16), out, None, log=lambda *_: None)
    before = {p.relative_to(out): p.read_bytes() for p in out.rglob("*") if p.is_file() and p.name != "run.json"}
    srcs = _fakes()
    run = cap.capture([SITE], _cfg(), srcs, date(2026, 12, 16), out, None, log=lambda *_: None)
    after = {p.relative_to(out): p.read_bytes() for p in out.rglob("*") if p.is_file() and p.name != "run.json"}
    assert before == after
    assert srcs["dea_s2_ard"].reads == 0 and srcs["dea_landsat_ard"].reads == 0
    assert run["roles"]["current"]["reused"] == 1


def test_capture_is_deterministic(tmp_path):
    for d in ("a", "b"):
        cap.capture([SITE], _cfg(), _fakes(), date(2026, 12, 16), tmp_path / d, None, log=lambda *_: None)
    files = sorted(p.relative_to(tmp_path / "a") for p in (tmp_path / "a").rglob("*") if p.is_file())
    assert files and all((tmp_path / "a" / f).read_bytes() == (tmp_path / "b" / f).read_bytes() for f in files)


def test_no_clear_scene_is_reported_not_invented(tmp_path):
    srcs = _fakes(cloudy=frozenset({"s2-new-cloudy", "s2-clear", "s2-old", "ls5-1988", "ls5-1990"}))
    run = cap.capture([SITE], _cfg(), srcs, date(2026, 12, 16), tmp_path, None, log=lambda *_: None)
    assert run["roles"]["current"]["none_clear"] == 1 and not cap._jsonl(tmp_path / "chips.jsonl")


def test_licence_gate_and_no_mapbox():
    cfg = _cfg()
    assert not any("mapbox" in k.lower() or "mapbox" in json.dumps(v).lower() for k, v in cfg["sources"].items())
    cfg["sources"]["dea_s2_ard"]["redistribute"] = False
    cfg["sources"]["dea_landsat_ard"]["analysis"] = False
    assert cap.sources_from(cfg) == {}
    assert set(cap.sources_from(cap.load_config())) == {"dea_s2_ard", "dea_landsat_ard"}


# --- the stac_cog adapter against a STAC item fixture and local GeoTIFFs ----------------------------------------------


def _write_tif(path, arr, crs="EPSG:32755", origin=(300000.0, 8120000.0), res=10.0):
    from rasterio.transform import from_origin

    with rasterio.open(
        path,
        "w",
        driver="GTiff",
        width=arr.shape[1],
        height=arr.shape[0],
        count=1,
        dtype=arr.dtype,
        crs=crs,
        transform=from_origin(origin[0], origin[1], res, res),
        tiled=True,
        blockxsize=256,
        blockysize=256,
    ) as d:
        d.write(arr, 1)


class _FakeSearch:
    def __init__(self, items):
        self._items = items

    def items_as_dicts(self):
        return iter(self._items)


class _FakeClient:
    def __init__(self, items):
        self.items, self.calls = items, []

    def search(self, **kw):
        self.calls.append(kw)
        return _FakeSearch(self.items)


@pytest.fixture
def stac(tmp_path):
    """A STAC item fixture whose assets are local GeoTIFFs over the fixture site (mask at 20 m, as a coarser band)."""
    from rasterio.warp import transform as warp

    xs, ys = warp("EPSG:4326", "EPSG:32755", [SITE["lon"]], [SITE["lat"]])
    origin = (xs[0] - 5000.0, ys[0] + 5000.0)
    yy, xx = np.mgrid[0:1000, 0:1000]
    for band, base in (("nbart_red", 900), ("nbart_green", 700), ("nbart_blue", 500)):
        _write_tif(tmp_path / f"{band}.tif", (base + (yy + xx) % 300).astype("int16"), origin=origin)
    _write_tif(tmp_path / "oa_fmask.tif", np.ones((500, 500), dtype="uint8"), origin=origin, res=20.0)
    item = json.loads((FIX / "dea_s2_item.json").read_text())
    for a in item["assets"].values():
        a["href"] = a["href"].replace("s3://dea-public-data/fixture/", "file-fixture:")
    cfg = copy.deepcopy(cap.load_config()["sources"]["dea_s2_ard"])
    cfg["href_rewrite"] = {"file-fixture:": f"{tmp_path}/"}
    return StacCogSource("dea_s2_ard", cfg, client=_FakeClient([item, {**item, "id": "no-mask", "assets": {}}])), item


def test_stac_scene_parsing_and_href_rewrite(stac):
    src, item = stac
    scenes = list(src.search((145.3, -17.2, 145.5, -17.0), date(2025, 1, 1), date(2026, 12, 16)))
    assert [s.item_id for s in scenes] == ["fixture-s2-item-0001"]  # the item missing its bands is skipped
    s = scenes[0]
    assert s.cloud_cover == 3.2 and s.gsd_m == 10.0 and s.platform == "sentinel-2b" and s.instrument == "msi"
    assert s.item_href.endswith("/items/fixture-s2-item-0001") and s.assets["mask"].endswith("oa_fmask.tif")
    call = src.client().calls[0]
    assert call["collections"] == ["ga_s2am_ard_3", "ga_s2bm_ard_3", "ga_s2cm_ard_3"]
    assert call["datetime"] == "2025-01-01T00:00:00Z/2026-12-16T23:59:59Z"
    assert (
        rewrite("s3://dea-public-data/a/b.tif", {"s3://dea-public-data/": "https://data.dea.ga.gov.au/"})
        == "https://data.dea.ga.gov.au/a/b.tif"
    )


@pytest.mark.parametrize("kind", ["fake", "stac_cog"])
def test_adapter_contract(kind, stac):
    """Both adapters: search yields Scenes, read yields a 4-band COG of the chip size, in the scene's CRS, around the site."""
    if kind == "fake":
        src = _fakes()["dea_s2_ard"]
        bbox = (145.3, -17.2, 145.5, -17.0)
    else:
        src, _ = stac
        bbox = (145.3, -17.2, 145.5, -17.0)
    scenes = list(src.search(bbox, date(2025, 1, 1), date(2026, 12, 16)))
    assert scenes and all(isinstance(s, Scene) for s in scenes)
    cog = src.read(scenes[0], (SITE["lon"], SITE["lat"]), 2560, cap.BANDS)
    st = cap.chip_stats(cog, CODES)
    assert st["width"] == st["height"] == 256 and st["crs"] == "EPSG:32755"
    w, s, e, n = st["bounds_lonlat"]
    assert w < SITE["lon"] < e and s < SITE["lat"] < n
    with rasterio.io.MemoryFile(cog) as m, m.open() as ds:
        assert ds.count == 4 and ds.descriptions[-1] == "mask"
        assert ds.profile.get("tiled") and ds.read(4).min() >= 0
