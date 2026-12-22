"""`library:site_scene`: a rough, procedural 3D scene of every site's workings, from recorded data only.

One row a site: a decimated elevation window around it (a heightmap PNG cut from `imagery/elevation_tiles`, captured
by `minetl capture-views`, from the first source of `terrain_source`, finest first, that covers the window) and a JSON
scene of the workings in local metres on that surface. Nothing is inferred by a
model. Every element carries a `basis` per field: `recorded` (the publisher's value), or `rule:<name>` (a deterministic
derivation named in the scene's `rules`). A later, selective enhancement replaces a field with `model:<id>` in the same
schema (FACETS.md, "Procedural first").

What is drawn:
- each recorded opening (point features of the bound feature tables) at its position, on the surface elevation there;
  shafts and inclines down, adits and tunnels into the hill, declines down at a shallow dip;
- underground-workings outlines (polygons) as footprints on the surface;
- per site in the window, the recorded work extent (depth, length) goes to its nearest opening of the matching kind
  (`rule:work_extent_*`); other openings get short marked stubs (`rule:default_*`);
- a working the record names without a position is placed at an estimate (`position_basis: estimated`, with
  `position_radius_m`): on the lode where an orientation is recorded, an adit's portal downslope of the site point
  along the strike; else at the site point. Only what cannot be drawn is itemised in `unplaced`;
- every adit and decline ends at a `portal` on the surface: its own outer end where that meets the surface, else
  where its line, projected outward (`basis: projected`), meets it; what never does carries `surface_gap_m`;
- an adit or decline with no recorded direction is driven from its recorded point toward the rising ground
  (`rule:into_slope`), or northwards where the ground around it is level (`rule:level_ground`).

Pure in its inputs; the elevation tiles are read through a small cache, the subject sites ordered by tile.
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
import logging
import math
import re
import struct
import zlib
from pathlib import Path
from collections import OrderedDict
from collections.abc import Iterable, Mapping
from typing import Any, cast

import numpy as np
import pyarrow as pa
import yaml
from pyproj import Transformer
from shapely import wkb
from shapely.geometry.base import BaseGeometry

from minetl.facets.executors import executor
from minetl.facets.ports import RunContext

_log = logging.getLogger(__name__)

SCHEMA = "minetl.site_scene/1"
NODATA_DM = -32768
RULES: dict[str, str] = {
    "work_extent_depth": "the site's recorded work-extent depth, given to its nearest shaft or incline",
    "work_extent_length": "the site's recorded work-extent length, given to its nearest adit, tunnel or decline",
    "default_shaft_depth": "no depth recorded for this opening: a short stub of fixed depth marks it",
    "default_adit_length": "no length recorded for this opening: a short stub of fixed length marks it",
    "default_dip": "no dip recorded: the kind's typical dip (shaft vertical, incline 60, adit level, decline 8 degrees)",
    "into_slope": (
        "no direction recorded: the portal is the recorded point and the working is driven from it into the hill, "
        "toward the rising ground there"
    ),
    "level_ground": "no direction recorded and the ground around the portal is level: drawn northwards",
    "work_extent_only": "the site's work extent names no kind of working: listed as workings",
    "work_extent_width": "the site's recorded work-extent width, as the lode's thickness",
    "workings_alignment": "no direction recorded for the opening: the site's recorded alignment of mine workings",
    "site_point": "drawn at the site's recorded position: its own position is not recorded",
    "strike_from_dip_azimuth": "strike not recorded: the dip azimuth less 90 degrees",
    "right_hand_rule": "dip azimuth not recorded: the strike plus 90 degrees (right-hand rule)",
    "default_lode_extent": "the lode's extent is not recorded: 50 m along strike or down dip marks it",
    "surface": "elevation sampled from the decimated surface at the position",
    "estimated_on_lode": "its position is not recorded: drawn on the lode at the site's recorded position",
    "estimated_portal_downslope": (
        "its position is not recorded: the portal is put downslope of the site's recorded position along the strike of "
        "the lode, and the working driven from it toward that position, into the hill"
    ),
    "estimated_site_point": (
        "its position is not recorded: drawn at the site's recorded position; several such workings at one site are "
        "spread a few metres apart on a ring so they do not coincide"
    ),
}
PROJECTED = "projected"
"""The basis of a tail drawn from a working's outer end to the surface, and of the position of its portal."""
PROJECTED_RULE = (
    "the working does not reach the surface where the record ends it: its line is carried outward from that end, at "
    "its recorded grade if it has one, else level, until it meets the ground; the portal there is inferred"
)
PLACEABLE = frozenset(
    {"shaft", "incline", "winze", "adit", "decline", "open_cut", "pit", "subsidence", "dump", "opening"}
)
"""Kinds that can be drawn at an estimated position. The rest (a kind not named, an underground run with no depth)
stay listed."""
KEPT = (
    "id",
    "kind",
    "raw",
    "name",
    "depth_m",
    "length_m",
    "width_m",
    "azimuth_deg",
    "dip_deg",
    "level",
    "evidence",
    "ref",
)
"""What an estimate keeps of an unplaced item: its description. Any geometry it carries is in a plan's own frame."""
UNDERGROUND_NAME = re.compile(r"\b(winze|rise|raise|ore[ -]?pass|sub[ -]?shaft|internal)", re.IGNORECASE)
"""A working drawn as a shaft that its name says starts underground: it has no collar at the surface."""
RING_M = 4.0
KINDS = {
    "SHAFT": "shaft",
    "INCLINE": "incline",
    "ADIT": "adit",
    "TUNNEL": "adit",
    "PORTAL": "adit",
    "DECLINE": "decline",
    "SUBSIDENCE": "subsidence",
    "DIGGINGS": "pit",
    "OPEN_CUT": "open_cut",
    "UNDERGROUND_UNSPECIFIED": "outline",
}
DOWN = ("shaft", "incline")
ALONG = ("adit", "decline")
OUT_SCHEMA = pa.schema(
    [
        ("site_id", pa.string()),
        ("scene", pa.string()),
        ("heightmap", pa.binary()),
        ("elements", pa.int64()),
        ("recorded", pa.int64()),
        ("derived", pa.int64()),
        ("terrain_source", pa.string()),
        ("input_hash", pa.string()),
    ]
)
# what a site's scene reads beside its own row: the columns of a site in its window (`site_grid`) and of itself
SITE_COLUMNS = ("site_id", "site_namespace", "site_key", "name", "lon", "lat", "depth_m", "length_m", "width_m",
                "coord_accuracy_m")  # fmt: skip


# ---- PNG: the heightmap as 8-bit RGB, decimetres above the window's minimum in R (high) and G (low) ----------------


def png_rgb(rgb: np.ndarray) -> bytes:
    """A deterministic RGB PNG (no clock, no metadata) of an (h, w, 3) uint8 array."""
    h, w, _ = rgb.shape
    raw = b"".join(b"\x00" + rgb[r].tobytes() for r in range(h))

    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    head = struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", head) + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b"")


def encode_heightmap(elev: np.ndarray, base: float) -> bytes:
    dm = np.clip(np.round((np.nan_to_num(elev, nan=base) - base) * 10), 0, 65535).astype(np.uint16)
    rgb = np.zeros((*dm.shape, 3), dtype=np.uint8)
    rgb[..., 0] = dm >> 8
    rgb[..., 1] = dm & 0xFF
    return png_rgb(rgb)


def effective_cell(elev: np.ndarray, cell_m: float) -> float:
    """The ground size of the surface's own cells: the cell times the mean run of equal values along rows (a 30 m
    surface sampled at 5 m repeats each value about six times; a LiDAR surface almost never repeats one)."""
    a, b = elev[:, 1:], elev[:, :-1]
    both = np.isfinite(a) & np.isfinite(b)
    if not both.any():
        return round(cell_m, 1)
    equal = float((a[both] == b[both]).mean())
    return round(cell_m / max(1.0 - equal, 0.02), 1)


# ---- the elevation tiles -----------------------------------------------------------------------------------------


class Tiles:
    """The decimated tiles of one source as a grid of global pixels (column eastwards, row southwards)."""

    def __init__(self, table: pa.Table, source_id: str, cache: int = 256) -> None:
        cols = ["source_id", "cell", "tile_px", "tx", "ty", "status", "wkid"]
        meta = table.select(cols).to_pylist()
        self._elev = table["elev_dm"]
        self.index: dict[tuple[int, int], int] = {}
        self.cell = self.tile_px = self.wkid = 0
        for i, r in enumerate(meta):
            if r["source_id"] != source_id:
                continue
            self.cell, self.tile_px, self.wkid = float(r["cell"]), int(r["tile_px"]), int(r["wkid"])
            if r["status"] == "ok":
                self.index[(int(r["tx"]), int(r["ty"]))] = i
        self._cache: OrderedDict[tuple[int, int], np.ndarray] = OrderedDict()
        self._size = cache
        self._digests: dict[tuple[int, int], bytes] = {}

    def __bool__(self) -> bool:
        return bool(self.index)

    def tile(self, key: tuple[int, int]) -> np.ndarray | None:
        if key in self._cache:
            self._cache.move_to_end(key)
            return self._cache[key]
        i = self.index.get(key)
        if i is None:
            return None
        dm = np.frombuffer(cast("bytes", self._elev[i].as_py()), dtype="<i2").reshape(self.tile_px, self.tile_px)
        arr = dm.astype("float32") / 10
        arr[dm == NODATA_DM] = np.nan
        self._cache[key] = arr
        if len(self._cache) > self._size:
            self._cache.popitem(last=False)
        return arr

    def keys(self, c0: int, r0: int, n: int) -> list[tuple[int, int]]:
        """The tiles a window of `n` x `n` pixels from global column `c0`, row `r0` reads, as `window` reads them."""
        t = self.tile_px
        return [
            (tx, -tr - 1)
            for tx in range(c0 // t, (c0 + n - 1) // t + 1)
            for tr in range(r0 // t, (r0 + n - 1) // t + 1)
        ]

    def digest(self, key: tuple[int, int]) -> bytes:
        """The SHA-256 of a tile's elevations (empty for a tile the source has not)."""
        d = self._digests.get(key)
        if d is None:
            i = self.index.get(key)
            d = b"" if i is None else hashlib.sha256(cast("bytes", self._elev[i].as_py())).digest()
            self._digests[key] = d
        return d

    def span(self, c0: int, r0: int, n: int, cell: float) -> tuple[int, int, int]:
        """This source's pixels (first column, first row, side) behind a window of `n` x `n` pixels of `cell`."""
        if cell == self.cell:
            return c0, r0, n
        lo, hi = 0.5 * cell / self.cell - 0.5, (n - 0.5) * cell / self.cell - 0.5
        c, r = math.floor(c0 * cell / self.cell + lo), math.floor(r0 * cell / self.cell + lo)
        side = max(
            math.floor(c0 * cell / self.cell + hi) + 2 - c,
            math.floor(r0 * cell / self.cell + hi) + 2 - r,
        )
        return c, r, side

    def sample(self, c0: int, r0: int, n: int, cell: float) -> np.ndarray:
        """A window of `n` x `n` pixels of `cell`: this source's own pixels where it has that cell, else interpolated
        linearly between them (a coarser source: no finer detail is in the result)."""
        if cell == self.cell:
            return self.window(c0, r0, n)
        c, r, side = self.span(c0, r0, n, cell)
        coarse = self.window(c, r, side)
        u = (c0 + np.arange(n) + 0.5) * cell / self.cell - 0.5 - c
        v = (r0 + np.arange(n) + 0.5) * cell / self.cell - 0.5 - r
        j, i = np.floor(u).astype(int), np.floor(v).astype(int)
        fu, fv = (u - j)[None, :], (v - i)[:, None]
        total = np.zeros((n, n))
        weight = np.zeros((n, n))
        for di, dj, w in ((0, 0, (1 - fv) * (1 - fu)), (0, 1, (1 - fv) * fu), (1, 0, fv * (1 - fu)), (1, 1, fv * fu)):
            q = coarse[np.ix_(i + di, j + dj)]
            ok = np.isfinite(q)
            total += np.where(ok, q, 0) * w
            weight += ok * w
        near = coarse[np.ix_(np.round(v).astype(int), np.round(u).astype(int))]
        with np.errstate(invalid="ignore", divide="ignore"):
            out = total / weight
        out[~np.isfinite(near)] = np.nan
        return out.astype("float32")

    def window(self, c0: int, r0: int, n: int) -> np.ndarray:
        """`n` x `n` pixels from global column `c0`, row `r0` (rows counted southwards from y = 0)."""
        out = np.full((n, n), np.nan, dtype="float32")
        t = self.tile_px
        for tx in range(c0 // t, (c0 + n - 1) // t + 1):
            for tr in range(r0 // t, (r0 + n - 1) // t + 1):
                arr = self.tile((tx, -tr - 1))  # a tile's row 0 is its north edge: global row -(ty + 1) * t
                if arr is None:
                    continue
                gc0, gr0 = tx * t, tr * t
                a0, a1 = max(c0, gc0), min(c0 + n, gc0 + t)
                b0, b1 = max(r0, gr0), min(r0 + n, gr0 + t)
                out[b0 - r0 : b1 - r0, a0 - c0 : a1 - c0] = arr[b0 - gr0 : b1 - gr0, a0 - gc0 : a1 - gc0]
        return out


# ---- the frame of one site's window ---------------------------------------------------------------------------------


class Frame:
    """Local metres east (x) and north (y) of the window's centre; z is elevation in metres."""

    def __init__(self, x: float, y: float, lat: float, cell: float, n: int, elev: np.ndarray | None) -> None:
        self.c0 = round(x / cell) - n // 2
        self.r0 = round(-y / cell) - n // 2
        self.cx, self.cy = (self.c0 + n / 2) * cell, -(self.r0 + n / 2) * cell
        self.k = math.cos(math.radians(lat))  # ground metres a Web Mercator unit
        self.cell, self.n, self.elev = cell, n, elev
        self.ground_cell = cell * self.k
        self.half = n / 2 * self.ground_cell

    def local(self, x: float, y: float) -> tuple[float, float]:
        return (x - self.cx) * self.k, (y - self.cy) * self.k

    def inside(self, e: float, n: float) -> bool:
        return abs(e) <= self.half and abs(n) <= self.half

    def z(self, e: float, n: float) -> float | None:
        if self.elev is None:
            return None
        j = (e / self.ground_cell) + self.n / 2 - 0.5
        i = (-n / self.ground_cell) + self.n / 2 - 0.5
        j0, i0 = int(np.clip(math.floor(j), 0, self.n - 2)), int(np.clip(math.floor(i), 0, self.n - 2))
        fj, fi = float(np.clip(j - j0, 0, 1)), float(np.clip(i - i0, 0, 1))
        q = self.elev[i0 : i0 + 2, j0 : j0 + 2]
        if not np.all(np.isfinite(q)):
            v = q[np.isfinite(q)]
            return float(v.mean()) if v.size else None
        top = q[0, 0] * (1 - fj) + q[0, 1] * fj
        bottom = q[1, 0] * (1 - fj) + q[1, 1] * fj
        return float(top * (1 - fi) + bottom * fi)

    def uphill(self, e: float, n: float, reach_m: float = 12.0) -> float | None:
        """Azimuth (degrees from north, clockwise) of the steepest rise around a point, or None on flat ground."""
        zs = {d: self.z(e + dx, n + dy) for d, (dx, dy) in {"e": (reach_m, 0), "w": (-reach_m, 0), "n": (0, reach_m), "s": (0, -reach_m)}.items()}  # fmt: skip
        if any(v is None for v in zs.values()):
            return None
        de = (cast("float", zs["e"]) - cast("float", zs["w"])) / (2 * reach_m)
        dn = (cast("float", zs["n"]) - cast("float", zs["s"])) / (2 * reach_m)
        if math.hypot(de, dn) < 0.02:  # under about 1 degree: no fall to drive against
            return None
        return (math.degrees(math.atan2(de, dn)) + 360) % 360


# ---- inputs -----------------------------------------------------------------------------------------------------------


def _refs(entries: pa.Table) -> dict[str, dict[str, Any]]:
    """Per source: how to link one of its rows (an ArcGIS layer queried by object id) and its licence."""
    out: dict[str, dict[str, Any]] = {}
    for text in entries["text"].to_pylist():
        data = yaml.safe_load(str(text)) or {}
        for sid, e in cast("dict[str, Any]", data).items():
            if isinstance(e, dict):
                out[str(sid)] = cast("dict[str, Any]", e)
    return out


def _row_url(entry: Mapping[str, Any] | None, table: str | None, native_id: str | None) -> str | None:
    if not entry or native_id is None or entry.get("native_id") != "objectid" or entry.get("kind") != "arcgis":
        return None
    url = str(entry.get("url", "")).rstrip("/")
    if not url.rsplit("/", 1)[-1].isdigit():
        if not table:
            return None
        url = f"{url}/{table}"
    return f"{url}/query?objectIds={native_id}&outFields=*&f=html"


class Features:
    """Point and polygon features of the bound tables, bucketed on a 0.01-degree grid."""

    def __init__(self, tables: Iterable[pa.Table]) -> None:
        self.grid: dict[tuple[int, int], list[dict[str, Any]]] = {}
        cols = ("feature_uid", "source_id", "source_table", "native_id", "working_type", "working_type_raw",
                "working_name", "working_direction", "working_ref", "geometry_wkb")  # fmt: skip
        for t in tables:
            have = [c for c in cols if c in t.column_names]
            for r in t.select(have).to_pylist():
                if not r.get("geometry_wkb"):
                    continue
                g: BaseGeometry = wkb.loads(r["geometry_wkb"])
                if g.is_empty:
                    continue
                c = g.centroid if g.geom_type != "Point" else g
                r["geom"] = g
                self.grid.setdefault((math.floor(c.x * 100), math.floor(c.y * 100)), []).append(r)

    def near(self, lon: float, lat: float, deg: float) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        r = math.ceil(deg * 100) + 1
        cx, cy = math.floor(lon * 100), math.floor(lat * 100)
        for dx in range(-r, r + 1):
            for dy in range(-r, r + 1):
                out.extend(self.grid.get((cx + dx, cy + dy), ()))
        return out


def _flag(v: object) -> bool:
    return v not in (None, "", "N", "0", 0, "n", False)


# ---- the scene ----------------------------------------------------------------------------------------------------


def _num(v: object) -> float | None:
    try:
        f = float(cast("Any", v))
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def _fmt(v: float) -> str:
    return str(int(v)) if float(v).is_integer() else str(v)


def _r(v: float | None, nd: int = 1) -> float | None:
    return None if v is None else round(v, nd)


class SceneBuilder:
    def __init__(self, ctx: RunContext, inputs: Mapping[str, pa.Table]) -> None:
        p = ctx.params
        self.p = p
        self.window_px = int(p.get("window_px", 128))
        self.coarse_px = int(p.get("coarse_px", 32))
        self.radius_m = float(p.get("main_radius_m", 150))
        d = cast("dict[str, float]", p.get("defaults") or {})
        self.shaft_depth = float(d.get("shaft_depth_m", 10))
        self.adit_length = float(d.get("adit_length_m", 20))
        self.decline_dip = float(d.get("decline_dip_deg", 8))
        self.incline_dip = float(d.get("incline_dip_deg", 60))
        self.lode_extent = float(d.get("lode_extent_m", 50))
        # finest first: a site takes the first source that covers its window
        table = inputs[str(p["tiles"])]
        self.surfaces = [Tiles(table, str(sid)) for sid in cast("list[str]", p["terrain_source"])]
        self.sources = [str(sid) for sid in cast("list[str]", p["terrain_source"])]
        self.cell = float(p.get("cell", 5.0))
        self.min_cover = float(p.get("min_cover", 0.9))
        self.tolerance = float(p.get("surface_tolerance_m", 5.0))
        self.coarse_tolerance = float(p.get("coarse_surface_tolerance_m", 10.0))
        self.projection_max = float(p.get("projection_max_m", 500.0))
        self.floor = float(p.get("estimate_floor_m", 50.0))
        wkids = {t.wkid for t in self.surfaces if t}
        if len(wkids) > 1:
            raise ValueError(f"the terrain sources' tiles are on different grids: {sorted(wkids)}")
        self.wkid = wkids.pop() if wkids else 3857
        self.refs = _refs(inputs[str(p["entries"])]) if p.get("entries") else {}
        self.features = Features(inputs[str(b)] for b in cast("list[str]", p.get("features") or []))
        self.sites = inputs[str(p["subject"])]
        self.all_sites = inputs[str(p.get("all_sites", p["subject"]))]
        self.namespace = str(p["namespace"])  # the key space of `flags` and `orientation`: a site of another has none
        self.flags = self._flags(inputs)
        self.unplaced = self._unplaced(inputs)
        self.orient = self._orient(inputs)
        self.enhanced = self._enhanced(inputs)
        self.to_merc = Transformer.from_crs(4326, self.wkid, always_xy=True)
        # what every scene reads alike: this code, the parameters, the terrain's grid, and the entries of the sources a
        # scene cites (the terrain's and the features'). Not the whole catalogue: a new or edited source that no scene
        # reads must not build 141,652 scenes again (45 minutes of every edition that followed a catalogue change).
        cited = set(self.sources) | {str(r["source_id"]) for rows in self.features.grid.values() for r in rows}
        self.common = hashlib.sha256(
            Path(__file__).read_bytes()
            + _canon(
                [
                    dict(p),
                    {sid: self.refs[sid] for sid in sorted(cited) if sid in self.refs},
                    [(sid, t.cell, t.tile_px, t.wkid) for sid, t in zip(self.sources, self.surfaces, strict=True)],
                ]
            )
        ).digest()
        site_rows = self.all_sites.select(
            [c for c in SITE_COLUMNS if c in self.all_sites.column_names and c != "coord_accuracy_m"]
        ).to_pylist()
        self.site_grid: dict[tuple[int, int], list[dict[str, Any]]] = {}
        for r in site_rows:
            if r["lon"] is not None and r["lat"] is not None:
                self.site_grid.setdefault((math.floor(r["lon"] * 100), math.floor(r["lat"] * 100)), []).append(r)

    def _key(self, site: Mapping[str, Any]) -> str:
        """The site's key in the namespace the flag and orientation tables are keyed in; "" for a site of another."""
        return str(site.get("site_key")) if site.get("site_namespace") == self.namespace else ""

    def _flags(self, inputs: Mapping[str, pa.Table]) -> dict[str, set[str]]:
        spec = cast("dict[str, Any] | None", self.p.get("flags"))
        if not spec:
            return {}
        t = inputs[str(spec["binding"])]
        cols = cast("dict[str, str]", spec["columns"])
        out: dict[str, set[str]] = {}
        for r in t.select([str(spec["key"]), *cols]).to_pylist():
            kinds = {kind for col, kind in cols.items() if _flag(r[col])}
            if kinds:
                out.setdefault(str(r[str(spec["key"])]), set()).update(kinds)
        return out

    def _unplaced(self, inputs: Mapping[str, pa.Table]) -> dict[str, list[dict[str, Any]]]:
        """Openings linked to a site but published without a position, per site id: itemised, never placed."""
        spec = cast("dict[str, str] | None", self.p.get("unplaced"))
        if not spec:
            return {}
        cols = ["feature_uid", "source_id", "source_table", "native_id", "working_type", "working_type_raw",
                "working_name", "working_ref", "geometry_wkb"]  # fmt: skip
        table = inputs[spec["features"]]
        rows = {
            r["feature_uid"]: r
            for r in table.select([c for c in cols if c in table.column_names]).to_pylist()
            if not r["geometry_wkb"]
        }
        out: dict[str, list[dict[str, Any]]] = {}
        for link in inputs[spec["links"]].select(["feature_uid", "target_id"]).to_pylist():
            r = rows.get(link["feature_uid"])
            if r is None or link["target_id"] is None:
                continue
            entry = self.refs.get(str(r["source_id"]))
            out.setdefault(str(link["target_id"]), []).append(
                {
                    "kind": KINDS.get(str(r.get("working_type") or ""), "opening"),
                    "raw": r.get("working_type_raw"),
                    "name": r.get("working_ref")
                    or (r.get("working_name") if r.get("working_name") != "Unknown" else None),
                    "basis": {"kind": "recorded"},
                    "reason": "published by the source without a position",
                    "ref": {
                        "source_id": r["source_id"],
                        "native_id": r.get("native_id"),
                        "feature_uid": r["feature_uid"],
                        "url": _row_url(entry, r.get("source_table"), r.get("native_id")),
                    },
                }
            )
        return out

    def _orient(self, inputs: Mapping[str, pa.Table]) -> dict[str, dict[str, dict[str, float | None]]]:
        """Recorded orientations per site key, by structural type: the orebody's and the workings' alignment."""
        spec = cast("dict[str, str] | None", self.p.get("orientation"))
        if not spec:
            return {}
        t = inputs[spec["binding"]]
        cols = [spec["key"], spec["type"], spec["dip"], spec["dip_azimuth"], spec["strike"]]
        out: dict[str, dict[str, dict[str, float | None]]] = {}
        wanted = {str(spec["orebody"]): "orebody", str(spec["workings"]): "workings"}
        for r in t.select(cols).to_pylist():
            kind = wanted.get(str(r[spec["type"]] or "").upper())
            if not kind:
                continue
            o = {
                "dip": _num(r[spec["dip"]]),
                "dip_azimuth": _num(r[spec["dip_azimuth"]]),
                "strike": _num(r[spec["strike"]]),
            }
            if all(v is None for v in o.values()):
                continue
            out.setdefault(str(r[spec["key"]]), {}).setdefault(kind, o)  # the first row of a type stands
        return out

    def _enhanced(self, inputs: Mapping[str, pa.Table]) -> dict[str, dict[str, Any]]:
        """Elements a selective enhancement wrote for a site (a digitised plan, a document reading, a model), in this
        schema with basis `model:<id>`: they replace the procedural element of the same id, or are added."""
        name = self.p.get("enhancements")
        if not name:
            return {}
        t = inputs[str(name)]
        if t.num_rows == 0 or "elements" not in t.column_names:
            return {}
        out: dict[str, dict[str, Any]] = {}
        for r in t.to_pylist():
            out[str(r["site_id"])] = {
                "elements": json.loads(r.get("elements") or "[]"),
                "unplaced": json.loads(r.get("unplaced") or "[]"),
                "rules": json.loads(r.get("rules") or "{}"),
            }
        return out

    def _sites_near(self, lon: float, lat: float, deg: float) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        r = math.ceil(deg * 100) + 1
        cx, cy = math.floor(lon * 100), math.floor(lat * 100)
        for dx in range(-r, r + 1):
            for dy in range(-r, r + 1):
                out.extend(self.site_grid.get((cx + dx, cy + dy), ()))
        return out

    def _lode(
        self, o: Mapping[str, float | None], me: Mapping[str, Any], place: Any, f: Frame
    ) -> dict[str, Any] | None:
        strike = _trend(o)
        dip = o.get("dip")
        if strike is None or dip is None:
            return None
        basis: dict[str, str] = {
            "position": "rule:site_point",
            "z": "rule:surface",
            "strike": "recorded",
            "dip": "recorded",
        }
        if o.get("strike") is None:
            basis["strike"] = "rule:strike_from_dip_azimuth"
        if o.get("dip_azimuth") is not None:
            dip_az = float(cast("float", o["dip_azimuth"]))
        else:
            dip_az, basis["dip_azimuth"] = (strike + 90) % 360, "rule:right_hand_rule"
        length = _num(me.get("length_m"))
        depth = _num(me.get("depth_m"))
        basis["length"] = "rule:work_extent_length" if length else "rule:default_lode_extent"
        basis["depth"] = "rule:work_extent_depth" if depth else "rule:default_lode_extent"
        length, depth = length or self.lode_extent, depth or self.lode_extent
        se, sn = place(float(me["lon"]), float(me["lat"]))
        z = f.z(se, sn) or 0.0
        sx, sy = math.sin(math.radians(strike)), math.cos(math.radians(strike))
        drop = depth
        if float(dip) >= 89.5:
            run = 0.0
        elif float(dip) < 0.5:  # a flat orebody: a sheet at the surface, its extent laid down-dip, no drop
            run, drop, basis["depth"] = depth, 0.0, "rule:flat_lode"
        else:
            run = depth / math.tan(math.radians(float(dip)))
        dx, dy = run * math.sin(math.radians(dip_az)), run * math.cos(math.radians(dip_az))
        h = length / 2
        corners = [(se - h * sx, sn - h * sy, z), (se + h * sx, sn + h * sy, z), (se + h * sx + dx, sn + h * sy + dy, z - drop), (se - h * sx + dx, sn - h * sy + dy, z - drop)]  # fmt: skip
        out: dict[str, Any] = {
            "kind": "lode",
            "x": round(se, 1),
            "y": round(sn, 1),
            "z": _r(z),
            "azimuth_deg": round(strike, 0),
            "dip_deg": float(dip),
            "length_m": length,
            "depth_m": depth,
            "path": [[round(a, 1), round(b, 1), round(c, 1)] for a, b, c in corners],
            "site_id": me["site_id"],
            "basis": basis,
            "ref": {"site_id": me["site_id"]},
        }
        width = _num(me.get("width_m"))
        if width:
            out["width_m"], basis["width"] = width, "rule:work_extent_width"
        return out

    def input_hash(self, site: Mapping[str, Any]) -> str:
        """The SHA-256 of everything `build` reads for this site: its row, the terrain tiles of its window, the
        features and sites near it with their flags and orientation, its unplaced openings and enhanced elements,
        and what every scene reads alike (`common`). An unchanged hash is an unchanged scene."""
        lon, lat = float(site["lon"]), float(site["lat"])
        x, y = cast("tuple[float, float]", self.to_merc.transform(lon, lat))
        n = self.window_px
        f = Frame(x, y, lat, self.cell, n, None)
        deg = f.half / 111_000 / max(math.cos(math.radians(lat)), 0.2) * 1.05
        h = hashlib.sha256(self.common)
        h.update(_canon({c: site.get(c) for c in SITE_COLUMNS}))
        for tiles in self.surfaces:
            if tiles:
                for key in tiles.keys(*tiles.span(f.c0, f.r0, n, self.cell)):
                    h.update(_canon(key) + tiles.digest(key))
        for r in sorted(self.features.near(lon, lat, deg), key=lambda r: str(r["feature_uid"])):
            h.update(_canon({k: v for k, v in r.items() if k != "geom"}))
        for s in sorted(self._sites_near(lon, lat, deg), key=lambda s: str(s["site_id"])):
            k = self._key(s)
            h.update(_canon([s, sorted(self.flags.get(k, ())), self.orient.get(k)]))
        sid = str(site["site_id"])
        h.update(_canon([self.unplaced.get(sid), self.enhanced.get(sid)]))
        return h.hexdigest()

    def order(self) -> list[dict[str, Any]]:
        rows = [r for r in self.sites.to_pylist() if r.get("lon") is not None and r.get("lat") is not None]
        span = (self.surfaces[0].cell or self.cell) * (self.surfaces[0].tile_px or 384)

        def key(r: dict[str, Any]) -> tuple[int, int, str]:
            x, y = cast("tuple[float, float]", self.to_merc.transform(r["lon"], r["lat"]))
            return (math.floor(x / span), math.floor(y / span), str(r["site_id"]))

        return sorted(rows, key=key)

    def surface(self, c0: int, r0: int, n: int) -> tuple[int | None, np.ndarray | None]:
        """The window from the first source that covers `min_cover` of it, else from the one that covers most; none
        where no source has any of it."""
        best: tuple[float, int | None, np.ndarray | None] = (0.0, None, None)
        for k, tiles in enumerate(self.surfaces):
            if not tiles:
                continue
            elev = tiles.sample(c0, r0, n, self.cell)
            share = float(np.isfinite(elev).mean())
            if share >= self.min_cover:
                return k, elev
            if share > best[0]:
                best = (share, k, elev)
        return best[1], best[2]

    def _finish(self, el: dict[str, Any], f: Frame, aligned: Mapping[str, Mapping[str, float | None] | None]) -> None:
        """What is still unknown of a rule-drawn element gets a marked default."""
        b = el["basis"]
        if el["kind"] in (*DOWN, "winze") and "depth_m" not in el:
            el["depth_m"], b["depth"] = self.shaft_depth, "rule:default_shaft_depth"
        if el["kind"] == "incline":
            el["dip_deg"], b["dip"] = self.incline_dip, "rule:default_dip"
        if el["kind"] == "shaft":
            vertical = "vertical" in str(el.get("raw") or "").lower()
            el["dip_deg"], b["dip"] = 90.0, "recorded" if vertical else "rule:default_dip"
        if el["kind"] not in ALONG:
            return
        if "length_m" not in el:
            el["length_m"], b["length"] = self.adit_length, "rule:default_adit_length"
        if "azimuth_deg" not in el:
            up = f.uphill(el["x"], el["y"])
            line = aligned.get(str(el.get("site_id"))) if el.get("site_id") else None
            trend = _trend(line) if line else None
            if trend is not None:
                # the recorded alignment of the site's workings, driven the way that goes into the hill
                pick = trend if up is None or _angle(trend, up) <= 90 else (trend + 180) % 360
                el["azimuth_deg"], b["azimuth"] = round(pick, 0), "rule:workings_alignment"
            else:
                for reach in (36.0, 108.0):  # flat at the portal: look further for the rising ground
                    up = f.uphill(el["x"], el["y"], reach) if up is None else up
                el["azimuth_deg"], b["azimuth"] = (
                    (_r(up, 0), "rule:into_slope") if up is not None else (0.0, "rule:level_ground")
                )
        el["dip_deg"], b["dip"] = (
            (self.decline_dip, "rule:default_dip") if el["kind"] == "decline" else (0.0, "rule:default_dip")
        )

    def _strike(self, site: Mapping[str, Any]) -> float | None:
        """The strike of the site's lode: of its orebody, else of the alignment of its workings."""
        ori = self.orient.get(self._key(site), {})
        for o in (ori.get("orebody"), ori.get("workings")):
            if o and (trend := _trend(o)) is not None:
                return trend
        return None

    def _estimate(
        self,
        unplaced: list[dict[str, Any]],
        site: Mapping[str, Any],
        me: Mapping[str, Any],
        at: tuple[float, float],
        strike: float | None,
        drawn_by_model: set[str],
        elements: list[dict[str, Any]],
        f: Frame,
    ) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        """Split the subject's unplaced workings into those still only listed and those drawn at an estimate: at the
        dossier's tie where it gives a position, else on the lode, else at the site point. A bare statement that a kind
        exists, with no name or size, is met by any element of that kind the site already has."""
        sid = me["site_id"]
        se, sn = at
        acc = _num(site.get("coord_accuracy_m"))
        near_radius = max(acc or self.floor, self.floor)
        drawn = drawn_by_model | {str(e["kind"]) for e in elements if e.get("site_id") == sid}
        kept: list[dict[str, Any]] = []
        out: list[dict[str, Any]] = []
        for u in unplaced:
            if u.get("site_id") not in (None, sid) or u["kind"] not in PLACEABLE:
                kept.append(u)
                continue
            bare = not u.get("name") and "depth_m" not in u and "length_m" not in u
            if bare and u["kind"] in drawn:
                continue
            el = {k: u[k] for k in KEPT if u.get(k) is not None}
            basis = {k: v for k, v in u["basis"].items() if k in ("depth", "length", "width", "azimuth", "dip")}
            for dim in ("depth", "length"):
                if f"{dim}_m" in el:
                    basis.setdefault(dim, "recorded")
            radius = near_radius
            tie = u.get("x") is not None and u.get("y") is not None
            if tie:  # a plan or figure tie the enhanced row gives, in the dossier's frame (metres from the site point)
                x, y = se + float(u["x"]), sn + float(u["y"])
                rule = u["basis"].get("position", "model")
            elif strike is None:
                x, y, rule = se, sn, "rule:estimated_site_point"
                radius = max(2 * (acc or self.floor), 2 * self.floor)
            elif u["kind"] in ALONG:
                run = min(float(u.get("length_m") or self.adit_length), 0.8 * f.half)
                ways = []
                for way in (strike, (strike + 180) % 360):
                    px, py = se + run * math.sin(math.radians(way)), sn + run * math.cos(math.radians(way))
                    z = f.z(px, py)
                    ways.append((z if z is not None else 0.0, way, px, py))
                _, way, x, y = min(ways)
                rule = "rule:estimated_portal_downslope"
                el["azimuth_deg"] = round((way + 180) % 360, 0)
                basis["azimuth"] = rule
            else:
                x, y, rule = se, sn, "rule:estimated_on_lode"
            el.update({"x": x, "y": y, "site_id": sid, "position_basis": "estimated", "position_radius_m": radius})
            el["basis"] = {**basis, "position": rule, "z": "rule:surface"}
            out.append(el)
        # several estimates at one point are spread on a small ring
        seen: dict[tuple[float, float], int] = {}
        for el in out:
            key = (round(el["x"], 1), round(el["y"], 1))
            k = seen[key] = seen.get(key, -1) + 1
            if k:
                angle = math.radians(60 * (k - 1) + 30 * ((k - 1) // 6))
                ring = RING_M * (1 + (k - 1) // 6)
                el["x"], el["y"] = el["x"] + ring * math.sin(angle), el["y"] + ring * math.cos(angle)
            el["x"], el["y"] = round(el["x"], 1), round(el["y"], 1)
            el["z"] = _r(f.z(el["x"], el["y"]))
        return kept, out

    def _portals(self, elements: list[dict[str, Any]], f: Frame, surface: int) -> list[dict[str, Any]]:
        """Give every adit and decline its `portal` on the surface, and return the tails projected to reach it. Where
        the ground cannot be met, and for a shaft whose top is off the ground, `surface_gap_m` says by how much."""
        tol = self.coarse_tolerance if self.surfaces[surface].cell > self.cell else self.tolerance
        tails: list[dict[str, Any]] = []
        for el in elements:
            x, y, z = el.get("x"), el.get("y"), _num(el.get("z"))
            if x is None or y is None:
                continue
            if el["kind"] == "shaft" and z is not None and not UNDERGROUND_NAME.search(str(el.get("name") or el["id"])):
                ground = f.z(x, y)
                if ground is not None and abs(ground - z) > tol:
                    el["surface_gap_m"] = round(ground - z, 1)
                continue
            if el["kind"] not in ALONG:
                continue
            end, inner = _outer_end(el)
            ground = f.z(end[0], end[1])
            if ground is None or end[2] is None:
                continue
            said = f"{el.get('name') or ''} {el.get('raw') or ''}"
            caved = bool(re.search(r"\b(caved|collapsed)\b", said, re.IGNORECASE))
            gap = ground - end[2]
            if abs(gap) <= tol:
                position = el["basis"]["position"]
                known = position == "recorded" or position.startswith("model")
                status = "caved" if caved else "recorded" if known else "inferred"
                el["portal"] = {"x": end[0], "y": end[1], "z": _r(ground), "status": status, "basis": position}
                continue
            met = self._project(el, end, inner, gap, f)
            if met is None:
                el["surface_gap_m"] = round(gap, 1)
                continue
            (px, py, pz), length, inward = met
            status = "caved" if caved else "inferred"
            el["portal"] = {"x": px, "y": py, "z": pz, "status": status, "basis": PROJECTED}
            tails.append(
                {
                    "id": f"{el['id']}/projected",
                    "kind": el["kind"],
                    "site_id": el.get("site_id"),
                    "x": px,
                    "y": py,
                    "z": pz,
                    "path": [[end[0], end[1], _r(end[2])], [px, py, pz]],
                    "length_m": length,
                    "azimuth_deg": inward,
                    "basis": {"position": PROJECTED, "path": PROJECTED},
                    **({"ref": el["ref"]} if el.get("ref") else {}),
                }
            )
        return tails

    def _project(
        self,
        el: Mapping[str, Any],
        end: tuple[float, float, float],
        inner: tuple[float, float, float] | None,
        gap: float,
        f: Frame,
    ) -> tuple[tuple[float, float, float], float, float] | None:
        """Where the line carried outward from a working's outer end meets the ground: the point, the run to it, and
        the azimuth back in from it; none within `projection_max_m` and the window."""
        grade, ux, uy = 0.0, 0.0, 0.0
        if inner is not None and (h := math.hypot(end[0] - inner[0], end[1] - inner[1])) > 0.1:
            ux, uy = (end[0] - inner[0]) / h, (end[1] - inner[1]) / h
            grade = (end[2] - inner[2]) / h
        elif el.get("azimuth_deg") is not None:
            az = math.radians(float(el["azimuth_deg"]) + 180)
            ux, uy = math.sin(az), math.cos(az)
        else:
            return None
        if not grade and el["basis"].get("dip", "").startswith(("recorded", "model")) and el.get("dip_deg"):
            grade = math.tan(math.radians(float(el["dip_deg"])))  # driven down inward: it rises going out
        step, s, last = 2.0, 0.0, gap
        while s < self.projection_max:
            s += step
            px, py = end[0] + ux * s, end[1] + uy * s
            ground = f.z(px, py) if f.inside(px, py) else None
            if ground is None:
                return None
            here = ground - (end[2] + grade * s)
            if here == 0 or (here > 0) != (gap > 0):
                run = s - step * here / (here - last) if here != last else s
                px, py = end[0] + ux * run, end[1] + uy * run
                point = (round(px, 1), round(py, 1), cast("float", _r(f.z(px, py))))
                return point, round(run, 1), round(math.degrees(math.atan2(-ux, -uy)) % 360, 0)
            last = here
        return None

    def build(self, site: Mapping[str, Any]) -> dict[str, Any]:
        lon, lat = float(site["lon"]), float(site["lat"])
        x, y = cast("tuple[float, float]", self.to_merc.transform(lon, lat))
        cell = self.cell
        n = self.window_px
        probe = Frame(x, y, lat, cell, n, None)
        used_surface, elev = self.surface(probe.c0, probe.r0, n)
        f = Frame(x, y, lat, cell, n, elev)
        deg = f.half / 111_000 / max(math.cos(math.radians(lat)), 0.2) * 1.05
        to_lonlat = Transformer.from_crs(self.wkid, 4326, always_xy=True)
        clon, clat = cast("tuple[float, float]", to_lonlat.transform(f.cx, f.cy))

        def place(plon: float, plat: float) -> tuple[float, float]:
            px, py = cast("tuple[float, float]", self.to_merc.transform(plon, plat))
            return f.local(px, py)

        elements: list[dict[str, Any]] = []
        seen: list[tuple[str, float, float]] = []
        for r in sorted(self.features.near(lon, lat, deg), key=lambda r: str(r["feature_uid"])):
            g: BaseGeometry = r["geom"]
            kind = KINDS.get(str(r.get("working_type") or ""), "opening")
            entry = self.refs.get(str(r["source_id"]))
            ref = {
                "source_id": r["source_id"],
                "native_id": r.get("native_id"),
                "feature_uid": r["feature_uid"],
                "url": _row_url(entry, r.get("source_table"), r.get("native_id")),
            }
            if g.geom_type == "Point":
                e, nn = place(g.x, g.y)
                if not f.inside(e, nn):
                    continue
                dup = next((s for s in seen if s[0] == kind and math.hypot(s[1] - e, s[2] - nn) < 3.0), None)
                if dup:
                    continue
                seen.append((kind, e, nn))
                el: dict[str, Any] = {
                    "kind": kind,
                    "raw": r.get("working_type_raw"),
                    "name": r.get("working_name") if r.get("working_name") not in (None, "Unknown") else None,
                    "x": round(e, 1),
                    "y": round(nn, 1),
                    "z": _r(f.z(e, nn)),
                    "basis": {"position": "recorded", "z": "rule:surface"},
                    "ref": ref,
                }
                az = _num(r.get("working_direction"))
                if az is not None and kind in ALONG:
                    el["azimuth_deg"], el["basis"]["azimuth"] = az % 360, "recorded"
                elements.append(el)
            else:
                polys = list(getattr(g, "geoms", [g]))
                rings = []
                for poly in polys:
                    pts = [place(px, py) for px, py in list(poly.exterior.coords)]
                    if any(f.inside(e, nn) for e, nn in pts):
                        rings.append([[round(e, 1), round(nn, 1)] for e, nn in pts])
                if rings:
                    zs = [f.z(e, nn) for ring in rings for e, nn in ring]
                    zs = [z for z in zs if z is not None]
                    elements.append(
                        {
                            "kind": "outline",
                            "name": r.get("working_name"),
                            "rings": rings,
                            "z": _r(max(zs)) if zs else None,
                            "basis": {"position": "recorded", "z": "rule:surface"},
                            "ref": ref,
                        }
                    )

        # the recorded work extent of each site in the window goes to its nearest opening of the matching kind
        neighbours: list[dict[str, Any]] = []
        sites_here = sorted(
            self._sites_near(lon, lat, deg), key=lambda s: (s["site_id"] != site["site_id"], str(s["site_id"]))
        )
        claimed: set[int] = set()
        unplaced: list[dict[str, Any]] = [dict(u) for u in self.unplaced.get(str(site["site_id"]), [])]
        for s in sites_here:
            se, sn = place(float(s["lon"]), float(s["lat"]))
            if not f.inside(se, sn):
                continue
            is_subject = s["site_id"] == site["site_id"]
            depth, length = _num(s.get("depth_m")), _num(s.get("length_m"))
            neighbours.append(
                {
                    "site_id": s["site_id"],
                    "name": s.get("name"),
                    "x": round(se, 1),
                    "y": round(sn, 1),
                    "z": _r(f.z(se, sn)),
                    "depth_m": depth,
                    "length_m": length,
                    "subject": is_subject,
                }
            )
            flags = self.flags.get(self._key(s), set())
            radius = self.radius_m
            for dim, kinds, value in (("depth", DOWN, depth), ("length", ALONG, length)):
                if value is None:
                    continue
                best = min(
                    (
                        (math.hypot(el["x"] - se, el["y"] - sn), i)
                        for i, el in enumerate(elements)
                        if el["kind"] in kinds and i not in claimed
                    ),
                    default=None,
                )
                if best and best[0] <= radius:
                    el = elements[best[1]]
                    claimed.add(best[1])
                    el[f"{dim}_m"], el["basis"][dim] = value, f"rule:work_extent_{dim}"
                    el["site_id"] = s["site_id"]
                elif is_subject:
                    # the record gives the extent but no opening to carry it: itemised beside the scene, not placed
                    kind = (
                        "shaft"
                        if dim == "depth" and ("shaft" in flags or "underground" in flags or not flags)
                        else ("adit" if dim == "length" and "adit" in flags else "workings")
                    )
                    unplaced.append(
                        {
                            "kind": kind,
                            f"{dim}_m": value,
                            "site_id": s["site_id"],
                            "basis": {
                                "kind": "recorded" if kind != "workings" else "rule:work_extent_only",
                                dim: "recorded",
                            },
                            "reason": f"the site record gives its {dim} ({_fmt(value)} m, work extent) but no position for the working",
                            "ref": {"site_id": s["site_id"]},
                        }
                    )
            if is_subject:
                for kind in ("shaft", "adit", "incline", "decline", "open_cut", "pit"):
                    if kind not in flags or any(u["kind"] == kind for u in unplaced):
                        continue
                    near = any(
                        el["kind"] == kind and math.hypot(el["x"] - se, el["y"] - sn) <= radius for el in elements
                    )
                    if not near:
                        unplaced.append(
                            {
                                "kind": kind,
                                "site_id": s["site_id"],
                                "basis": {"kind": "recorded"},
                                "reason": "the site record lists this kind of working but neither its position nor its size",
                                "ref": {"site_id": s["site_id"]},
                            }
                        )

        me = next((s for s in sites_here if s["site_id"] == site["site_id"]), None)

        # the recorded orientation of the subject's orebody, as a plane through the site's position (a model of the lode)
        ori = self.orient.get(self._key(site), {})
        if me is not None and ori.get("orebody"):
            lode = self._lode(ori["orebody"], me, place, f)
            if lode:
                elements.append(lode)
        aligned = {str(s["site_id"]): self.orient.get(self._key(s), {}).get("workings") for s in sites_here}

        for el in elements:  # what is still unknown gets a marked default
            self._finish(el, f, aligned)

        for i, el in enumerate(elements, 1):
            el.setdefault("id", f"w{i}")
        for i, el in enumerate(unplaced, 1):
            el.setdefault("id", f"u{i}")
        extra_rules: dict[str, str] = {}
        drawn_by_model: set[str] = set()
        enh = self.enhanced.get(str(site["site_id"]))
        if enh:
            ox, oy = place(lon, lat)
            added = _from_dossier(enh["elements"], ox, oy, f, str(site["site_id"]))
            sid = site["site_id"]
            for el in added:
                # an enhanced element supersedes the scene's element of its id, and any element of its kind within
                # STAND_IN_M of it that is the site's own, no site's, or (an element a group dossier read from a
                # member's record) that member's: the rule-built or recorded stand-in for the same working; any other
                # site's attributed working is kept
                elements = [
                    e
                    for e in elements
                    if e["id"] != el["id"]
                    and not (
                        e.get("site_id") in (sid, el.get("site_id"), None)
                        and e["kind"] == el["kind"]
                        and el.get("x") is not None
                        and math.hypot(e["x"] - el["x"], e["y"] - el["y"]) <= STAND_IN_M
                    )
                ]
            if any(el["kind"] in ORE_KINDS for el in added):
                # a modelled orebody supersedes the site's lode sized by rule from its point
                elements = [e for e in elements if not (e["kind"] == "lode" and e.get("site_id") == sid)]
            elements.extend(added)
            drawn_by_model = {str(e["kind"]) for e in added if e.get("site_id") == sid}
            for new in enh["unplaced"]:
                unplaced = [u for u in unplaced if u["id"] != new.get("id")]
                unplaced.append(new)
            extra_rules = {str(k): str(v) for k, v in enh["rules"].items()}
        if me is not None:
            lode = self._strike(site)
            unplaced, estimated = self._estimate(
                unplaced, site, me, place(float(me["lon"]), float(me["lat"])), lode, drawn_by_model, elements, f
            )
            for el in estimated:
                self._finish(el, f, aligned)
            elements.extend(estimated)
        for u in unplaced:
            u.pop("placed", None)
        if elev is not None and used_surface is not None:
            elements.extend(self._portals(elements, f, used_surface))
        used = sorted(
            {v.split(":", 1)[1] for el in [*elements, *unplaced] for v in el["basis"].values() if v.startswith("rule:")}
        )
        if any(PROJECTED in el["basis"].values() for el in elements):
            extra_rules[PROJECTED] = PROJECTED_RULE
        recorded = sum(1 for el in elements if el["basis"]["position"] == "recorded")
        terrain = None
        base = 0.0
        if elev is not None and used_surface is not None:
            source_id = self.sources[used_surface]
            valid = elev[np.isfinite(elev)]
            base = math.floor(float(valid.min()))
            m = self.coarse_px
            step = n // m
            coarse = np.nanmean(elev[: m * step, : m * step].reshape(m, step, m, step), axis=(1, 3))
            coarse_dm = np.where(np.isfinite(coarse), np.round((coarse - base) * 10), -1).astype(int)
            info = self.refs.get(source_id, {})
            views = cast("dict[str, Any]", cast("dict[str, Any]", info.get("options") or {}).get("views") or {})
            native = _num(views.get("native_m"))
            terrain = {
                "source_id": source_id,
                "licence": info.get("licence"),
                "attribution": info.get("attribution"),
                "min_m": base,
                "max_m": round(float(valid.max()), 1),
                "scale_m": 0.1,
                "encoding": "png: (R * 256 + G) * scale_m + min_m, north-up",
                "nodata_share": round(1 - valid.size / elev.size, 4),
                # a source coarser than the cell repeats values: runs of equal neighbours measure its real cell
                "effective_cell_m": native or effective_cell(elev, f.ground_cell),
                "coarse": {"n": m, "dm": coarse_dm.flatten().tolist(), "nodata": -1},
                "basis": "recorded",
                "note": (
                    "linear interpolation between samples effective_cell_m apart: no finer detail is in it"
                    if native
                    else "nearest-neighbour samples of the source surface at the cell given, not averaged"
                ),
            }
        crs = _grid_crs(clon, clat)
        ge, gn = cast("tuple[float, float]", Transformer.from_crs(4326, crs, always_xy=True).transform(clon, clat))
        scene = {
            "schema": SCHEMA,
            "site_id": site["site_id"],
            "name": site.get("name"),
            "frame": {
                "centre": [round(clon, 7), round(clat, 7)],
                "axes": "x metres east, y metres north of the centre; z metres above the datum of the surface",
                "size_px": n,
                "cell_m": round(f.ground_cell, 3),
                "window_m": round(2 * f.half, 1),
                "grid": {
                    "crs": crs,
                    "e": round(ge, 1),
                    "n": round(gn, 1),
                    "note": "x, y are ground metres east and north; the grid's easting and northing of the centre, to within its convergence",
                },
            },
            "terrain": terrain,
            "elements": elements,
            "sites": neighbours,
            "unplaced": unplaced,
            "accuracy_m": _num(site.get("coord_accuracy_m")),
            "rules": {**{k: RULES[k] for k in used if k in RULES}, **extra_rules},
        }
        scene["_heightmap"] = encode_heightmap(elev, base) if elev is not None else None
        scene["_counts"] = (len(elements), recorded, len(elements) - recorded)
        scene["_source"] = terrain["source_id"] if terrain else None
        return scene


class _NoModel:
    """Stands in for the AI port on a procedural run: any use is an error, never a silent call."""

    def __getattr__(self, name: str) -> Any:
        raise RuntimeError(
            f"terrain/site_scene is procedural: the AI port ({name}) is used only on an on-demand request"
        )


def _outer_end(
    el: Mapping[str, Any],
) -> tuple[tuple[float, float, float], tuple[float, float, float] | None]:
    """The portal end of an adit or decline and the vertex next to it: the end of its path nearest the element's own
    position (its portal), else that position itself."""
    path = [p for p in (el.get("path") or []) if len(p) > 2 and p[2] is not None]
    if len(path) > 1:
        if math.dist(path[-1][:2], (el["x"], el["y"])) < math.dist(path[0][:2], (el["x"], el["y"])):
            path = path[::-1]
        return (path[0][0], path[0][1], path[0][2]), (path[1][0], path[1][1], path[1][2])
    return (el["x"], el["y"], cast("float", el.get("z"))), None


def _trend(o: Mapping[str, float | None]) -> float | None:
    """The horizontal direction of a recorded orientation: its strike, else its dip azimuth less 90 degrees."""
    if o.get("strike") is not None:
        return float(cast("float", o["strike"])) % 360
    if o.get("dip_azimuth") is not None:
        return (float(cast("float", o["dip_azimuth"])) - 90) % 360
    return None


def _angle(a: float, b: float) -> float:
    return abs((a - b + 180) % 360 - 180)


@executor(
    "library",
    "site_scene",
    uses=lambda p: [
        str(p["subject"]),
        str(p["tiles"]),
        *(str(b) for b in p.get("features") or []),
        *([str(p["entries"])] if p.get("entries") else []),
        *([str(p["all_sites"])] if p.get("all_sites") else []),
        *([str(p["flags"]["binding"])] if p.get("flags") else []),
        *([str(p["unplaced"]["features"]), str(p["unplaced"]["links"])] if p.get("unplaced") else []),
        *([str(p["orientation"]["binding"])] if p.get("orientation") else []),
        *([str(p["enhancements"])] if p.get("enhancements") else []),
    ],
)
def site_scene(ctx: RunContext, inputs: Mapping[str, pa.Table]) -> pa.Table:
    # Procedural only (owner, 2026-12-22): the statewide run and the edition chain draw recorded values and named rules,
    # with no model call. Model elements come only through the enhancements table, written by an on-demand request
    # (the deep dossier of the top list); the AI port is withheld unless this run is one (`params.on_demand`).
    if not ctx.params.get("on_demand"):
        ctx = dataclasses.replace(ctx, ai=_NoModel())
    builder = SceneBuilder(ctx, inputs)
    # incremental (`outputs.incremental`, D79): a site whose inputs hash as before keeps its row from the last run
    prior: dict[str, tuple[str, int]] = {}
    if ctx.prior is not None and "input_hash" in ctx.prior.column_names:
        ids, hashes = ctx.prior["site_id"].to_pylist(), ctx.prior["input_hash"].to_pylist()
        prior = {str(i): (str(h), n) for n, (i, h) in enumerate(zip(ids, hashes, strict=True)) if h}
    rows: list[dict[str, Any]] = []
    kept: list[int] = []
    for site in builder.order():
        digest = builder.input_hash(site)
        was = prior.get(str(site["site_id"]))
        if was is not None and was[0] == digest:
            kept.append(was[1])
            continue
        scene = builder.build(site)
        png = scene.pop("_heightmap")
        total, recorded, derived = scene.pop("_counts")
        source_id = scene.pop("_source")
        rows.append(
            {
                "site_id": site["site_id"],
                "scene": json.dumps(scene, separators=(",", ":"), sort_keys=True, ensure_ascii=False),
                "heightmap": png,
                "elements": total,
                "recorded": recorded,
                "derived": derived,
                "terrain_source": source_id,
                "input_hash": digest,
            }
        )
    built = pa.Table.from_pylist(rows, schema=OUT_SCHEMA)
    if kept and ctx.prior is not None:
        old = ctx.prior.take(pa.array(kept, pa.int64())).select(OUT_SCHEMA.names).cast(OUT_SCHEMA)
        built = pa.concat_tables([old, built])
    _log.info("site_scene: %d scenes built, %d kept from the last run", len(rows), len(kept))
    return built.sort_by("site_id")  # pyright: ignore[reportUnknownMemberType]


def _canon(v: object) -> bytes:
    """A stable byte form of a JSON-like value, for hashing (bytes as hex, other objects by their text)."""
    return json.dumps(
        v, sort_keys=True, separators=(",", ":"), default=lambda o: o.hex() if isinstance(o, bytes) else str(o)
    ).encode()


def _grid_crs(lon: float, lat: float) -> str:
    """The map grid of a point: GDA2020 MGA where it is defined (zones 46 to 59, the south), else WGS 84 UTM. A
    position outside Australia (a source's sign or axis error) still gets a grid, not a failed facet."""
    zone = min(60, max(1, int((lon + 180) // 6) + 1))
    if lat < 0 and 46 <= zone <= 59:
        return f"EPSG:{7800 + zone}"
    return f"EPSG:{(32700 if lat < 0 else 32600) + zone}"


STAND_IN_M = 30.0
"""An enhanced element replaces the site's own, or no site's, element of its kind within this horizontal distance."""
ORE_KINDS = frozenset({"stope", "lode", "orebody"})
"""Kinds of a modelled orebody: an enhanced row with one drops the site's lode sized by rule."""
ON_GROUND = frozenset({"open_cut", "pit", "subsidence", "dump", "outline"})
"""Kinds that lie on the ground: set on the scene's surface, whatever elevation the dossier gives them."""
AT_PORTAL = frozenset({"adit", "decline"})
"""Kinds whose collar-relative zero is their own portal, on the surface where they are placed."""


def _from_dossier(raw: list[dict[str, Any]], ox: float, oy: float, f: Frame, site_id: str) -> list[dict[str, Any]]:
    """A site dossier's placed elements moved into the scene's frame. The dossier gives x metres east and y metres
    north of the site's recorded position (ox, oy in the scene), and z metres relative to the collar: 0 at the
    collar, negative down. The collar's datum is the surface at the dossier's main shaft (the first shaft at z 0),
    else at the recorded position. On-ground kinds take the surface where they lie, an adit or decline at z 0 its own
    portal. A change of frame only: values, basis and confidence are kept."""
    placed = [dict(e) for e in raw if e.get("x") is not None and e.get("y") is not None]
    collar = next((e for e in placed if e.get("kind") == "shaft" and not (_num(e.get("z")) or 0.0)), None)
    cx, cy = (ox + float(collar["x"]), oy + float(collar["y"])) if collar else (ox, oy)
    datum = f.z(cx, cy)
    if datum is None:
        datum = f.z(ox, oy) or 0.0
    out: list[dict[str, Any]] = []
    for e in placed:
        x, y = ox + float(e["x"]), oy + float(e["y"])
        z = _num(e.get("z"))
        if e.get("kind") in ON_GROUND or (e.get("kind") in AT_PORTAL and not z):
            ground = f.z(x, y)
            e["z"] = _r(ground if ground is not None else datum)
        else:
            e["z"] = _r(datum + (z or 0.0))
        e["x"], e["y"] = round(x, 1), round(y, 1)
        if e.get("path"):
            e["path"] = [
                [
                    round(ox + p[0], 1),
                    round(oy + p[1], 1),
                    _r(datum + (p[2] if len(p) > 2 and p[2] is not None else 0.0)),
                ]
                for p in e["path"]
            ]
        if e.get("rings"):
            e["rings"] = [[[round(ox + p[0], 1), round(oy + p[1], 1)] for p in ring] for ring in e["rings"]]
        e.setdefault("site_id", site_id)
        basis = e.get("basis")
        e["basis"] = {"position": basis} if isinstance(basis, str) else dict(basis or {})
        e["basis"].setdefault("position", "model")
        out.append(e)
    return out
