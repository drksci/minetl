"""Terrain views for a selection (docs/SPEC-IMAGERY.md section 3a): per site, a hillshade of the bare ground, from LiDAR
where a survey covers the site, so a reading can see shafts, dumps, pits and adit benches that tree cover and 10 m
satellite pixels hide.

    uv run --group imagery python -m ama.imagery.terrain --selection qld-tsv-cooktown [--limit N] [--cogs DIR] [--refresh]

Per site the sources of `catalog/imagery.yaml` `terrain.order` are tried in turn (only those the licence gate admits):
the first whose window covers the centre (`min_cover`) is used. Two views are drawn, each a 256 px JPEG like the
satellite previews:

- `hillshade`: the chips' 2,560 m footprint, lit from the north-west (315 degrees, 45 degrees up), no exaggeration;
- `hillshade_detail`: the central 640 m, mean of four lights (225 to 360 degrees), relief exaggerated 2x; LiDAR only.

A site no LiDAR source covers gets, when `use_fallback` is on, the full view from the national 30 m DEM, marked
`lidar: false, fallback: true`; at 30 m no working shows, and the page and the reading say so.

Writes under data/imagery/<selection>/: `terrain.jsonl` (one provenance record per view: source, dataset, item, the
exact request, capture dates, grid, cover, relief, licence, the view's parameters, the DEM window's hash),
`terrain_sites.jsonl` (per site: LiDAR or not, the source used, and what every source tried answered),
`terrain_checks.jsonl` (each source's answer per site, so a source that has nothing for a site is not asked again),
`previews/<ama_id>/hillshade.jpg` and `hillshade_detail.jpg`, and `terrain_run.json`. The DEM windows (float32 COGs)
go to --cogs. Deterministic: no clock; equal provider answers give equal files.
"""

from __future__ import annotations

import argparse
import concurrent.futures as cf
import dataclasses
import hashlib
import io
import json
import pathlib

from . import capture as cap
from .elevation import ADAPTERS, DemWindow, Grid, http_get

ANALYSIS_ID = "ama.imagery.terrain/1"
VIEWS = ("hillshade", "hillshade_detail")


def config() -> dict:
    return cap.load_config()["terrain"]


def sources_from(tcfg: dict, get=http_get) -> dict:
    """The adapters for the sources the licence gate admits, in `order`."""
    out = {}
    for sid in tcfg["order"]:
        s = tcfg["sources"][sid]
        if not s.get("analysis") or not s.get("redistribute"):
            continue  # e.g. Queensland's CC BY-NC DEM until the owner decides otherwise (D85, D89)
        if s.get("fallback") and not tcfg.get("use_fallback", True):
            continue
        cls = ADAPTERS[s["kind"]]
        out[sid] = cls(sid, s) if s["kind"] == "cog" else cls(sid, s, get)
    return out


# ---- pure: shading and previews ------------------------------------------------------------------------------------


def _fill(z):
    """NaN replaced by the window's mean, for the slope stencil only (those pixels are shown as no data anyway)."""
    import numpy as np

    if not np.isnan(z).any():
        return z
    return np.nan_to_num(z, nan=float(np.nanmean(z)) if not np.isnan(z).all() else 0.0)


def hillshade(z, res_m: float, azimuth: float = 315, altitude: float = 45, z_factor: float = 1.0):
    """Horn's slope and aspect, lit from `azimuth` degrees (clockwise from north) at `altitude` degrees: 0 to 1, NaN
    where the elevation is NaN. A flat surface is sin(altitude); a slope facing the light is brighter."""
    import numpy as np

    f = np.pad(_fill(z), 1, mode="edge")
    a, b, c = f[:-2, :-2], f[:-2, 1:-1], f[:-2, 2:]
    d, g, h, i = f[1:-1, :-2], f[2:, :-2], f[2:, 1:-1], f[2:, 2:]
    e_ = f[1:-1, 2:]
    dzdx = ((c + 2 * e_ + i) - (a + 2 * d + g)) / (8 * res_m) * z_factor  # east positive
    dzdy = ((g + 2 * h + i) - (a + 2 * b + c)) / (8 * res_m) * z_factor  # south positive (rows run south)
    slope = np.arctan(np.hypot(dzdx, dzdy))
    aspect = np.arctan2(dzdy, -dzdx)
    zen = np.radians(90 - altitude)
    az = np.radians((360 - azimuth + 90) % 360)
    shade = np.cos(zen) * np.cos(slope) + np.sin(zen) * np.sin(slope) * np.cos(az - aspect)
    shade = np.clip(shade, 0, 1).astype("float32")
    shade[np.isnan(z)] = np.nan
    return shade


def multi_hillshade(z, res_m: float, azimuths=(225, 270, 315, 360), altitude: float = 45, z_factor: float = 1.0):
    """The mean of hillshades from several lights: no single lighting direction hides a feature or turns a hollow into a
    mound."""
    import numpy as np

    return np.mean([hillshade(z, res_m, a, altitude, z_factor) for a in azimuths], axis=0).astype("float32")


def preview(shade, px: int, quality: int) -> bytes:
    """A greyscale JPEG of `px` square; no data black (as the satellite previews)."""
    import numpy as np
    from PIL import Image

    img = Image.fromarray((np.nan_to_num(shade, nan=0.0) * 255 + 0.5).astype("uint8"), "L")
    if img.width != px:
        img = img.resize((px, px), Image.Resampling.BILINEAR if img.width < px else Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=quality, optimize=True)
    return buf.getvalue()


def centre(z, frac: float):
    """The central square of side `frac` of the array (`frac` of the side, rounded to whole pixels)."""
    n = z.shape[0]
    k = max(1, int(round(n * frac)))
    o = (n - k) // 2
    return z[o : o + k, o : o + k]


def cover(z) -> float:
    import numpy as np

    return float(np.round(1 - np.isnan(z).mean(), 4)) if z.size else 0.0


def stats(z) -> dict:
    import numpy as np

    if np.isnan(z).all():
        return {"elev_min_m": None, "elev_max_m": None, "relief_m": None}
    lo, hi = float(np.nanmin(z)), float(np.nanmax(z))
    return {"elev_min_m": round(lo, 2), "elev_max_m": round(hi, 2), "relief_m": round(hi - lo, 2)}


def write_dem_cog(w: DemWindow) -> bytes:
    """The window as a float32 COG (deflate, floating-point predictor, NaN no data). Deterministic for equal input."""
    from rasterio.io import MemoryFile

    with MemoryFile() as mem:
        with mem.open(
            driver="COG",
            width=w.grid.n,
            height=w.grid.n,
            count=1,
            dtype="float32",
            crs=w.grid.crs,
            transform=w.grid.transform(),
            nodata=float("nan"),
            compress="DEFLATE",
            predictor=3,
        ) as dst:
            dst.write(w.elev, 1)
            dst.set_band_description(1, "elevation_m")
        return mem.read()


# ---- capture -------------------------------------------------------------------------------------------------------


def inputs_id(tcfg: dict, source_id: str) -> str:
    doc = {k: v for k, v in tcfg.items() if k not in ("sources", "order", "concurrency")} | {
        "source": tcfg["sources"][source_id]
    }
    return hashlib.sha256(json.dumps(doc, sort_keys=True).encode()).hexdigest()[:16]


def _record(
    site: dict,
    view: str,
    w: DemWindow,
    scfg: dict,
    tcfg: dict,
    render: dict,
    jpg: bytes,
    dem: bytes,
    pv: pathlib.Path,
    root: pathlib.Path,
    cov: float,
) -> dict:
    from rasterio.warp import transform_bounds

    sha = hashlib.sha256(dem).hexdigest()
    b = w.grid.bounds()
    return {
        "chip_id": f"ama://artifact/sha256/{sha}",
        "ama_id": site["ama_id"],
        "selection": view,
        "kind": "terrain",
        "source_id": w.source_id,
        "dataset": scfg["label"],
        "publisher": scfg["publisher"],
        "item_id": w.item_id,
        "item_title": w.item_title,
        "asset_hrefs": [w.request_url],
        "captured_start": w.captured_start,
        "captured_end": w.captured_end,
        "acquired_at": w.captured_end or w.captured_start,
        "lidar": bool(scfg.get("lidar")),
        "fallback": bool(scfg.get("fallback")),
        "gsd_m": w.native_res_m,
        "view_res_m": w.grid.res_m,
        "size_m": w.grid.n * w.grid.res_m,
        "crs": w.grid.crs,
        "bounds": [round(v, 3) for v in b],
        "bounds_lonlat": [round(v, 6) for v in transform_bounds(w.grid.crs, "EPSG:4326", *b)],
        "width": w.grid.n,
        "height": w.grid.n,
        "cover_share": cov,
        **stats(w.elev),
        "render": render,
        "licence": scfg["licence"],
        "attribution": scfg["attribution"],
        "licence_evidence": scfg["licence_evidence"],
        "properties_hash": w.properties_hash,
        "sha256": sha,
        "bytes": len(dem),
        "preview": pv.relative_to(root).as_posix(),
        "preview_sha256": hashlib.sha256(jpg).hexdigest(),
        "analysis_id": ANALYSIS_ID,
        "inputs_id": inputs_id(tcfg, w.source_id),
    }


class Store:
    def __init__(self, root: pathlib.Path, cogs: pathlib.Path | None):
        self.root, self.cogs = root, cogs
        self.records = {(r["ama_id"], r["selection"]): r for r in cap._jsonl(root / "terrain.jsonl")}
        self.sites = {r["ama_id"]: r for r in cap._jsonl(root / "terrain_sites.jsonl")}
        self.checks = {
            (c["ama_id"], c["source_id"], c["inputs_id"]): c for c in cap._jsonl(root / "terrain_checks.jsonl")
        }

    def save(self) -> None:
        cap._write_jsonl(self.root / "terrain.jsonl", [self.records[k] for k in sorted(self.records)])
        cap._write_jsonl(self.root / "terrain_sites.jsonl", [self.sites[k] for k in sorted(self.sites)])
        cap._write_jsonl(self.root / "terrain_checks.jsonl", [self.checks[k] for k in sorted(self.checks)])


def _draw(site, view, w: DemWindow, scfg, tcfg, store: Store, cov: float) -> dict:
    if view == "hillshade":
        h = tcfg["hillshade"]
        shade = hillshade(w.elev, w.grid.res_m, h["azimuth"], h["altitude"], h["z_factor"])
        render = {"method": "hillshade", "azimuth": h["azimuth"], "altitude": h["altitude"], "z_factor": h["z_factor"]}
    else:
        d = tcfg["detail"]
        shade = multi_hillshade(w.elev, w.grid.res_m, tuple(d["azimuths"]), d["altitude"], d["z_factor"])
        render = {
            "method": "multidirectional_hillshade",
            "azimuths": list(d["azimuths"]),
            "altitude": d["altitude"],
            "z_factor": d["z_factor"],
        }
    jpg = preview(shade, tcfg["preview_px"], tcfg["preview_quality"])
    pv = store.root / "previews" / site["ama_id"] / f"{view}.jpg"
    pv.parent.mkdir(parents=True, exist_ok=True)
    pv.write_bytes(jpg)
    dem = write_dem_cog(w)
    if store.cogs is not None:
        p = store.cogs / "terrain" / f"{hashlib.sha256(dem).hexdigest()}.tif"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(dem)
    return _record(site, view, w, scfg, tcfg, render, jpg, dem, pv, store.root, cov)


def detail_window(w: DemWindow, src, tcfg: dict, stats_: dict) -> DemWindow | None:
    """The centre at the detail resolution: cut from the full window when that is already as fine (no second request),
    otherwise read again, from the same provider item."""
    res = max(tcfg["detail_res_m"], w.native_res_m)
    if res >= w.grid.res_m:
        g = Grid(w.grid.lon, w.grid.lat, tcfg["detail_m"], w.grid.res_m)
        return dataclasses.replace(w, elev=centre(w.elev, g.n / w.grid.n), grid=g)
    stats_["reads"] += 1
    return src.window(
        w.grid.lon, w.grid.lat, tcfg["detail_m"], tcfg["detail_res_m"], **({"item": w.item} if w.item else {})
    )


def untried_ahead(ama_id: str, used: str, tcfg: dict, sources: dict, store: Store) -> list[str]:
    """Sources ranked above the one a site's views came from that have no declined check for their current inputs: a
    source turned on later (the 1 m LiDAR, owner 2026-12-17) is tried before old views are reused."""
    ahead = []
    for sid in sources:
        if sid == used:
            break
        chk = store.checks.get((ama_id, sid, inputs_id(tcfg, sid)))
        if not chk or chk["accepted"]:
            ahead.append(sid)
    return ahead


def terrain_site(
    site: dict, tcfg: dict, sources: dict, store: Store, refresh: bool, stats_: dict
) -> tuple[list[dict], dict]:
    """The views and the coverage row for one site; reads nothing when its views are current."""
    lon, lat = site["lon"], site["lat"]
    old = [store.records.get((site["ama_id"], v)) for v in VIEWS]
    if (
        not refresh
        and old[0]
        and old[0]["source_id"] in sources
        and old[0]["inputs_id"] == inputs_id(tcfg, old[0]["source_id"])
        and (store.root / old[0]["preview"]).exists()
        and (old[1] is not None or not old[0]["lidar"])
        and not untried_ahead(site["ama_id"], old[0]["source_id"], tcfg, sources, store)
    ):
        stats_["reused"] += 1
        return [r for r in old if r], store.sites.get(site["ama_id"]) or {
            "ama_id": site["ama_id"],
            "lidar": old[0]["lidar"],
            "source_id": old[0]["source_id"],
            "tried": [],
        }
    tried, frac = [], tcfg["detail_m"] / tcfg["size_m"]
    for sid, src in sources.items():
        scfg = tcfg["sources"][sid]
        key = (site["ama_id"], sid, inputs_id(tcfg, sid))
        chk = store.checks.get(key)
        if chk and not chk["accepted"] and not refresh:
            tried.append({"source_id": sid, "outcome": chk["outcome"], "cover": chk.get("cover")})
            continue
        try:
            w = src.window(lon, lat, tcfg["size_m"], tcfg["read_res_m"])
        except Exception as e:  # noqa: BLE001 -- a source that fails is recorded and the next one tried
            stats_["errors"] += 1
            tried.append({"source_id": sid, "outcome": "error", "error": f"{type(e).__name__}: {str(e)[:160]}"})
            continue
        stats_["reads"] += 1
        cov = cover(centre(w.elev, frac)) if w is not None else 0.0
        ok = w is not None and cov >= tcfg["min_cover"]
        outcome = "used" if ok else ("no_item" if w is None else "no_coverage")
        store.checks[key] = {
            "ama_id": site["ama_id"],
            "source_id": sid,
            "inputs_id": key[2],
            "accepted": ok,
            "outcome": outcome,
            "cover": cov,
            "item_id": w.item_id if w is not None else None,
        }
        tried.append({"source_id": sid, "outcome": outcome, "cover": cov})
        if not ok:
            continue
        recs = [_draw(site, "hillshade", w, scfg, tcfg, store, cover(w.elev))]
        if scfg.get("lidar"):
            d = detail_window(w, src, tcfg, stats_)
            if d is not None:
                recs.append(_draw(site, "hillshade_detail", d, scfg, tcfg, store, cover(d.elev)))
        stats_["lidar" if scfg.get("lidar") else "fallback"] += 1
        return recs, {"ama_id": site["ama_id"], "lidar": bool(scfg.get("lidar")), "source_id": sid, "tried": tried}
    stats_["none"] += 1
    return [], {"ama_id": site["ama_id"], "lidar": False, "source_id": None, "tried": tried}


def capture(
    sites: list[dict],
    tcfg: dict,
    sources: dict,
    root: pathlib.Path,
    cogs: pathlib.Path | None = None,
    refresh: bool = False,
    log=print,
) -> dict:
    store = Store(root, cogs)
    stats_ = {"sites": len(sites), "lidar": 0, "fallback": 0, "none": 0, "reused": 0, "reads": 0, "errors": 0}
    with cf.ThreadPoolExecutor(max_workers=tcfg.get("concurrency", 1)) as pool:
        jobs = {
            pool.submit(terrain_site, s, tcfg, sources, store, refresh, local): (s, local)
            for s, local in [(s, dict.fromkeys(stats_, 0)) for s in sites]
        }
        for i, fut in enumerate(cf.as_completed(jobs), 1):
            s, local = jobs[fut]
            recs, row = fut.result()
            for v in VIEWS:
                store.records.pop((s["ama_id"], v), None)
            for r in recs:
                store.records[(s["ama_id"], r["selection"])] = r
            store.sites[s["ama_id"]] = row
            for k, v in local.items():
                if k != "sites":
                    stats_[k] += v
            if i % 10 == 0:
                log(f"  terrain {i}/{len(sites)}: {stats_}")
                store.save()
    store.save()
    stats_["requests"] = {sid: getattr(src, "requests", 0) for sid, src in sources.items()}
    (root / "terrain_run.json").write_text(json.dumps(stats_, indent=1, sort_keys=True) + "\n")
    return stats_


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="ama.imagery.terrain", description=__doc__.split("\n\n")[0])
    ap.add_argument("--selection", default="qld-tsv-cooktown")
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--cogs", default="", help="directory for the DEM windows (not committed)")
    ap.add_argument("--refresh", action="store_true", help="read every site again, ignoring what is recorded")
    a = ap.parse_args(argv)
    tcfg = config()
    sites = cap.site_rows(a.selection, a.limit)
    sources = sources_from(tcfg)
    print(
        f"terrain {a.selection}: {len(sites)} sites; sources in order: {', '.join(sources) or 'none'}"
        f" (not admitted by the licence gate: {', '.join(s for s in tcfg['order'] if s not in sources) or 'none'})"
    )
    st = capture(sites, tcfg, sources, cap.OUT / a.selection, pathlib.Path(a.cogs) if a.cogs else None, a.refresh)
    print(
        f"terrain: {st['lidar']} sites with LiDAR, {st['fallback']} on the 30 m fallback only, {st['none']} with no terrain; "
        f"{st['reused']} unchanged; {st['reads']} window reads, {st['errors']} errors; requests {st['requests']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
