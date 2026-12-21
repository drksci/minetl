"""Capture image chips for a selection (SPEC-IMAGERY sections 3 and 4): per site, the `current` Sentinel-2 chip
(the newest scene clear over the chip) and the `earliest` Landsat chip (the oldest clear scene from 1986).

    uv run --group imagery python -m ama.imagery.capture --selection qld-tsv-cooktown --as-of 2026-12-16
        [--limit N] [--roles current,earliest] [--cogs DIR]

Searching is done once per 1-degree cell per capture, never once per site, and joined to sites locally. Scenes are
tried newest (or oldest) first, scene cloud as a cheap filter, then cloud and nodata measured over the chip from the
provider's mask. Every scene checked for a site is remembered (`scene_checks.jsonl`), so a re-run reads only what it
has not read before; a chosen chip whose scene is unchanged (same item and properties hash) is not read again.

Writes under data/imagery/<selection>/: `chips.jsonl` (one provenance record per chip, every column of SPEC-IMAGERY
section 4), `scenes.jsonl` (every candidate scene: imagery_scenes), `scene_checks.jsonl`, `previews/<ama_id>/<role>.jpg`
(true colour, fixed stretch) and `run.json` (the run record: as-of date, requests, bytes). The COGs themselves go to
--cogs (the workflow uploads them as a run artifact; Hugging Face `ama-rasters` is their later home, SPEC-IMAGERY 4).
No clock is read: `--as-of` sets the end of the `current` search window, so equal provider records give equal files.
"""

from __future__ import annotations

import argparse
import concurrent.futures as cf
import dataclasses
import hashlib
import io
import json
import math
import pathlib
from datetime import date, timedelta

import yaml

from .. import config
from . import select as selmod
from .port import ImagerySource, Scene

IMAGERY_YAML = config.CATALOG / "imagery.yaml"
OUT = config.DATA / "imagery"
ANALYSIS_ID = "ama.imagery.capture/1"
BANDS = ["red", "green", "blue", "mask"]


def load_config() -> dict:
    return yaml.safe_load(IMAGERY_YAML.read_text())


def sources_from(cfg: dict) -> dict[str, ImagerySource]:
    from .stac_cog import StacCogSource

    out = {}
    for sid, s in cfg["sources"].items():
        if not s.get("analysis") or not s.get("redistribute"):
            continue  # the licence gate: only sources whose pixels may be stored, derived from and published
        if s["kind"] != "stac_cog":
            raise ValueError(f"{sid}: no adapter for kind {s['kind']}")
        out[sid] = StacCogSource(sid, s)
    return out


def _jsonl(path: pathlib.Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(x) for x in path.read_text().splitlines() if x.strip()]


def _write_jsonl(path: pathlib.Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r, sort_keys=True, separators=(",", ":")) + "\n" for r in rows))


def window_for(role: str, cap: dict, as_of: date) -> tuple[date, date]:
    if "years_back" in cap:
        return as_of - timedelta(days=round(365.25 * cap["years_back"])), as_of
    return date.fromisoformat(cap["start"]), min(date.fromisoformat(cap["end"]), as_of)


def cells(sites: list[dict], deg: float) -> dict[tuple[int, int], list[dict]]:
    out: dict[tuple[int, int], list[dict]] = {}
    for s in sites:
        out.setdefault((math.floor(s["lat"] / deg), math.floor(s["lon"] / deg)), []).append(s)
    return dict(sorted(out.items()))


def chip_stats(cog: bytes, mask_codes: dict) -> dict:
    """Shares of nodata and of cloud (over valid pixels) from the mask band, and the chip's geometry."""
    import numpy as np
    from rasterio.io import MemoryFile
    from rasterio.warp import transform_bounds

    with MemoryFile(cog) as mem, mem.open() as ds:
        mask = ds.read(ds.count)
        total = mask.size
        nodata = int(np.isin(mask, mask_codes["nodata"]).sum())
        valid = total - nodata
        cloud = int(np.isin(mask, mask_codes["cloud"]).sum())
        b = ds.bounds
        return {
            "nodata_share": round(100 * nodata / total, 2),
            "cloud_cover_chip": round(100 * cloud / valid, 2) if valid else 100.0,
            "crs": ds.crs.to_string(),
            "bounds": [round(v, 3) for v in (b.left, b.bottom, b.right, b.top)],
            "bounds_lonlat": [round(v, 6) for v in transform_bounds(ds.crs, "EPSG:4326", *b)],
            "width": ds.width,
            "height": ds.height,
        }


def preview(cog: bytes, chip_cfg: dict, scale: float) -> bytes:
    """True-colour JPEG with a fixed reflectance stretch (comparable across dates and sensors); nodata black."""
    import numpy as np
    from PIL import Image
    from rasterio.io import MemoryFile

    with MemoryFile(cog) as mem, mem.open() as ds:
        rgb = ds.read([1, 2, 3]).astype("float32") * (10000.0 / scale)
    st = chip_cfg["stretch"]
    x = np.clip((rgb - st["low"]) / (st["high"] - st["low"]), 0, 1) ** (1 / st["gamma"])
    img = Image.fromarray((x * 255 + 0.5).astype("uint8").transpose(1, 2, 0), "RGB")
    px = chip_cfg["preview_px"]
    if img.width != px:
        img = img.resize((px, px), Image.Resampling.NEAREST if img.width < px else Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=chip_cfg["preview_quality"], optimize=True)
    return buf.getvalue()


def inputs_id(cfg: dict, role: str) -> str:
    cap = cfg["captures"][role]
    doc = {"capture": cap, "chip": cfg["chip"], "source": cfg["sources"][cap["source"]], "bands": BANDS}
    return hashlib.sha256(json.dumps(doc, sort_keys=True).encode()).hexdigest()[:16]


@dataclasses.dataclass
class Store:
    root: pathlib.Path
    cogs: pathlib.Path | None

    def __post_init__(self):
        self.records = {(r["ama_id"], r["selection"]): r for r in _jsonl(self.root / "chips.jsonl")}
        self.checks = {
            (c["ama_id"], c["role"], c["item_id"], c["properties_hash"]): c
            for c in _jsonl(self.root / "scene_checks.jsonl")
        }
        self.scenes = {(s["source_id"], s["item_id"]): s for s in _jsonl(self.root / "scenes.jsonl")}

    def preview_path(self, ama_id: str, role: str) -> pathlib.Path:
        return self.root / "previews" / ama_id / f"{role}.jpg"

    def save(self) -> None:
        _write_jsonl(self.root / "chips.jsonl", [self.records[k] for k in sorted(self.records)])
        _write_jsonl(self.root / "scene_checks.jsonl", [self.checks[k] for k in sorted(self.checks)])
        _write_jsonl(self.root / "scenes.jsonl", [self.scenes[k] for k in sorted(self.scenes)])


def _order(cands: list[Scene], order: str) -> list[Scene]:
    return sorted(cands, key=lambda s: (s.acquired_at, s.item_id), reverse=(order == "newest"))


def capture_site(
    site: dict, role: str, scenes: list[Scene], src: ImagerySource, cfg: dict, store: Store, stats: dict
) -> dict | None:
    cap = cfg["captures"][role]
    scfg = cfg["sources"][cap["source"]]
    chip = cfg["chip"]
    lon, lat = site["lon"], site["lat"]
    cands = [
        s for s in scenes if s.covers(lon, lat) and (s.cloud_cover is None or s.cloud_cover <= cap["max_scene_cloud"])
    ]
    old = store.records.get((site["ama_id"], role))
    for sc in _order(cands, cap["order"])[: cap["max_candidates"]]:
        key = (site["ama_id"], role, sc.item_id, sc.properties_hash)
        check = store.checks.get(key)
        if check and not check["accepted"]:
            continue
        if (
            check
            and old
            and old["item_id"] == sc.item_id
            and old["properties_hash"] == sc.properties_hash
            and store.preview_path(site["ama_id"], role).exists()
        ):
            stats["reused"] += 1
            return old
        cog = src.read(sc, (lon, lat), chip["size_m"], BANDS)
        stats["reads"] += 1
        stats["bytes"] += len(cog)
        st = chip_stats(cog, scfg["mask_codes"])
        ok = st["cloud_cover_chip"] <= cap["max_chip_cloud"] and st["nodata_share"] <= cap["max_chip_nodata"]
        store.checks[key] = {
            "ama_id": site["ama_id"],
            "role": role,
            "item_id": sc.item_id,
            "properties_hash": sc.properties_hash,
            "acquired_at": sc.acquired_at,
            "cloud_cover_chip": st["cloud_cover_chip"],
            "nodata_share": st["nodata_share"],
            "accepted": ok,
        }
        if not ok:
            continue
        sha = hashlib.sha256(cog).hexdigest()
        jpg = preview(cog, chip, scfg.get("reflectance_scale", 10000))
        pv = store.preview_path(site["ama_id"], role)
        pv.parent.mkdir(parents=True, exist_ok=True)
        pv.write_bytes(jpg)
        if store.cogs is not None:
            p = store.cogs / sc.collection / f"{sha}.tif"
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(cog)
        rec = {
            "chip_id": f"ama://artifact/sha256/{sha}",
            "ama_id": site["ama_id"],
            "source_id": sc.source_id,
            "collection": sc.collection,
            "item_id": sc.item_id,
            "item_href": sc.item_href,
            "asset_hrefs": [sc.assets[b] for b in BANDS],
            "acquired_at": sc.acquired_at,
            "platform": sc.platform,
            "instrument": sc.instrument,
            "processing_level": scfg["processing_level"],
            "bands": BANDS,
            "gsd_m": sc.gsd_m,
            "cloud_cover_scene": sc.cloud_cover,
            "selection": role,
            "licence": scfg["licence"],
            "attribution": scfg["attribution"],
            "licence_evidence": scfg["licence_evidence"],
            "properties_hash": sc.properties_hash,
            "sha256": sha,
            "bytes": len(cog),
            "preview": pv.relative_to(store.root).as_posix(),
            "preview_sha256": hashlib.sha256(jpg).hexdigest(),
            "analysis_id": ANALYSIS_ID,
            "inputs_id": inputs_id(cfg, role),
            **st,
        }
        stats["captured"] += 1
        return rec
    stats["none_clear"] += 1
    return None


def capture(
    sites: list[dict],
    cfg: dict,
    sources: dict[str, ImagerySource],
    as_of: date,
    root: pathlib.Path,
    cogs: pathlib.Path | None = None,
    roles: list[str] | None = None,
    log=print,
) -> dict:
    store = Store(root, cogs)
    roles = roles or list(cfg["captures"])
    run = {"as_of": as_of.isoformat(), "sites": len(sites), "roles": {}}
    for role in roles:
        cap = cfg["captures"][role]
        src = sources[cap["source"]]
        start, end = window_for(role, cap, as_of)
        stats = {"searches": 0, "scenes": 0, "reads": 0, "bytes": 0, "captured": 0, "reused": 0, "none_clear": 0}
        for cell, group in cells(sites, cfg["chip"]["search_cell_deg"]).items():
            pad = 0.03
            bbox = (
                min(s["lon"] for s in group) - pad,
                min(s["lat"] for s in group) - pad,
                max(s["lon"] for s in group) + pad,
                max(s["lat"] for s in group) + pad,
            )
            scenes = list(src.search(bbox, start, end))
            stats["searches"] += 1
            stats["scenes"] += len(scenes)
            for sc in scenes:
                store.scenes[(sc.source_id, sc.item_id)] = sc.row()
            with cf.ThreadPoolExecutor(max_workers=cfg["chip"]["concurrency"]) as pool:
                jobs = [
                    (s, dict.fromkeys(stats, 0)) for s in group
                ]  # per-site counters, summed here (no shared writes)
                futs = {
                    pool.submit(capture_site, s, role, scenes, src, cfg, store, local): (s, local) for s, local in jobs
                }
                for fut in cf.as_completed(futs):
                    s, local = futs[fut]
                    rec = fut.result()
                    if rec is not None:
                        store.records[(s["ama_id"], role)] = rec
                    for k, v in local.items():
                        stats[k] += v
            log(f"  {role} cell {cell}: {len(group)} sites, {len(scenes)} scenes; so far {stats}")
            store.save()
        run["roles"][role] = {"window": [start.isoformat(), end.isoformat()], **stats}
    store.save()
    (root / "run.json").write_text(json.dumps(run, indent=1, sort_keys=True) + "\n")
    return run


def site_rows(sel_id: str, limit: int | None) -> list[dict]:
    rows = selmod.read(sel_id)
    rows = rows[:limit] if limit else rows
    return [{"ama_id": r["ama_id"], "name": r["name"], "lat": float(r["lat"]), "lon": float(r["lon"])} for r in rows]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="ama.imagery.capture", description=__doc__.split("\n\n")[0])
    ap.add_argument("--selection", default="qld-tsv-cooktown")
    ap.add_argument("--as-of", required=True, help="YYYY-MM-DD: the end of the `current` search window")
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--roles", default="", help="comma-separated subset of the captures in catalog/imagery.yaml")
    ap.add_argument("--cogs", default="", help="directory for the COG files (not committed)")
    a = ap.parse_args(argv)
    cfg = load_config()
    sites = site_rows(a.selection, a.limit)
    roles = [r for r in a.roles.split(",") if r] or None
    root = OUT / a.selection
    print(f"imagery capture {a.selection}: {len(sites)} sites, as of {a.as_of}, roles {roles or list(cfg['captures'])}")
    run = capture(
        sites,
        cfg,
        sources_from(cfg),
        date.fromisoformat(a.as_of),
        root,
        pathlib.Path(a.cogs) if a.cogs else None,
        roles,
    )
    for role, st in run["roles"].items():
        print(
            f"{role}: {st['captured']} captured, {st['reused']} unchanged, {st['none_clear']} with no clear scene; "
            f"{st['searches']} searches, {st['scenes']} scenes, {st['reads']} chip reads, {st['bytes']:,} bytes"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
