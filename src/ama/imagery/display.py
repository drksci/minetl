"""The Imagery section of a site page: the two chips, the terrain views and, opt-in, the AI reading of them
(docs/SPEC-IMAGERY.md, sections 3 and 3a).

Read from the committed records under ``data/imagery/<selection>/`` (``chips.jsonl``, ``terrain.jsonl`` and
``analysis.jsonl``); only a site with a reading of the images it has now gets the section, so a picture and the words
about it always match. The images are served as static assets, ``<assets>/imagery/<ama_id>/<role>-<sha12>.jpg``:
content-addressed, so they can be cached for good. Deterministic: no clock; every list in a fixed order.

The reading is an inferred value (SPEC-UOD section 7): labelled as an AI reading wherever it shows, with its model,
prompt version, date and the model's own, uncalibrated, confidence grade; the renderer keeps it folded until the
reader opens it. It says nothing about safety or access, and the page says so.
"""

from __future__ import annotations

import json
import pathlib
import shutil

import yaml

from .. import config

ROOT = config.DATA / "imagery"
ROLES = (("current", "Recent"), ("earliest", "Early"))
TERRAIN = (("hillshade", "Terrain"), ("hillshade_detail", "Terrain detail"))
FEATURE_LABELS = {
    "shafts": "Shafts",
    "adits": "Adits",
    "trenches": "Trenches or costeans",
    "pits": "Open pits or cuts",
    "dumps": "Waste dumps (mullock)",
    "tailings": "Tailings or slimes dams",
    "roads_tracks": "Roads and tracks",
    "clearing": "Cleared ground",
    "water": "Water",
    "structures": "Structures",
}
STATUS_LABELS = {"visible": "Visible", "not_visible": "Not seen", "not_resolvable": "Not visible at this resolution"}
CHANGE_LABELS = {
    "more_disturbance": "More disturbance now",
    "less_disturbance": "Less disturbance now (revegetated or rehabilitated)",
    "little_change": "Little change",
    "not_assessable": "Cannot be compared",
}
MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
NOTE = (
    "An automated description of these images, not a field observation. It says nothing about safety, access or "
    "who owns the land. Recorded positions can be wrong."
)
CHIPS_NOTE = "Each image is {km:g} km square, north up, centred on the recorded position."
AERIAL_NOTE = " The aerial photo is the central {m:g} m."
DETAIL_NOTE = " The terrain detail is the central {m:g} m, lit from four directions with the relief exaggerated twice."
TERRAIN_BASIS = {
    "lidar": "read from the LiDAR ground model",
    "coarse": "read from the 30 m national model: landform only",
}


def _jsonl(path: pathlib.Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()] if path.exists() else []


def day(iso: str) -> str:
    """``2026-08-01...`` as ``1 Aug 2026``."""
    y, m, d = iso[:10].split("-")
    return f"{int(d)} {MONTHS[int(m) - 1]} {y}"


def platform(p: str) -> str:
    """STAC platform ids as written: ``sentinel-2c`` as Sentinel-2C, ``landsat-5`` as Landsat 5."""
    head, _, tail = p.partition("-")
    if head.lower() == "sentinel":
        return f"Sentinel-{tail.upper()}"
    return f"{head.capitalize()} {tail}".strip() if tail else head.capitalize()


def years(rec: dict) -> str:
    """A terrain source's survey period as written: ``2019``, ``2001 to 2015``."""
    a, b = (rec.get("captured_start") or "")[:4], (rec.get("captured_end") or "")[:4]
    return a if a == b or not b else (b if not a else f"{a} to {b}")


def asset_path(chip: dict) -> str:
    """The chip's preview under the assets directory: content-addressed, so it never changes at that address."""
    return f"imagery/{chip['ama_id']}/{chip['selection']}-{chip['preview_sha256'][:12]}.jpg"


def load(root: pathlib.Path = ROOT) -> dict[str, dict]:
    """``{ama_id: {"dir", "chips": {role: record}, "reading": record}}`` for every site whose newest reading was made
    from the images it has now (satellite chips and terrain views, same preview bytes); other sites, and readings of
    replaced images, are left out."""
    out: dict[str, dict] = {}
    for d in sorted(p for p in root.glob("*") if (p / "analysis.jsonl").exists() and (p / "chips.jsonl").exists()):
        chips: dict[str, dict] = {}
        for c in _jsonl(d / "chips.jsonl") + _jsonl(d / "terrain.jsonl") + _jsonl(d / "aerial.jsonl"):
            chips.setdefault(c["ama_id"], {})[c["selection"]] = c
        for r in sorted(_jsonl(d / "analysis.jsonl"), key=lambda r: (r["ama_id"], r["analysed_on"], r["cache_key"])):
            mine = chips.get(r["ama_id"], {})
            now = {c["selection"]: c["preview_sha256"] for c in mine.values()}
            read = {i["role"]: i["preview_sha256"] for i in r["inputs"]["images"]}
            # every image the reading saw is still the one the site has (an image added since, such as an aerial
            # photo, is not shown until it is read); a replaced image drops the reading until it is read again
            if read and all(now.get(k) == v for k, v in read.items()) and ({"current", "aerial"} & read.keys()):
                out[r["ama_id"]] = {"dir": d, "chips": {k: mine[k] for k in read}, "reading": r}  # the newest wins
    return out


def chip_config() -> dict:
    """The chip size and preview size (catalog/imagery.yaml), read without the capture code's raster libraries."""
    return yaml.safe_load((config.CATALOG / "imagery.yaml").read_text())["chip"]


def section(entry: dict, name: str, chip: dict | None = None) -> dict:
    """The page section (payload blocks ``figures`` and ``inferred``) for one site."""
    chip = chip or chip_config()
    chips, r = entry["chips"], entry["reading"]
    f = r["finding"]
    items = []
    for role, label in ROLES:
        c = chips.get(role)
        if not c:
            continue
        items.append(
            {
                "src": asset_path(c),
                "width": chip["preview_px"],
                "height": chip["preview_px"],
                "alt": f"{label} satellite image centred on the recorded position of {name}, {day(c['acquired_at'])}",
                "caption": f"{label}: {day(c['acquired_at'])}, {platform(c['platform'])}, {c['gsd_m']:g} m pixels",
                "credit": c["attribution"],
            }
        )
    a = chips.get("aerial")
    if a:
        items.append(
            {
                "src": asset_path(a),
                "width": a["width"],
                "height": a["height"],
                "alt": f"Aerial photograph centred on the recorded position of {name}, captured {years(a) or a['acquired_at'][:4]}",
                "caption": f"Aerial photo: {a['size_m']:g} m square, {a['publisher']} ({a['item_title']}), captured "
                f"{years(a) or a['acquired_at'][:4]}, {a['gsd_m']:g} m pixels",
                "credit": a["attribution"],
            }
        )
    detail = None
    for role, label in TERRAIN:
        t = chips.get(role)
        if not t:
            continue
        if role == "hillshade_detail":
            detail = t["size_m"]
        what = (
            f"LiDAR-derived {t['gsd_m']:g} m elevation model"
            if t["lidar"]
            else f"national {t['gsd_m']:g} m elevation model, no LiDAR here: landform only"
        )
        items.append(
            {
                "src": asset_path(t),
                "width": chip["preview_px"],
                "height": chip["preview_px"],
                "alt": f"{label} view: a hillshade of the ground surface centred on the recorded position of {name}",
                "caption": f"{label}: hillshade of the {what} ({t['publisher']}), surveyed {years(t)}",
                "credit": t["attribution"],
            }
        )
    km = chip["size_m"] / 1000
    rows = [
        [label, STATUS_LABELS[f["features"][k]["status"]], f["features"][k].get("note", "")]
        for k, label in FEATURE_LABELS.items()
        if k in f["features"]
    ]
    b = r["basis"]
    sat = sum(role in chips for role, _ in ROLES)
    ground = f.get("terrain") or {}
    inferred = {
        "t": "inferred",
        "label": "AI reading",
        "text": f["description"],
        "confidence": f"{f['confidence'].capitalize()} (the model's own grade, not yet checked against sites visited)",
        "change": f"{CHANGE_LABELS[f['change']['direction']]}. {f['change']['summary']}".strip() if sat > 1 else "",
        "terrain": (
            f"{ground['summary'].rstrip('.')} ({TERRAIN_BASIS[ground['quality']]})."
            if ground.get("summary") and ground.get("quality") in TERRAIN_BASIS and any(r in chips for r, _ in TERRAIN)
            else ""
        ),
        "rows": rows,
        "basis": f"Model {b['model']}, prompt {b['prompt_version']}, read {day(r['analysed_on'])}",
        "note": NOTE,
    }
    return {
        "id": "imagery",
        "title": "Imagery",
        "blocks": [
            {
                "t": "figures",
                "items": items,
                "note": CHIPS_NOTE.format(km=km)
                + (AERIAL_NOTE.format(m=a["size_m"]) if a else "")
                + (DETAIL_NOTE.format(m=detail) if detail else ""),
            },
            inferred,
        ],
    }


def copy_assets(entries: dict[str, dict], out: pathlib.Path) -> list[pathlib.Path]:
    """Copy each shown chip's preview to ``out/<asset_path>``; remove any other file under ``out/imagery``."""
    want: dict[pathlib.Path, pathlib.Path] = {}
    for e in entries.values():
        for c in e["chips"].values():
            want[out / asset_path(c)] = e["dir"] / c["preview"]
    for dst, src in sorted(want.items()):
        if not dst.exists() or dst.read_bytes() != src.read_bytes():
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, dst)
    base = out / "imagery"
    if base.exists():
        for p in sorted(base.rglob("*"), reverse=True):
            if p.is_file() and p not in want:
                p.unlink()
            elif p.is_dir() and not any(p.iterdir()):
                p.rmdir()
    return sorted(want)
