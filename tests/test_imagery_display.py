"""The Imagery section of a site page: which sites get it, what it says, and the chip files served (ama.imagery.display).

The fixture under tests/fixtures/imagery/display/ is synthetic: drawn images marked as such, terrain views that the
real capture code (ama.imagery.terrain) draws from a made-up ground surface (`terrain_fixture` below; a test checks the
committed files are what it writes), and a reading written by hand in the shape scripts/imagery_analyse.py keeps. No
model is called.
"""
from __future__ import annotations

import json
import re
import shutil

import pytest

import numpy as np

from ama import config, pages
from ama.imagery import display
from ama.imagery import terrain as ter
from ama.imagery.elevation import FakeDem

FIXTURE = config.ROOT / "tests" / "fixtures" / "imagery" / "display"
A = "AMA-AV7MT7WMSC"
SRC = re.compile(r"^imagery/[A-Za-z0-9_-]+/[A-Za-z0-9_.-]+\.(jpg|png)$")   # as the renderer's assetPath


SITE = {"ama_id": A, "name": "VULCAN TIN", "lon": 145.196235, "lat": -17.426785}
SYNTHETIC = {"label": "Synthetic ground surface drawn for this fixture", "publisher": "synthetic, not survey data",
             "licence": "none (synthetic)", "attribution": "Synthetic test surface drawn for this fixture; not survey data",
             "licence_evidence": "not_applicable", "lidar": True, "res_m": 5, "captured": {"start": "2019", "end": "2019"}}


def _bump(dx, dy, x, y, r, h):
    return h * np.exp(-((dx - x) ** 2 + (dy - y) ** 2) / r ** 2)


def surface(dx, dy):
    """A made-up hillside: a ridge running north-west, a creek, a track, a waste dump at the centre with a shaft just
    south-east of it, and a line of smaller shafts, each a hollow in a ring of spoil, along a reef to the south-west."""
    z = 320 + 0.012 * dx - 0.008 * dy + 45 * np.exp(-(((0.6 * dx + 0.8 * dy) + 150) / 520) ** 2)
    z += 9 * np.sin(dx / 260 + np.cos(dy / 300)) * np.cos(dy / 340)                             # spurs and gullies
    z -= 14 * np.exp(-((dx + 0.25 * dy + 850 + 40 * np.sin(dy / 160)) / 55) ** 2)             # the creek
    z -= 0.8 * np.exp(-((dy - 0.35 * dx - 12) / 4) ** 2)                                       # the track, a shallow cut
    z += _bump(dx, dy, 0, 0, 28, 7)                                                            # the dump
    for x, y, r in ((40, -30, 5), (-60, -45, 4), (-130, -95, 4), (-200, -150, 4), (-270, -200, 4)):
        z += _bump(dx, dy, x, y, 2.4 * r, 1.6) - _bump(dx, dy, x, y, r, 4.5)                    # ring of spoil, shaft hollow
    return z


def terrain_fixture(dst):
    """The fixture's terrain views, drawn by the capture code from `surface` as if it were a 5 m LiDAR model."""
    tcfg = ter.config()
    tcfg["sources"] = {"synthetic_lidar": SYNTHETIC}
    ter.capture([SITE], tcfg, {"synthetic_lidar": FakeDem("synthetic_lidar", SYNTHETIC, surface)}, dst, log=lambda *_: None)
    return dst


@pytest.fixture
def root(tmp_path):
    shutil.copytree(FIXTURE, tmp_path / "imagery")
    return tmp_path / "imagery"


def test_a_site_with_a_reading_of_its_current_chips_is_loaded():
    got = display.load(FIXTURE)
    assert list(got) == [A] and set(got[A]["chips"]) == {"current", "earliest", "hillshade", "hillshade_detail"}


def test_the_terrain_fixture_is_what_the_capture_writes(tmp_path):
    got = terrain_fixture(tmp_path)
    want = FIXTURE / "synthetic"
    assert (got / "terrain.jsonl").read_text() == (want / "terrain.jsonl").read_text()
    for v in ter.VIEWS:
        assert (got / "previews" / A / f"{v}.jpg").read_bytes() == (want / "previews" / A / f"{v}.jpg").read_bytes()


def test_a_redrawn_terrain_view_hides_the_old_reading(root):
    rows = [json.loads(line) for line in (root / "synthetic" / "terrain.jsonl").read_text().splitlines()]
    rows[0]["preview_sha256"] = "0" * 64
    (root / "synthetic" / "terrain.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    assert display.load(root) == {}


def test_a_reading_of_replaced_chips_is_left_out(root):
    chips = [json.loads(line) for line in (root / "synthetic" / "chips.jsonl").read_text().splitlines()]
    chips[0]["preview_sha256"] = "0" * 64      # a newer capture replaced the recent chip; the reading was of the old one
    (root / "synthetic" / "chips.jsonl").write_text("".join(json.dumps(c) + "\n" for c in chips))
    assert display.load(root) == {}


def test_no_records_no_section(tmp_path):
    (tmp_path / "selections").mkdir()
    assert display.load(tmp_path) == {}


def test_the_section_marks_the_reading_and_credits_the_images():
    sec = display.section(display.load(FIXTURE)[A], "VULCAN TIN")
    assert sec["id"] == "imagery" and [b["t"] for b in sec["blocks"]] == ["figures", "inferred"]
    figs, reading = sec["blocks"]
    assert [i["caption"].split(":")[0] for i in figs["items"]] == ["Recent", "Early", "Terrain", "Terrain detail"]
    for i in figs["items"]:
        assert SRC.match(i["src"]) and "VULCAN TIN" in i["alt"] and i["credit"] and i["width"] == i["height"] == 256
    t = figs["items"][2]
    assert t["caption"] == ("Terrain: hillshade of the LiDAR-derived 5 m elevation model (synthetic, not survey data), "
                            "surveyed 2019")
    assert t["alt"].startswith("Terrain view: a hillshade of the ground surface") and "not survey data" in t["credit"]
    assert figs["note"].endswith("The terrain detail is the central 640 m, lit from four directions with the relief "
                                 "exaggerated twice.")
    assert reading["terrain"].endswith("(read from the LiDAR ground model).")
    assert reading["label"] == "AI reading" and reading["text"] and "claude-opus-5-5" in reading["basis"]
    assert "16 Dec 2026" in reading["basis"] and reading["confidence"].startswith("Medium")
    assert "nothing about safety, access" in reading["note"]
    assert [r[0] for r in reading["rows"]] == list(display.FEATURE_LABELS.values())
    assert any(r[1] == "Not visible at this resolution" for r in reading["rows"])


def test_dates_and_platforms_read_plainly():
    assert display.day("1988-07-02T23:40:12Z") == "2 Jul 1988"
    assert display.platform("sentinel-2b") == "Sentinel-2B" and display.platform("landsat-5") == "Landsat 5"


def test_chip_files_are_copied_by_content_and_strays_removed(root, tmp_path):
    entries = display.load(root)
    out = tmp_path / "public" / "dossier-ama-assets"
    stray = out / "imagery" / "AMA-OLD" / "current-000000000000.jpg"
    stray.parent.mkdir(parents=True)
    stray.write_bytes(b"old")
    files = display.copy_assets(entries, out)
    assert [f.relative_to(out).as_posix() for f in files] == sorted(
        display.asset_path(c) for c in entries[A]["chips"].values())
    assert all(f.read_bytes() == (root / "synthetic" / c["preview"]).read_bytes()
               for f, c in zip(files, sorted(entries[A]["chips"].values(), key=display.asset_path)))
    assert not stray.exists() and not stray.parent.exists()


def test_the_chips_are_cached_for_good_only_when_there_are_some():
    with_chips = pages.headers("dossier-ama", "dossier-ama-assets", [], imagery=True)
    assert "/dossier-ama-assets/imagery/*\n  Cache-Control: public, max-age=31536000, immutable" in with_chips
    assert "imagery" not in pages.headers("dossier-ama", "dossier-ama-assets", [])


def test_a_site_without_lidar_says_so_under_its_terrain_view():
    e = display.load(FIXTURE)[A]
    t = dict(e["chips"]["hillshade"], lidar=False, fallback=True, gsd_m=30.0, publisher="Geoscience Australia")
    e = dict(e, chips={k: v for k, v in e["chips"].items() if k != "hillshade_detail"} | {"hillshade": t})
    figs, reading = display.section(e, "VULCAN TIN")["blocks"]
    assert figs["items"][-1]["caption"] == ("Terrain: hillshade of the national 30 m elevation model, no LiDAR here: "
                                            "landform only (Geoscience Australia), surveyed 2019")
    assert "terrain detail" not in figs["note"]


def test_a_site_with_no_terrain_view_has_no_ground_surface_line():
    e = display.load(FIXTURE)[A]
    e = dict(e, chips={k: v for k, v in e["chips"].items() if k in ("current", "earliest")})
    figs, reading = display.section(e, "VULCAN TIN")["blocks"]
    assert len(figs["items"]) == 2 and reading["terrain"] == ""
