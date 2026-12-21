"""Aerial photograph views for a selection (docs/SPEC-IMAGERY.md section 3b): per site, one true-colour orthophoto from
Queensland's Latest State Program, at the finest aerial capture over the site, so a reading can see headframes,
structures, dumps and shaft collars that 10 m satellite pixels cannot.

    uv run --group imagery python -m ama.imagery.aerial --selection qld-tsv-cooktown [--limit N] [--refresh]

The service mosaics many captures. Per site the catalogue is asked which items cover the point, and only aerial
orthophotos are kept: `product_types` (ortho aerial RGB, true ortho), no satellite platform (the service fills gaps with
Planet scenes that are all rights reserved, so they are never read), pixels no coarser than `max_res_m`. The finest
item wins, then the newest. `exportImage` is locked to that item, so the pixels are the ones whose provenance is
recorded. A window less than `min_cover` covered (black, no data) is declined and recorded, so it is not asked again.

Writes under data/imagery/<selection>/: `aerial.jsonl` (one provenance record per site: item, title, capture dates,
pixel size, the exact request, licence, cover), `aerial_checks.jsonl` (what the service answered per site and inputs),
`previews/<ama_id>/aerial.jpg` and `aerial_run.json`. Deterministic: no clock; equal provider answers give equal files.
"""

from __future__ import annotations

import argparse
import concurrent.futures as cf
import hashlib
import io
import json
import pathlib
import urllib.parse

from . import capture as cap
from .elevation import Grid, _hash, _iso_day, http_get

ANALYSIS_ID = "ama.imagery.aerial/1"
VIEW = "aerial"
UNIT_M = {1: 0.001, 2: 0.01, 3: 1.0}  # the service's res_unit domain: millimetre, centimetre, metre


def config() -> dict:
    return cap.load_config()["aerial"]


def admitted(acfg: dict) -> bool:
    """The licence gate: read and shown only while both analysis and redistribution are on (D85, D90)."""
    return bool(acfg.get("analysis") and acfg.get("redistribute"))


def inputs_id(acfg: dict) -> str:
    doc = {k: v for k, v in acfg.items() if k not in ("concurrency",)}
    return hashlib.sha256(json.dumps(doc, sort_keys=True).encode()).hexdigest()[:16]


def res_m(row: dict) -> float | None:
    v, u = row.get("res_value"), row.get("res_unit")
    if v in (None, "") or u not in UNIT_M:
        return None
    return float(v) * UNIT_M[u]


def pick(rows: list[dict], acfg: dict) -> dict | None:
    """The item to read: an aerial orthophoto (never a satellite scene), primary, no coarser than `max_res_m`; the
    finest first, then the newest capture, then the lowest id."""
    keep = []
    for r in rows:
        m = res_m(r)
        if (
            r.get("category") in (None, 1)
            and r.get("product_type") in acfg["product_types"]
            and r.get("acq_platform") not in acfg["exclude_platforms"]
            and m is not None
            and m <= acfg["max_res_m"]
        ):
            keep.append(r | {"_res_m": m})
    if not keep:
        return None
    return sorted(keep, key=lambda r: (r["_res_m"], -(r.get("captureend") or 0), r["objectid"]))[0]


class QldAerial:
    def __init__(self, acfg: dict, get=http_get):
        self.cfg, self.get = acfg, get
        self.requests = 0

    def _url(self, op: str, **params) -> str:
        return f"{self.cfg['url'].rstrip('/')}/{op}?" + urllib.parse.urlencode(params)

    def items_at(self, lon: float, lat: float) -> list[dict]:
        url = self._url(
            "query",
            geometry=f"{lon},{lat}",
            geometryType="esriGeometryPoint",
            inSR=4326,
            spatialRel="esriSpatialRelIntersects",
            where="1=1",
            returnGeometry="false",
            f="json",
            outFields="objectid,name,title,year,capturestart,captureend,category,product_type,acq_platform,res_value,res_unit",
        )
        self.requests += 1
        return [f.get("attributes", {}) for f in json.loads(self.get(url)).get("features", [])]

    def image(self, lon: float, lat: float, item: dict) -> tuple[bytes, str, Grid]:
        """The item's pixels over the site's square as a JPEG, in the site's UTM zone, north up."""
        px = self.cfg["preview_px"]
        grid = Grid(lon, lat, self.cfg["size_m"], self.cfg["size_m"] / px)
        left, bottom, right, top = grid.bounds()
        rule = {
            "mosaicMethod": "esriMosaicAttribute",
            "sortField": "ZOrder",
            "where": f"objectid={int(item['objectid'])}",
        }
        url = self._url(
            "exportImage",
            bbox=f"{left},{bottom},{right},{top}",
            bboxSR=grid.epsg,
            imageSR=grid.epsg,
            size=f"{px},{px}",
            format="jpg",
            compressionQuality=self.cfg["preview_quality"],
            interpolation="RSP_BilinearInterpolation",
            mosaicRule=json.dumps(rule, separators=(",", ":")),
            f="image",
        )
        self.requests += 1
        return self.get(url), url, grid


def cover(jpg: bytes) -> float:
    """Share of the image that holds pixels (not the black of no data): near-black in all three bands is no data."""
    import numpy as np
    from PIL import Image

    a = np.asarray(Image.open(io.BytesIO(jpg)).convert("RGB")).astype("int16")
    return float(np.round(1 - (a.max(axis=2) <= 6).mean(), 4)) if a.size else 0.0


def _record(
    site: dict,
    item: dict,
    jpg: bytes,
    url: str,
    grid: Grid,
    cov: float,
    acfg: dict,
    pv: pathlib.Path,
    root: pathlib.Path,
) -> dict:
    from rasterio.warp import transform_bounds

    sha = hashlib.sha256(jpg).hexdigest()
    b = grid.bounds()
    start, end = _iso_day(item.get("capturestart")), _iso_day(item.get("captureend"))
    return {
        "chip_id": f"ama://artifact/sha256/{sha}",
        "ama_id": site["ama_id"],
        "selection": VIEW,
        "kind": "aerial",
        "source_id": "qld_aerial",
        "dataset": acfg["label"],
        "publisher": acfg["publisher"],
        "item_id": f"objectid={item['objectid']}",
        "item_name": str(item.get("name") or ""),
        "item_title": str(item.get("title") or item.get("name") or ""),
        "asset_hrefs": [url],
        "captured_start": start,
        "captured_end": end,
        "acquired_at": end or start or str(item.get("year") or ""),
        "platform": "aeroplane" if item.get("acq_platform") == 1 else "aerial",
        "gsd_m": item["_res_m"],
        "view_res_m": grid.res_m,
        "size_m": grid.n * grid.res_m,
        "crs": grid.crs,
        "bounds": [round(v, 3) for v in b],
        "bounds_lonlat": [round(v, 6) for v in transform_bounds(grid.crs, "EPSG:4326", *b)],
        "width": grid.n,
        "height": grid.n,
        "cover_share": cov,
        "licence": acfg["licence"],
        "attribution": acfg["attribution"],
        "licence_evidence": acfg["licence_evidence"],
        "properties_hash": _hash({k: v for k, v in item.items() if k != "_res_m"}),
        "sha256": sha,
        "bytes": len(jpg),
        "preview": pv.relative_to(root).as_posix(),
        "preview_sha256": sha,
        "analysis_id": ANALYSIS_ID,
        "inputs_id": inputs_id(acfg),
    }


class Store:
    def __init__(self, root: pathlib.Path):
        self.root = root
        self.records = {r["ama_id"]: r for r in cap._jsonl(root / "aerial.jsonl")}
        self.checks = {(c["ama_id"], c["inputs_id"]): c for c in cap._jsonl(root / "aerial_checks.jsonl")}

    def save(self) -> None:
        cap._write_jsonl(self.root / "aerial.jsonl", [self.records[k] for k in sorted(self.records)])
        cap._write_jsonl(self.root / "aerial_checks.jsonl", [self.checks[k] for k in sorted(self.checks)])


def aerial_site(site: dict, acfg: dict, src: QldAerial, store: Store, refresh: bool, st: dict) -> dict | None:
    """The view for one site, or None; reads nothing when its view is current or the service had nothing last time."""
    iid, key = inputs_id(acfg), (site["ama_id"], inputs_id(acfg))
    old = store.records.get(site["ama_id"])
    if not refresh and old and old["inputs_id"] == iid and (store.root / old["preview"]).exists():
        st["reused"] += 1
        return old
    chk = store.checks.get(key)
    if not refresh and chk and not chk["accepted"]:
        st["declined"] += 1
        return None
    try:
        item = pick(src.items_at(site["lon"], site["lat"]), acfg)
        if item is None:
            store.checks[key] = {"ama_id": site["ama_id"], "inputs_id": iid, "accepted": False, "outcome": "no_item"}
            st["none"] += 1
            return None
        jpg, url, grid = src.image(site["lon"], site["lat"], item)
    except Exception as e:  # noqa: BLE001 -- recorded in the run; the site is asked again next time
        st["errors"] += 1
        st.setdefault("error_samples", []).append(f"{type(e).__name__}: {str(e)[:120]}")
        return None
    cov = cover(jpg)
    ok = cov >= acfg["min_cover"]
    store.checks[key] = {
        "ama_id": site["ama_id"],
        "inputs_id": iid,
        "accepted": ok,
        "outcome": "used" if ok else "no_coverage",
        "cover": cov,
        "item_id": f"objectid={item['objectid']}",
    }
    if not ok:
        st["none"] += 1
        return None
    pv = store.root / "previews" / site["ama_id"] / f"{VIEW}.jpg"
    pv.parent.mkdir(parents=True, exist_ok=True)
    pv.write_bytes(jpg)
    st["read"] += 1
    return _record(site, item, jpg, url, grid, cov, acfg, pv, store.root)


def capture(sites: list[dict], acfg: dict, src: QldAerial, root: pathlib.Path, refresh: bool = False) -> dict:
    store = Store(root)
    st = {"sites": len(sites), "read": 0, "reused": 0, "declined": 0, "none": 0, "errors": 0}
    with cf.ThreadPoolExecutor(max_workers=acfg.get("concurrency", 1)) as pool:
        jobs = {
            pool.submit(aerial_site, s, acfg, src, store, refresh, local): (s, local)
            for s, local in [(s, {k: 0 for k in st if k != "sites"}) for s in sites]
        }
        for fut in cf.as_completed(jobs):
            (s, local), rec = jobs[fut], fut.result()
            for k, v in local.items():
                st[k] = st.get(k, 0) + v if not isinstance(v, list) else st.get(k, []) + v
            if rec is not None:
                store.records[s["ama_id"]] = rec
            elif s["ama_id"] in store.records and store.records[s["ama_id"]]["inputs_id"] != inputs_id(acfg):
                store.records.pop(s["ama_id"])
    store.save()
    st["requests"] = src.requests
    st["with_aerial"] = len(store.records)
    st["error_samples"] = st.get("error_samples", [])[:5]
    (root / "aerial_run.json").write_text(json.dumps(st, indent=1, sort_keys=True) + "\n")
    return st


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="ama.imagery.aerial", description=__doc__.split("\n\n")[0])
    ap.add_argument("--selection", default="qld-tsv-cooktown")
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--refresh", action="store_true", help="read every site again, ignoring what is recorded")
    a = ap.parse_args(argv)
    acfg = config()
    if not admitted(acfg):
        print("aerial: not admitted by the licence gate (analysis and redistribute must both be on); nothing read")
        return 0
    sites = cap.site_rows(a.selection, a.limit)
    st = capture(sites, acfg, QldAerial(acfg), cap.OUT / a.selection, a.refresh)
    print(
        f"aerial {a.selection}: {st['sites']} sites; {st['read']} read, {st['reused']} unchanged, {st['none'] + st['declined']} "
        f"with no aerial photo, {st['errors']} errors; {st['requests']} requests; {st['with_aerial']} sites have one"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
