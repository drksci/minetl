"""The Imagery section of a site page: which sites get it, what it says, and the chip files served (ama.imagery.display).

The fixture under tests/fixtures/imagery/display/ is synthetic: drawn images marked as such, and a reading written by
hand in the shape scripts/imagery_analyse.py keeps. No model is called.
"""
from __future__ import annotations

import json
import re
import shutil

import pytest

from ama import config, pages
from ama.imagery import display

FIXTURE = config.ROOT / "tests" / "fixtures" / "imagery" / "display"
A = "AMA-AV7MT7WMSC"
SRC = re.compile(r"^imagery/[A-Za-z0-9_-]+/[A-Za-z0-9_.-]+\.(jpg|png)$")   # as the renderer's assetPath


@pytest.fixture
def root(tmp_path):
    shutil.copytree(FIXTURE, tmp_path / "imagery")
    return tmp_path / "imagery"


def test_a_site_with_a_reading_of_its_current_chips_is_loaded():
    got = display.load(FIXTURE)
    assert list(got) == [A] and set(got[A]["chips"]) == {"current", "earliest"}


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
    assert [i["caption"].split(":")[0] for i in figs["items"]] == ["Recent", "Early"]
    for i in figs["items"]:
        assert SRC.match(i["src"]) and "VULCAN TIN" in i["alt"] and i["credit"] and i["width"] == i["height"] == 256
    assert reading["label"] == "AI reading" and reading["text"] and "claude-haiku-5-5" in reading["basis"]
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
