"""Mirror sources into raw/<source>/bucket-NN.ndjson and update their manifests; one failing source never stops the rest.

    python -m ama.fetch [source ...] [--summary PATH] [--allow-shrink SOURCE ...] [--no-retry-pass]

Change detection is by content: upstream WFS/ArcGIS endpoints rarely send ETag or Last-Modified, so every record is
canonicalised (sorted keys, sorted by native id) and hashed. The manifest (committed) records the dataset hash,
per-bucket hashes, row count and the field->type schema, and is rewritten only when something in it changes, so an
unchanged upstream produces no git diff. Two cheaper skips come first where they apply (docs/COSTS.md, D79):
a download (`csv_zip`) is requested with the ETag / Last-Modified of the last good copy and a 304 costs one request;
a `staged` source whose input tables are unchanged (`input_sha256`, see acquire/staged.py) is not read at all.

Records are split into N hash buckets of the native id. Buckets are the unit of incremental processing (one
CocoIndex component each) and of git diffs: a changed record rewrites one small Parquet file, not the whole dataset.

Robustness (each source on its own):
  - HTTP through `acquire.client.Client`: one request at a time per host, backoff with jitter, Retry-After honoured;
  - WFS and ArcGIS paging halve the page size on a timeout or a 5xx and carry on from the last good offset; pages
    received are kept in raw/_partial/<source>/ so a retry (later in the run, or a re-run within 12 hours) resumes;
  - a fetch is refused, and the last good data kept, when it returns a different count from the service's own, or
    far fewer rows than the last good fetch (`max_row_drop`, default 0.10; `--allow-shrink` accepts a real drop);
  - raw/<source>/ is replaced atomically, only after every check passed; a failed source leaves it (and the
    committed bronze/silver) as they were, and its manifest gains `last_failure` (cleared by the next success);
  - sources that failed for a transient reason are tried once more at the end of the run.

The run summary (one JSON object, documented in docs/SOURCES.md "Run summary") is written to `--summary`
(default raw/_run.json, or $AMA_RUN_SUMMARY). Exit code 0 when every source is ok or unchanged, 3 when any failed.
`changed=true|false` is written to $GITHUB_OUTPUT when present.
"""
from __future__ import annotations

import argparse
import csv
import dataclasses
import datetime as dt
import hashlib
import io
import json
import os
import pathlib
import re
import shutil
import sys
import time
import urllib.parse
import zipfile
import zlib

from . import config
from .acquire import UA  # noqa: F401 - re-exported: the project's honest User-Agent
from .acquire.client import Client, FetchError

CLIENT = Client()
MIN_PAGE = 100          # the smallest page a pager halves down to (or the configured page, when that is smaller)
QUICK_RETRIES = 1       # retries at a page size that can still be halved; the smallest page gets the client's full count
CHECKPOINT_TTL = 12 * 3600
DEFAULT_MAX_ROW_DROP = 0.10
DEFAULT_MAX_MINUTES = 60
SUMMARY_VERSION = 1


def log(msg: str) -> None:
    print(msg, file=sys.stderr, flush=True)


class SourceFailed(Exception):
    """A source could not be mirrored. `reason` is a short machine word; `transient` says a later try may succeed."""

    def __init__(self, message: str, reason: str, transient: bool = False):
        super().__init__(message)
        self.reason, self.transient = reason, transient


class NotModified(Exception):
    """The upstream copy is the one already mirrored (an HTTP 304, or unchanged staged inputs)."""


# --------------------------------------------------------------------------------------------------
# per-source run state


class Checkpoint:
    """Pages received so far for one source, under raw/_partial/<source>/ (git-ignored with raw/).

    `pages.ndjson` holds the records, one per line; `state.json` the paging position and how many lines are valid.
    A checkpoint is used only by a fetch with the same request (`key`) started less than `ttl` seconds ago."""

    def __init__(self, source_id: str, key: str, ttl: float = CHECKPOINT_TTL, now=time.time):
        self.dir = config.RAW / "_partial" / source_id
        self.key, self.ttl, self._now = key, ttl, now

    def load(self) -> tuple[dict | None, list[dict]]:
        try:
            state = json.loads((self.dir / "state.json").read_text())
        except (OSError, ValueError):
            return None, []
        if state.get("key") != self.key or self._now() - state.get("started", 0) > self.ttl:
            self.clear()
            return None, []
        records, extra = [], False
        try:
            with open(self.dir / "pages.ndjson", encoding="utf-8") as f:
                for i, line in enumerate(f):
                    if i >= state["rows"]:
                        extra = True  # a page written after the last state: dropped, it is asked for again
                        break
                    records.append(json.loads(line))
        except (OSError, ValueError):
            records = []
        if len(records) != state["rows"]:
            self.clear()
            return None, []
        if extra:
            with open(self.dir / "pages.ndjson", "w", encoding="utf-8") as f:
                f.writelines(json.dumps(r, ensure_ascii=False) + "\n" for r in records)
        return state, records

    def save(self, new_records: list[dict], **position) -> None:
        self.dir.mkdir(parents=True, exist_ok=True)
        sp = self.dir / "state.json"
        try:
            state = json.loads(sp.read_text())
        except (OSError, ValueError):
            state = {"key": self.key, "started": self._now(), "rows": 0}
            (self.dir / "pages.ndjson").write_text("")
        with open(self.dir / "pages.ndjson", "a", encoding="utf-8") as f:
            for r in new_records:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
        state.update(position, rows=state["rows"] + len(new_records))
        tmp = sp.with_suffix(".tmp")
        tmp.write_text(json.dumps(state))
        tmp.replace(sp)

    def clear(self) -> None:
        shutil.rmtree(self.dir, ignore_errors=True)


@dataclasses.dataclass
class SourceRun:
    """What one attempt at one source carries: its checkpoint, deadline, notes and what it learned."""

    source_id: str
    checkpoint: Checkpoint | None = None
    deadline: float | None = None  # time.monotonic() value
    validators: dict | None = None  # ETag / Last-Modified of the last good copy (downloads)
    notes: list[str] = dataclasses.field(default_factory=list)
    new_validators: dict | None = None
    page_size_final: int | None = None
    resumed_rows: int = 0

    def note(self, msg: str) -> None:
        self.notes.append(msg)
        log(f"  {msg}")

    def check_deadline(self) -> None:
        if self.deadline is not None and time.monotonic() > self.deadline:
            raise SourceFailed("time budget for one attempt used up (pages so far are kept for the next try)", "time_budget",
                               transient=True)


def _plain_run(src: dict) -> SourceRun:
    return SourceRun(source_id=str(src.get("id", "")))


def _request_key(src: dict, phase: str) -> str:
    keys = {k: src.get(k) for k in ("kind", "url", "type_name", "native_id", "cql_filter", "oid_field")}
    return hashlib.sha256(json.dumps({"phase": phase, **keys}, sort_keys=True).encode()).hexdigest()[:16]


# --------------------------------------------------------------------------------------------------
# HTTP


def _get_json(url: str, retries: int | None = None) -> dict:
    return CLIENT.get_json(url, retries=retries)


class Sizer:
    """The page size of one pager. A transient failure (timeout, 5xx) halves it and the same offset is asked again;
    only the smallest page gets the client's full retries. After `RECOVER` pages in a row succeed at a reduced size
    it doubles again, up to the configured size, so one slow moment does not slow the rest of the layer."""

    RECOVER = 3

    def __init__(self, run: SourceRun, configured: int, current: int | None = None):
        self.run, self.configured = run, int(configured)
        self.size = int(current or configured)
        self.floor = min(MIN_PAGE, self.configured)
        self._streak = 0

    def fetch(self, fetch_page) -> tuple[dict, int]:
        """`fetch_page(size, retries) -> page`. Returns (page, the size that page was asked with)."""
        while True:
            self.run.check_deadline()
            try:
                page = fetch_page(self.size, None if self.size <= self.floor else QUICK_RETRIES)
            except FetchError as e:
                if not e.transient or self.size <= self.floor:
                    raise
                new = max(self.floor, self.size // 2)
                self.run.note(f"page size {self.size} -> {new} after {e}")
                self.size, self._streak = new, 0
                continue
            asked = self.size
            self._streak += 1
            if self.size < self.configured and self._streak >= self.RECOVER:
                self.size, self._streak = min(self.configured, self.size * 2), 0
            self.run.page_size_final = asked
            return page, asked


def _arcgis_check(page: dict) -> dict:
    """An ArcGIS answer with an `error` body: transient (server busy, timed out) or not (a bad request)."""
    if "error" in page:
        err = page["error"] or {}
        code = err.get("code")
        text = f"arcgis error {code}: {err.get('message')} {err.get('details') or ''}".strip()
        if code in (500, 502, 503, 504) or "timeout" in text.lower() or "timed out" in text.lower():
            raise FetchError(text, status=code, transient=True)
        raise SourceFailed(text, "upstream_error")
    return page


# --------------------------------------------------------------------------------------------------
# fetchers: FETCHERS[kind](src, run=None) -> [{"geometry": [lon, lat] | None, "properties": {...}}]


def fetch_wfs(src: dict, run: SourceRun | None = None) -> list[dict]:
    """Page a WFS 2.0 GeoJSON layer, sorted by native id so paging is stable. Stops at `numberMatched` when the
    server gives it (so a server cap below the page size does not end the fetch early), else at a short page."""
    run = run or _plain_run(src)
    cp = run.checkpoint
    state, out = cp.load() if cp else (None, [])
    start = state["offset"] if state else 0
    size = state["size"] if state else int(src["page_size"])
    if state:
        run.resumed_rows = len(out)
        run.note(f"resuming at offset {start} with {len(out)} rows already received")
    sizer = Sizer(run, src["page_size"], size)
    while True:
        def one(n: int, retries: int | None) -> dict:
            q = urllib.parse.urlencode({
                "service": "WFS", "version": "2.0.0", "request": "GetFeature", "typeNames": src["type_name"],
                "outputFormat": "application/json", "sortBy": src["native_id"], "count": n, "startIndex": start,
                **({"cql_filter": src["cql_filter"]} if src.get("cql_filter") else {}),  # optional, GeoServer
            })
            return _get_json(f"{src['url']}?{q}", retries=retries)

        page, size = sizer.fetch(one)
        feats = page.get("features") or []
        matched = page.get("numberMatched", page.get("totalFeatures"))
        matched = int(matched) if isinstance(matched, (int, float)) and not isinstance(matched, bool) else None
        recs = []
        for f in feats:
            geom = f.get("geometry") or {}
            coords = geom.get("coordinates") if geom.get("type") == "Point" else None
            recs.append({"geometry": coords, "properties": f["properties"]})
        out += recs
        start += len(feats)
        if cp:
            cp.save(recs, offset=start, size=sizer.size)
        log(f"  fetched {len(out)} / {matched if matched is not None else '?'}")
        if not feats or (matched is not None and start >= matched) or (matched is None and len(feats) < size):
            return out


def fetch_arcgis(src: dict, run: SourceRun | None = None) -> list[dict]:
    """Page an ArcGIS REST layer /query, ordered by native id, until no exceededTransferLimit.

    Points are requested in outSR=4283 (GDA94 geographic), so geometry is [lon, lat].
    """
    run = run or _plain_run(src)
    cp = run.checkpoint
    state, out = cp.load() if cp else (None, [])
    offset = state["offset"] if state else 0
    size = state["size"] if state else int(src["page_size"])
    if state:
        run.resumed_rows = len(out)
        run.note(f"resuming at offset {offset} with {len(out)} rows already received")
    sizer = Sizer(run, src["page_size"], size)
    while True:
        def one(n: int, retries: int | None) -> dict:
            q = urllib.parse.urlencode({
                "where": "1=1", "outFields": "*", "outSR": 4283, "returnGeometry": "true",
                "orderByFields": src["native_id"], "resultOffset": offset, "resultRecordCount": n, "f": "json",
            })
            return _arcgis_check(_get_json(f"{src['url'].rstrip('/')}/query?{q}", retries=retries))

        page, size = sizer.fetch(one)
        feats = page.get("features") or []
        recs = []
        for f in feats:
            g = f.get("geometry") or {}
            coords = [g["x"], g["y"]] if g.get("x") is not None and g.get("y") is not None else None
            recs.append({"geometry": coords, "properties": f.get("attributes", {})})
        out += recs
        offset += len(feats)
        if cp:
            cp.save(recs, offset=offset, size=sizer.size)
        log(f"  fetched {len(out)}")
        if not page.get("exceededTransferLimit") or not feats:
            return out


def _arcgis_query(src: dict, retries: int | None = None, **kw) -> dict:
    q = urllib.parse.urlencode({"f": "json", **kw})
    return _get_json(f"{src['url'].rstrip('/')}/query?{q}", retries=retries)


def fetch_arcgis_gappy(src: dict, run: SourceRun | None = None) -> list[dict]:
    """An ArcGIS layer whose server cannot return geometry for some rows (catalogue `kind: arcgis_gappy`).

    Pass 1 pages every row's attributes by object id (keyset, `src["page_size"]` rows, no geometry), so the
    layer is complete as a table. Pass 2 asks for geometry over object-id windows. A failing window (HTTP 400
    "Failed to execute query") is probed at five single rows (first, quarter, middle, three-quarter, last);
    if all five fail it is taken as failing as a whole (the observed failure is one contiguous block of object ids),
    otherwise it is bisected. A row with no geometry keeps `geometry: null`:
    it is never given a position. One request at a time; the counts are printed and kept in the manifest.
    Pass 1 halves its page on a timeout or 5xx and is checkpointed like the other pagers."""
    run = run or _plain_run(src)
    oid = src.get("oid_field", "objectid")
    cp = run.checkpoint
    state, recs = cp.load() if cp else (None, [])
    attrs: list[dict] = [r["properties"] for r in recs]
    last = state["last"] if state else -1
    size = state["size"] if state else int(src["page_size"])
    if state:
        run.resumed_rows = len(attrs)
        run.note(f"resuming after {oid} {last} with {len(attrs)} rows already received")
    sizer = Sizer(run, src["page_size"], size)
    while True:
        def one(n: int, retries: int | None) -> dict:
            return _arcgis_check(_arcgis_query(src, retries=retries, where=f"{oid}>{last}", outFields="*", returnGeometry="false",
                                               orderByFields=oid, resultRecordCount=n))

        page, size = sizer.fetch(one)
        feats = page.get("features") or []
        got = [f["attributes"] for f in feats]
        attrs += got
        if feats:
            last = feats[-1]["attributes"][oid]
        if cp:
            cp.save([{"geometry": None, "properties": a} for a in got], last=last, size=sizer.size)
        log(f"  attributes {len(attrs)}")
        if not feats or (len(feats) < size and not page.get("exceededTransferLimit")):
            break
    ids = sorted(a[oid] for a in attrs)
    geom: dict[int, list] = {}

    def window(lo: int, hi: int) -> dict | None:  # geometry for oids lo..hi inclusive, or None when the server fails
        run.check_deadline()
        try:
            page = _arcgis_query(src, retries=1, where=f"{oid}>={lo} AND {oid}<={hi}", outFields=oid, returnGeometry="true", outSR=4283)
        except FetchError as e:
            if e.status in (400, 500):  # the server's own failure for these rows, given as an HTTP status
                return None
            raise  # a timeout or an outage is not a gap: the source fails and is tried again
        if "error" in page:
            return None
        return {f["attributes"][oid]: [f["geometry"]["x"], f["geometry"]["y"]] for f in page["features"] if f.get("geometry") and f["geometry"].get("x") is not None}

    def cover(part: list[int]) -> None:
        got = window(part[0], part[-1])
        if got is not None:
            geom.update(got)
            return
        if len(part) == 1:
            return
        n = len(part)
        probes = sorted({part[0], part[n // 4], part[n // 2], part[(3 * n) // 4], part[-1]})
        if all(window(i, i) is None for i in probes):
            return  # the first, quarter, middle, three-quarter and last rows all fail: the window is taken as failing
        mid = len(part) // 2
        cover(part[:mid])
        cover(part[mid:])

    step = int(src.get("geometry_window", 500))
    for i in range(0, len(ids), step):
        cover(ids[i : i + step])
    log(f"  geometry for {len(geom)} of {len(ids)} rows")
    return [{"geometry": geom.get(a[oid]), "properties": a} for a in attrs]


def _zone_epsg(zone: int, coords: dict) -> int:
    """EPSG of a zoned projected CRS: `epsg_base + zone` (e.g. 28300 for MGA94, 32700 for
    WGS84 UTM south). Country-neutral: the base comes from the catalogue."""
    return int(coords["epsg_base"]) + zone


def ensure_proj_data() -> str:
    """A PROJ data directory (one holding proj.db) for pyproj, whatever the environment says.

    pyproj wheels carry their own data and pyproj prefers it to $PROJ_DATA / $PROJ_LIB. When it has none (a pyproj
    built from source against a system PROJ) and the variables name a directory without proj.db, pyproj fails with
    DataDirError; then the usual places are searched and the first that holds proj.db is set explicitly."""
    import shutil as _sh

    import pyproj.datadir as dd
    from pyproj.exceptions import DataDirError

    try:
        return dd.get_data_dir()
    except DataDirError:
        pass
    candidates: list[pathlib.Path] = []
    for var in ("PROJ_DATA", "PROJ_LIB"):
        candidates += [pathlib.Path(p) for p in os.environ.get(var, "").split(os.pathsep) if p]
    candidates += [pathlib.Path(dd.__file__).parent / "proj_dir" / "share" / "proj", pathlib.Path(sys.prefix, "share", "proj")]
    try:
        candidates.append(pathlib.Path(dd.get_user_data_dir()))
    except Exception:  # noqa: BLE001 - optional location
        pass
    if exe := _sh.which("proj"):
        candidates.append(pathlib.Path(exe).resolve().parent.parent / "share" / "proj")
    candidates += [pathlib.Path("/usr/share/proj"), pathlib.Path("/usr/local/share/proj")]
    for c in candidates:
        if (c / "proj.db").is_file():
            dd.set_data_dir(str(c))
            log(f"  PROJ data: {c} (the environment's PROJ_DATA/PROJ_LIB held no proj.db)")
            return str(c)
    raise SourceFailed("no PROJ data directory with proj.db found; install pyproj from a wheel (it carries its own data)",
                       "environment")


def parse_csv_zip(data: bytes, src: dict) -> list[dict]:
    """Read one CSV member from zip bytes. All values are strings, empty -> None.

    With coords {easting, northing, zone, epsg_base, to_epsg}, zoned projected coordinates are converted
    to geographic degrees and returned as the record geometry only; properties stay
    exactly as the source gave them. Mappings read the result as `_lon` / `_lat`.
    """
    z = zipfile.ZipFile(io.BytesIO(data))
    text = z.read(src["member"]).decode(src.get("encoding", "utf-8-sig"))
    rows = list(csv.DictReader(io.StringIO(text)))
    coords = src.get("coords") or {}
    tf: dict[int, object] = {}
    out: list[dict] = []
    for row in rows:
        props = {k: (v if v != "" else None) for k, v in row.items()}
        geom = None
        if "lon" in coords:
            lon, lat = props.get(coords["lon"]), props.get(coords["lat"])
            if lon is not None and lat is not None:
                geom = [float(lon), float(lat)]
        elif "easting" in coords:
            e, n, zn = props.get(coords["easting"]), props.get(coords["northing"]), props.get(coords["zone"])
            if e is not None and n is not None and zn is not None:
                key = int(zn)
                if key not in tf:
                    ensure_proj_data()
                    from pyproj import Transformer

                    tf[key] = Transformer.from_crs(_zone_epsg(key, coords), int(coords["to_epsg"]), always_xy=True)
                lon, lat = tf[key].transform(float(e), float(n))
                geom = [round(lon, 7), round(lat, 7)]
        out.append({"geometry": geom, "properties": props})
    return out


def fetch_csv_zip(src: dict, run: SourceRun | None = None) -> list[dict]:
    """Download the zip (conditionally, with the last good copy's ETag / Last-Modified) and parse it."""
    run = run or _plain_run(src)
    run.check_deadline()
    r = CLIENT.get(src["url"], validators=run.validators, timeout=300)
    if r.status == 304:
        raise NotModified("HTTP 304: the download is the one already mirrored")
    h = {k.lower(): v for k, v in r.headers.items()}
    v = {k: h[n] for k, n in (("etag", "etag"), ("last_modified", "last-modified")) if h.get(n)}
    run.new_validators = v or None
    return parse_csv_zip(r.body, src)


def reported_count(src: dict) -> int | None:
    """The service's own count of the layer, to prove a fetch is complete: ArcGIS `returnCountOnly`, WFS
    `numberMatched` (one row requested). None for a download (its row count is the parsed row count)."""
    if src["kind"] in ("arcgis", "arcgis_gappy"):
        page = _arcgis_check(_get_json(f"{src['url'].rstrip('/')}/query?" + urllib.parse.urlencode({"where": "1=1", "returnCountOnly": "true", "f": "json"})))
        return int(page["count"])
    if src["kind"] == "wfs":
        q = urllib.parse.urlencode(
            {"service": "WFS", "version": "2.0.0", "request": "GetFeature", "typeNames": src["type_name"],
             "outputFormat": "application/json", "count": 1,
             **({"cql_filter": src["cql_filter"]} if src.get("cql_filter") else {})}
        )
        page = _get_json(f"{src['url']}?{q}")
        n = page.get("numberMatched", page.get("totalFeatures"))
        return int(n) if isinstance(n, (int, float)) and not isinstance(n, bool) else None
    return None


def _int_text(v) -> str | None:
    """The format-2 `int_text` normalisation of a key: "036271" and 36271 are one key."""
    if v is None:
        return None
    t = str(v).strip()
    try:
        return str(int(float(t)))
    except ValueError:
        return t or None


def fetch_staged(src: dict, run: SourceRun | None = None) -> list[dict]:
    """Re-read evidence landed by `ama.sync` and staged by `ama.stage` (the local, git-ignored stage layer):
    the rows of `src["tables"]` of `src["product"]`, in bronze's record shape. With several tables each record gains
    `_layer` (the table id); `exclude_keys_in: {product, table, column}` drops rows whose native id (int_text) is a key
    of that staged table. When the tables are not staged on this machine, `acquire.staged.ensure` pulls their evidence
    from the private Hub bucket and stages it first (needs a Hugging Face token)."""
    import shapely

    from .acquire import staged
    from .model import engine
    try:
        rep = staged.ensure(src, log=log)
    except staged.StagedUnavailable as e:
        raise SourceFailed(str(e), e.reason) from None
    if run is not None and (rep["pulled"] or rep["staged_units"] or rep["part_hash_mismatches"]):
        run.note(f"staged here: {rep['pulled']} evidence object(s) pulled, {rep['staged_units']} unit(s) staged"
                 + (f", {rep['part_hash_mismatches']} part file(s) differ in bytes from the stage manifest" if rep["part_hash_mismatches"] else ""))
    man = engine.stage_manifest(src["product"])
    tables = [str(t) for t in src["tables"]]
    skip: set[str] = set()
    if x := src.get("exclude_keys_in"):
        other = engine.read_staged(x["product"], str(x["table"]))
        skip = {k for k in map(_int_text, other.column(x["column"]).to_pylist()) if k is not None}
    out: list[dict] = []
    for tid in tables:
        t = engine.read_staged(src["product"], tid, man)
        if "_ord" in t.column_names:
            t = t.sort_by("_ord")
        for row in t.to_pylist():
            if skip and _int_text(row.get(src["native_id"])) in skip:
                continue
            rec = engine.staged_record(row, src["native_id"])
            if rec["geometry"] is None and row.get("_geometry"):  # an outline: its centroid (SPEC-MODEL 9.1), in the staged CRS
                c = shapely.from_wkb(row["_geometry"]).centroid
                rec["geometry"] = [c.x, c.y]
            if len(tables) > 1:
                rec["properties"]["_layer"] = tid
            out.append({"geometry": rec["geometry"], "properties": rec["properties"]})
    return out


FETCHERS = {"wfs": fetch_wfs, "arcgis": fetch_arcgis, "arcgis_gappy": fetch_arcgis_gappy, "csv_zip": fetch_csv_zip,
            "staged": fetch_staged}
PAGED = ("wfs", "arcgis", "arcgis_gappy")


EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+")
REDACTED = "[email removed]"


def redact_emails(records: list[dict]) -> int:
    """Replace e-mail addresses in string values by a marker, in place; returns how many values changed.
    For a source whose free-text fields name private individuals (catalogue `redact_emails: true`):
    the repository holds no personal contact details (SPEC section 13). Nothing else is altered."""
    n = 0
    for r in records:
        for k, v in r["properties"].items():
            if isinstance(v, str) and EMAIL.search(v):
                r["properties"][k] = EMAIL.sub(REDACTED, v)
                n += 1
    return n


def bucket_of(native_id: str, n: int) -> int:
    return zlib.crc32(native_id.encode()) % n


def _json_type(v: object) -> str:
    if isinstance(v, bool):
        return "bool"
    if isinstance(v, int):
        return "int"
    if isinstance(v, float):
        return "float"
    return "string"


def infer_schema(records: list[dict]) -> dict[str, str]:
    """field -> int|float|bool|string|null, widened across all records."""
    seen: dict[str, set[str]] = {}
    for r in records:
        for k, v in r["properties"].items():
            s = seen.setdefault(k, set())
            if v is not None:
                s.add(_json_type(v))
    schema = {}
    for k in sorted(seen):
        t = seen[k]
        if not t:
            schema[k] = "null"
        elif t == {"int"}:
            schema[k] = "int"
        elif t <= {"int", "float"}:
            schema[k] = "float"
        elif t == {"bool"}:
            schema[k] = "bool"
        else:
            schema[k] = "string"
    return schema


# --------------------------------------------------------------------------------------------------
# one source


def _now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def _stamp(t: dt.datetime) -> str:
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def _write_manifest(source_id: str, doc: dict) -> None:
    config.MANIFESTS.mkdir(parents=True, exist_ok=True)
    p = config.MANIFESTS / f"{source_id}.json"
    tmp = p.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(doc, indent=2, sort_keys=True) + "\n")
    tmp.replace(p)


def _swap_raw(source_id: str, buckets: list[list[str]]) -> dict[str, str]:
    """Write the buckets beside raw/<source>/ and swap them in, so raw/ is never half old, half new."""
    raw_dir = config.RAW / source_id
    tmp = config.RAW / f".{source_id}.new"
    old = config.RAW / f".{source_id}.old"
    shutil.rmtree(tmp, ignore_errors=True)
    shutil.rmtree(old, ignore_errors=True)
    tmp.mkdir(parents=True)
    hashes = {}
    for i, lines in enumerate(buckets):
        body = ("\n".join(lines) + "\n").encode()
        name = f"bucket-{i:02d}.ndjson"
        (tmp / name).write_bytes(body)
        hashes[name] = hashlib.sha256(body).hexdigest()
    if raw_dir.exists():
        raw_dir.rename(old)
    tmp.rename(raw_dir)
    shutil.rmtree(old, ignore_errors=True)
    return hashes


def _canonical(source_id: str, src: dict, records: list[dict]) -> tuple[list[list[str]], str, dict]:
    """Buckets of canonical lines, the dataset hash and the counts."""
    id_field = src["native_id"]
    # Upstream layers can repeat a native id (join fan-out, e.g. one row per commodity
    # species). Raw/bronze keep every row; silver collapses to one row per native id.
    keyed: list[tuple[str, str]] = []
    for r in records:
        nid = r["properties"].get(id_field)
        if nid is None:
            raise SourceFailed(f"{source_id}: record without native id field {id_field!r}", "bad_record")
        nid = str(nid)
        if src.get("native_id_last_segment"):  # ids that are URIs: keep the final path segment
            nid = nid.rstrip("/").rsplit("/", 1)[-1]
        if src.get("native_id_normalise") == "int_text":  # "036271" and 36271 are one site (format-2 int_text)
            nid = _int_text(nid)
        keyed.append((nid, json.dumps({"id": nid, **r}, sort_keys=True, ensure_ascii=False)))
    keyed = sorted(set(keyed))  # deterministic order; exact duplicate rows dropped
    ids = {k for k, _ in keyed}
    n = int(src.get("buckets", 1))
    buckets: list[list[str]] = [[] for _ in range(n)]
    for nid, line in keyed:
        buckets[bucket_of(nid, n)].append(line)
    total = hashlib.sha256()
    for lines in buckets:
        total.update(("\n".join(lines) + "\n").encode())
    return buckets, total.hexdigest(), {"rows": len(keyed), "sites": len(ids), "extra_rows_sharing_native_id": len(keyed) - len(ids)}


def _check_counts(source_id: str, src: dict, fetched: int, reported: int | None, old: dict | None, allow_shrink: bool) -> None:
    """Refuse a fetch that is not the whole layer: a count that differs from the service's own, or far fewer rows than
    the last good fetch (a truncated page, a half-loaded layer)."""
    if reported is not None and reported != fetched and not src.get("count_mismatch_reason"):
        raise SourceFailed(f"fetched {fetched} rows but the service reports {reported}; not complete (add "
                           "`count_mismatch_reason` to the catalogue entry only with a written reason)", "count_mismatch", transient=True)
    prev = (old or {}).get("fetched_rows", (old or {}).get("rows"))
    drop = float(src.get("max_row_drop", DEFAULT_MAX_ROW_DROP))
    if prev and not allow_shrink and fetched < prev * (1 - drop):
        raise SourceFailed(f"fetched {fetched} rows, {prev - fetched} fewer than the last good fetch ({prev}), more than "
                           f"max_row_drop {drop:.0%}; kept the last good data (rerun with --allow-shrink {source_id} if the "
                           "publisher really removed them)", "shrink", transient=True)


def mirror_source(source_id: str, *, allow_shrink: bool = False, max_minutes: float | None = None) -> dict:
    """Mirror one source. Returns its outcome (see `outcome`); raises SourceFailed, FetchError or any error on failure,
    leaving raw/<source>/ and the manifest as they were."""
    src = {"id": source_id, **config.all_sources()[source_id]}
    old = config.manifest(source_id)
    run = SourceRun(source_id=source_id)
    minutes = max_minutes if max_minutes is not None else float(src.get("max_minutes", DEFAULT_MAX_MINUTES))
    run.deadline = time.monotonic() + minutes * 60
    if src["kind"] in PAGED:
        run.checkpoint = Checkpoint(source_id, _request_key(src, "records"))
    if src["kind"] == "csv_zip" and old and old.get("http_validators"):
        run.validators = old["http_validators"]
    input_sha = None
    if src["kind"] == "staged":
        from .acquire import staged
        try:
            input_sha = staged.fingerprint(src)
        except staged.StagedUnavailable as e:
            raise SourceFailed(str(e), e.reason) from None
    base = {"source_id": source_id, "rows": (old or {}).get("rows"), "reported_rows": (old or {}).get("reported_rows"),
            "notes": run.notes, "page_size_final": None, "resumed_rows": 0}

    def unchanged_without_fetch(why: str) -> dict:
        updates = {}
        if old and old.get("last_failure"):
            updates["last_failure"] = None
        if updates:
            _write_manifest(source_id, {k: v for k, v in {**old, **updates}.items() if v is not None})
        run.note(why)
        return {**base, "status": "unchanged", "changed": False, "raw_written": False}

    if input_sha is not None and old and old.get("input_sha256") == input_sha:
        return unchanged_without_fetch("staged input tables unchanged (input_sha256); nothing read")
    try:
        records = FETCHERS[src["kind"]](src, run)
    except NotModified as e:
        return unchanged_without_fetch(str(e))
    redacted = redact_emails(records) if src.get("redact_emails") else 0
    reported = reported_count(src)
    try:
        _check_counts(source_id, src, len(records), reported, old, allow_shrink)
    except SourceFailed:
        if run.checkpoint:
            run.checkpoint.clear()  # the pages received are not to be trusted: a retry starts from the first page
        raise
    buckets, digest, counts = _canonical(source_id, src, records)
    bucket_hashes = _swap_raw(source_id, buckets)
    if run.checkpoint:
        run.checkpoint.clear()
    new = {
        "source_id": source_id,
        "url": src["url"],
        "type_name": src.get("type_name"),
        "content_sha256": digest,
        **counts,
        "buckets": bucket_hashes,
        "schema": infer_schema(records),
        "fetched_rows": len(records),
        "reported_rows": reported if reported is not None else len(records),
        "positions": sum(1 for r in records if r.get("geometry")),
        **({"redacted_values": redacted} if src.get("redact_emails") else {}),
        **({"input_sha256": input_sha} if input_sha else {}),
        **({"http_validators": run.new_validators} if run.new_validators else {}),
    }
    changed = old is None or old.get("content_sha256") != new["content_sha256"]
    if changed:
        # Keep the previous schema so `ama.checks` can diff it after the pipeline runs.
        new["previous_schema"] = old.get("schema") if old else None
        new["previous_rows"] = old.get("rows") if old else None
        new["fetched_at"] = _stamp(_now())
        _write_manifest(source_id, new)
    else:
        # Same content: keep the manifest, but record what the cheap skips need next time and clear a past failure.
        doc = {k: v for k, v in old.items() if k != "last_failure"}
        for k in ("input_sha256", "http_validators"):
            if new.get(k):
                doc[k] = new[k]
        if doc != old:
            _write_manifest(source_id, doc)
    log(f"{source_id}: rows={new['rows']} sites={new['sites']} sha256={digest[:12]} changed={str(changed).lower()}")
    return {**base, "status": "ok" if changed else "unchanged", "changed": changed, "raw_written": True,
            "rows": new["rows"], "reported_rows": new["reported_rows"], "page_size_final": run.page_size_final,
            "resumed_rows": run.resumed_rows}


def mirror(source_id: str) -> bool:
    """Mirror one source; True when its content changed. Raises on failure (the CLI isolates sources; see `run`)."""
    return mirror_source(source_id)["changed"]


# --------------------------------------------------------------------------------------------------
# a run over many sources


def _age_days(stamp: str | None, now: dt.datetime) -> float | None:
    if not stamp:
        return None
    try:
        t = dt.datetime.strptime(stamp, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.timezone.utc)
    except ValueError:
        return None
    return round((now - t).total_seconds() / 86400, 2)


def _failure(source_id: str, e: BaseException) -> dict:
    if isinstance(e, SourceFailed):
        reason, transient = e.reason, e.transient
    elif isinstance(e, FetchError):
        reason, transient = (e.reason if e.reason != "http" else "upstream_unavailable"), e.transient
    else:
        reason, transient = "error", False
    msg = str(e) if not isinstance(e, SystemExit) else str(e.code)
    return {"type": type(e).__name__, "message": msg[:500], "reason": reason, "transient": transient}


def _record_failure(source_id: str, outcome: dict, now: dt.datetime) -> None:
    """Keep the last good data and say so: the summary gets `kept`, the manifest `last_failure`."""
    old = config.manifest(source_id)
    has_silver = config.silver_dir(source_id).is_dir() if source_id in config.all_sources() else False
    if not old:
        outcome["status"] = "failed-no-last-good"
        outcome["kept"] = None
        return
    outcome["status"] = "failed-kept-last-good" if has_silver else "failed-no-last-good"
    outcome["kept"] = {"rows": old.get("rows"), "content_sha256": old.get("content_sha256"), "fetched_at": old.get("fetched_at"),
                       "age_days": _age_days(old.get("fetched_at"), now)}
    lf = {"at": _stamp(now), "reason": outcome["error"]["reason"], "error": outcome["error"]["message"][:300],
          "kept_rows": old.get("rows"), "kept_fetched_at": old.get("fetched_at")}
    _write_manifest(source_id, {**old, "last_failure": lf})


def run(source_ids: list[str], *, allow_shrink: set[str] | frozenset = frozenset(), retry_pass: bool = True,
        retry_wait: float = 60.0, summary_path: pathlib.Path | None = None, sleep=time.sleep) -> dict:
    """Mirror each source in turn, isolated from the others; retry the transient failures once at the end; write the
    run summary. Returns the summary."""
    known = config.all_sources()
    started = _now()
    t_run = time.monotonic()
    outcomes: dict[str, dict] = {}

    def attempt(sid: str, n: int) -> dict:
        t0 = time.monotonic()
        before = {h: dict(s) for h, s in CLIENT.stats.items()}
        try:
            if sid not in known:
                raise SourceFailed(f"unknown source {sid!r}", "config")
            o = mirror_source(sid, allow_shrink=("all" in allow_shrink or sid in allow_shrink))
            o["error"] = None
        except KeyboardInterrupt:
            raise
        except BaseException as e:  # noqa: BLE001 - one source failing must not stop the others (SystemExit included)
            log(f"{sid}: FETCH FAILED {type(e).__name__}: {e}")
            o = {"source_id": sid, "status": "failed", "changed": False, "raw_written": False, "rows": None,
                 "reported_rows": None, "notes": [], "error": _failure(sid, e)}
        o["attempts"] = n
        o["seconds"] = round(time.monotonic() - t0 + (outcomes.get(sid, {}).get("seconds") or 0), 1)
        o["requests"] = sum(s["requests"] - before.get(h, {}).get("requests", 0) for h, s in CLIENT.stats.items()) + \
            (outcomes.get(sid, {}).get("requests") or 0)
        return o

    for sid in source_ids:
        outcomes[sid] = attempt(sid, 1)
    again = [sid for sid, o in outcomes.items() if o["status"] == "failed" and o["error"]["transient"]]
    if retry_pass and again:
        log(f"retrying {len(again)} source(s) that failed for a transient reason, in {retry_wait:.0f}s: {' '.join(again)}")
        sleep(retry_wait)
        for sid in again:
            outcomes[sid] = attempt(sid, 2)
    now = _now()
    for sid, o in outcomes.items():
        if o["status"] == "failed":
            if sid in known:
                _record_failure(sid, o, now)
            else:
                o["status"], o["kept"] = "failed-no-last-good", None
        else:
            o.setdefault("kept", None)
    counts = {k: sum(1 for o in outcomes.values() if o["status"] == k)
              for k in ("ok", "unchanged", "failed-kept-last-good", "failed-no-last-good")}
    summary = {
        "version": SUMMARY_VERSION,
        "started_at": _stamp(started),
        "finished_at": _stamp(now),
        "seconds": round(time.monotonic() - t_run, 1),
        "ok": counts["failed-kept-last-good"] + counts["failed-no-last-good"] == 0,
        "changed": any(o["changed"] for o in outcomes.values()),
        "counts": counts,
        "sources": outcomes,
        "hosts": {h: dict(s) for h, s in sorted(CLIENT.stats.items())},
    }
    path = summary_path or pathlib.Path(os.environ.get("AMA_RUN_SUMMARY") or config.RAW / "_run.json")
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n")
    tmp.replace(path)
    width = max((len(s) for s in outcomes), default=10)
    print(f"{'source':<{width}}  {'status':<22} {'rows':>7} {'seconds':>8}")
    for sid, o in outcomes.items():
        print(f"{sid:<{width}}  {o['status']:<22} {o['rows'] if o['rows'] is not None else '-':>7} {o['seconds']:>8}"
              + (f"  {o['error']['reason']}" if o.get("error") else ""))
    print(f"run summary: {path}")
    return summary


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="ama.fetch", description="Mirror sources into raw/ and update their manifests.")
    ap.add_argument("sources", nargs="*", help="source ids (default: every source in the catalogue)")
    ap.add_argument("--summary", type=pathlib.Path, help="where to write the run summary (default raw/_run.json or $AMA_RUN_SUMMARY)")
    ap.add_argument("--allow-shrink", nargs="*", default=[], metavar="SOURCE",
                    help="accept a fetch with far fewer rows than last time for these sources ('all' for every one)")
    ap.add_argument("--no-retry-pass", action="store_true", help="do not try transient failures again at the end")
    ap.add_argument("--retry-wait", type=float, default=60.0, help="seconds before the retry pass (default 60)")
    a = ap.parse_args(argv)
    env_allow = set((os.environ.get("AMA_ALLOW_SHRINK") or "").split())
    ids = a.sources or list(config.all_sources())
    s = run(ids, allow_shrink=set(a.allow_shrink) | env_allow, retry_pass=not a.no_retry_pass, retry_wait=a.retry_wait,
            summary_path=a.summary)
    if gh := os.environ.get("GITHUB_OUTPUT"):
        with open(gh, "a") as f:
            f.write(f"changed={str(s['changed']).lower()}\n")
    return 0 if s["ok"] else 3


if __name__ == "__main__":
    sys.exit(main())
