"""The aerial photograph view (SPEC-IMAGERY section 3b): which catalogue item is read, the licence gate, the request,
cover, the records and the reuse of what is recorded. Offline: the service is a fake."""

from __future__ import annotations

import io
import json
import urllib.parse

import pytest

np = pytest.importorskip("numpy")
PIL = pytest.importorskip("PIL")
pytest.importorskip("rasterio")

from PIL import Image  # noqa: E402

from ama.imagery import aerial as ae  # noqa: E402
from ama.imagery import analysis as an  # noqa: E402

SITE = {"ama_id": "AMA-0000000001", "name": "Test reef", "lon": 144.5, "lat": -17.5}


def jpg(px: int, black_share: float = 0.0) -> bytes:
    a = np.full((px, px, 3), 120, dtype="uint8")
    a[: int(round(px * black_share)), :, :] = 0
    buf = io.BytesIO()
    Image.fromarray(a, "RGB").save(buf, "JPEG", quality=95)
    return buf.getvalue()


def row(oid, res, unit=2, product=3, platform=1, category=1, end=1_600_000_000_000):
    return {
        "objectid": oid,
        "name": f"item{oid}",
        "title": f"Item {oid}",
        "year": 2021,
        "capturestart": end,
        "captureend": end,
        "category": category,
        "product_type": product,
        "acq_platform": platform,
        "res_value": res,
        "res_unit": unit,
    }


class FakeService:
    def __init__(self, rows, image: bytes):
        self.rows, self.image, self.urls = rows, image, []

    def __call__(self, url: str) -> bytes:
        self.urls.append(url)
        if "/query?" in url:
            return json.dumps({"features": [{"attributes": r} for r in self.rows]}).encode()
        return self.image


@pytest.fixture
def acfg():
    return ae.config()


def test_satellite_fill_is_never_read_even_when_it_is_the_only_cover(acfg):
    assert ae.pick([row(1, 50, product=2, platform=2), row(2, 30, product=1, platform=2)], acfg) is None


def test_the_finest_aerial_photo_wins_then_the_newest(acfg):
    rows = [
        row(1, 25, end=1_700_000_000_000),
        row(2, 10, end=1_500_000_000_000),
        row(3, 10, end=1_600_000_000_000),
        row(4, 5, platform=2, product=2),
    ]
    assert ae.pick(rows, acfg)["objectid"] == 3


def test_units_are_read_and_coarse_or_overview_items_are_left_out(acfg):
    assert ae.res_m(row(1, 250, unit=1)) == pytest.approx(0.25)
    assert ae.res_m(row(1, 2, unit=3)) == 2.0
    assert ae.pick([row(1, 2, unit=3), row(2, 10, category=2)], acfg) is None


def test_the_gate_needs_both_analysis_and_redistribution(acfg):
    assert ae.admitted(acfg)
    assert not ae.admitted(acfg | {"redistribute": False})
    assert not ae.admitted(acfg | {"analysis": False})


def test_the_export_is_locked_to_the_chosen_item_in_the_sites_utm_zone(acfg, tmp_path):
    svc = FakeService([row(7, 10), row(8, 30, product=2, platform=2)], jpg(acfg["preview_px"]))
    rec = ae.aerial_site(
        SITE,
        acfg,
        ae.QldAerial(acfg, svc),
        ae.Store(tmp_path),
        False,
        {k: 0 for k in ("read", "reused", "declined", "none", "errors")},
    )
    q = urllib.parse.parse_qs(urllib.parse.urlparse(svc.urls[-1]).query)
    assert json.loads(q["mosaicRule"][0])["where"] == "objectid=7"
    assert (
        q["bboxSR"] == ["32755"]
        and q["format"] == ["jpg"]
        and q["size"] == [f"{acfg['preview_px']},{acfg['preview_px']}"]
    )
    assert rec["item_id"] == "objectid=7" and rec["gsd_m"] == pytest.approx(0.1) and rec["kind"] == "aerial"
    assert rec["licence"] == acfg["licence"] and "State of Queensland" in rec["attribution"]
    assert (tmp_path / rec["preview"]).read_bytes() == svc.image


def test_a_mostly_black_window_is_declined_and_not_asked_again(acfg, tmp_path):
    svc = FakeService([row(7, 10)], jpg(acfg["preview_px"], black_share=0.5))
    st = ae.capture([SITE], acfg, ae.QldAerial(acfg, svc), tmp_path)
    assert st["with_aerial"] == 0 and st["none"] == 1
    n = len(svc.urls)
    st = ae.capture([SITE], acfg, ae.QldAerial(acfg, svc), tmp_path)
    assert len(svc.urls) == n and st["declined"] == 1


def test_a_recorded_view_is_reused_without_a_request(acfg, tmp_path):
    svc = FakeService([row(7, 10)], jpg(acfg["preview_px"]))
    ae.capture([SITE], acfg, ae.QldAerial(acfg, svc), tmp_path)
    n = len(svc.urls)
    st = ae.capture([SITE], acfg, ae.QldAerial(acfg, svc), tmp_path)
    assert len(svc.urls) == n and st["reused"] == 1 and st["with_aerial"] == 1


def test_the_reading_sends_the_aerial_photo_and_prices_it_at_its_own_size(acfg, tmp_path):
    svc = FakeService([row(7, 10)], jpg(acfg["preview_px"]))
    rec = ae.aerial_site(
        SITE,
        acfg,
        ae.QldAerial(acfg, svc),
        ae.Store(tmp_path),
        False,
        {k: 0 for k in ("read", "reused", "declined", "none", "errors")},
    )
    cfg = an.load_config()
    small = jpg(256)
    chips = {
        "current": {
            "chip_id": "c",
            "preview_sha256": "x",
            "acquired_at": "2026-08-01",
            "platform": "sentinel-2c",
            "gsd_m": 10,
            "cloud_cover_chip": 0,
        },
        "aerial": rec,
    }
    params = an.request(cfg, SITE, chips, {"current": small, "aerial": svc.image}, "{}")
    texts = [b["text"] for b in params["messages"][0]["content"] if b["type"] == "text"]
    assert any(t.startswith("Aerial photograph:") and "0.1 m pixels" in t for t in texts)
    est = an.estimate(cfg, params, 256)
    assert est["image_tokens"] == an.image_tokens(256, 256) + an.image_tokens(acfg["preview_px"], acfg["preview_px"])
    assert an.jpeg_size(svc.image) == (acfg["preview_px"], acfg["preview_px"])
