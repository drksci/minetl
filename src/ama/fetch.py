"""Mirror one source into raw/<source>/bucket-NN.ndjson and update its manifest.

    python -m ama.fetch au_sa_mindep

Change detection is by content: upstream WFS/ArcGIS endpoints rarely send ETag or
Last-Modified, so we canonicalise every record (sorted keys, sorted by native id) and
hash it. The manifest (committed) records the dataset hash, per-bucket hashes, row
count and the field->type schema. It is only rewritten when content changes, so an
unchanged upstream produces no git diff.

Records are split into N hash buckets of the native id. Buckets are the unit of
incremental processing (one CocoIndex component each) and of git diffs: a changed
record rewrites one small Parquet file, not the whole dataset.

Exit code 0 on success, 3 if any source failed (others still mirrored); `changed=true|false` is printed and written to
$GITHUB_OUTPUT when present.
"""

from __future__ import annotations

import csv
import datetime as dt
import hashlib
import io
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request
import zipfile
import zlib

from . import config

UA = "ama-mirror/0.1 (+https://github.com/drksci/ama)"


def _get_json(url: str, tries: int = 6) -> dict:
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=120, context=config.tls_context(url)) as r:
                return json.load(r)
        except Exception as e:  # noqa: BLE001 - retry any transport/parse error
            if i == tries - 1:
                raise
            print(f"  retry {i + 1} after {type(e).__name__}: {e}", file=sys.stderr)
            time.sleep(5 * 2**i)
    raise AssertionError


def fetch_wfs(src: dict) -> list[dict]:
    """Page a WFS 2.0 GeoJSON layer, sorted by native id so paging is stable."""
    out: list[dict] = []
    start = 0
    while True:
        q = urllib.parse.urlencode(
            {
                "service": "WFS",
                "version": "2.0.0",
                "request": "GetFeature",
                "typeNames": src["type_name"],
                "outputFormat": "application/json",
                "sortBy": src["native_id"],
                "count": src["page_size"],
                "startIndex": start,
                **({"cql_filter": src["cql_filter"]} if src.get("cql_filter") else {}),  # optional, GeoServer
            }
        )
        page = _get_json(f"{src['url']}?{q}")
        feats = page.get("features", [])
        for f in feats:
            geom = f.get("geometry") or {}
            coords = geom.get("coordinates") if geom.get("type") == "Point" else None
            out.append({"geometry": coords, "properties": f["properties"]})
        print(f"  fetched {len(out)} / {page.get('numberMatched', '?')}", file=sys.stderr)
        if len(feats) < src["page_size"]:
            return out
        start += len(feats)


def _get_bytes(url: str, tries: int = 6) -> bytes:
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=300, context=config.tls_context(url)) as r:
                return r.read()
        except Exception as e:  # noqa: BLE001 - retry any transport error
            if i == tries - 1:
                raise
            print(f"  retry {i + 1} after {type(e).__name__}: {e}", file=sys.stderr)
            time.sleep(5 * 2**i)
    raise AssertionError


def fetch_arcgis(src: dict) -> list[dict]:
    """Page an ArcGIS REST layer /query, ordered by native id, until no exceededTransferLimit.

    Points are requested in outSR=4283 (GDA94 geographic), so geometry is [lon, lat].
    """
    out: list[dict] = []
    offset = 0
    while True:
        q = urllib.parse.urlencode(
            {
                "where": "1=1",
                "outFields": "*",
                "outSR": 4283,
                "returnGeometry": "true",
                "orderByFields": src["native_id"],
                "resultOffset": offset,
                "resultRecordCount": src["page_size"],
                "f": "json",
            }
        )
        page = _get_json(f"{src['url'].rstrip('/')}/query?{q}")
        if "error" in page:
            raise RuntimeError(f"arcgis error: {page['error']}")
        feats = page.get("features", [])
        for f in feats:
            g = f.get("geometry") or {}
            coords = [g["x"], g["y"]] if g.get("x") is not None and g.get("y") is not None else None
            out.append({"geometry": coords, "properties": f.get("attributes", {})})
        print(f"  fetched {len(out)}", file=sys.stderr)
        if not page.get("exceededTransferLimit") or not feats:
            return out
        offset += len(feats)


def _arcgis_query(src: dict, **kw) -> dict:
    q = urllib.parse.urlencode({"f": "json", **kw})
    return _get_json(f"{src['url'].rstrip('/')}/query?{q}")


def fetch_arcgis_gappy(src: dict) -> list[dict]:
    """An ArcGIS layer whose server cannot return geometry for some rows (catalogue `kind: arcgis_gappy`).

    Pass 1 pages every row's attributes by object id (keyset, `src["page_size"]` rows, no geometry), so the
    layer is complete as a table. Pass 2 asks for geometry over object-id windows. A failing window (HTTP 400
    "Failed to execute query") is probed at five single rows (first, quarter, middle, three-quarter, last);
    if all five fail it is taken as failing as a whole (the observed failure is one contiguous block of object ids),
    otherwise it is bisected. A row with no geometry keeps `geometry: null`:
    it is never given a position. One request at a time; the counts are printed and kept in the manifest."""
    oid = src.get("oid_field", "objectid")
    attrs: list[dict] = []
    last = -1
    while True:
        page = _arcgis_query(
            src,
            where=f"{oid}>{last}",
            outFields="*",
            returnGeometry="false",
            orderByFields=oid,
            resultRecordCount=src["page_size"],
        )
        if "error" in page:
            raise RuntimeError(f"arcgis error: {page['error']}")
        feats = page.get("features", [])
        attrs += [f["attributes"] for f in feats]
        print(f"  attributes {len(attrs)}", file=sys.stderr)
        if len(feats) < src["page_size"]:
            break
        last = feats[-1]["attributes"][oid]
    ids = sorted(a[oid] for a in attrs)
    geom: dict[int, list] = {}

    def window(lo: int, hi: int) -> dict | None:  # geometry for oids lo..hi inclusive, or None when the server fails
        page = _arcgis_query(
            src, where=f"{oid}>={lo} AND {oid}<={hi}", outFields=oid, returnGeometry="true", outSR=4283
        )
        if "error" in page:
            return None
        return {
            f["attributes"][oid]: [f["geometry"]["x"], f["geometry"]["y"]]
            for f in page["features"]
            if f.get("geometry") and f["geometry"].get("x") is not None
        }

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
    print(f"  geometry for {len(geom)} of {len(ids)} rows", file=sys.stderr)
    return [{"geometry": geom.get(a[oid]), "properties": a} for a in attrs]


def _zone_epsg(zone: int, coords: dict) -> int:
    """EPSG of a zoned projected CRS: `epsg_base + zone` (e.g. 28300 for MGA94, 32700 for
    WGS84 UTM south). Country-neutral: the base comes from the catalogue."""
    return int(coords["epsg_base"]) + zone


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
                from pyproj import Transformer

                key = int(zn)
                if key not in tf:
                    tf[key] = Transformer.from_crs(_zone_epsg(key, coords), int(coords["to_epsg"]), always_xy=True)
                lon, lat = tf[key].transform(float(e), float(n))
                geom = [round(lon, 7), round(lat, 7)]
        out.append({"geometry": geom, "properties": props})
    return out


def fetch_csv_zip(src: dict) -> list[dict]:
    return parse_csv_zip(_get_bytes(src["url"]), src)


def reported_count(src: dict) -> int | None:
    """The service's own count of the layer, to prove a fetch is complete: ArcGIS `returnCountOnly`, WFS
    `numberMatched` (one row requested). None for a download (its row count is the parsed row count)."""
    if src["kind"] in ("arcgis", "arcgis_gappy"):
        page = _get_json(
            f"{src['url'].rstrip('/')}/query?"
            + urllib.parse.urlencode({"where": "1=1", "returnCountOnly": "true", "f": "json"})
        )
        if "error" in page:
            raise RuntimeError(f"arcgis error: {page['error']}")
        return int(page["count"])
    if src["kind"] == "wfs":
        q = urllib.parse.urlencode(
            {
                "service": "WFS",
                "version": "2.0.0",
                "request": "GetFeature",
                "typeNames": src["type_name"],
                "outputFormat": "application/json",
                "count": 1,
                **({"cql_filter": src["cql_filter"]} if src.get("cql_filter") else {}),
            }
        )
        page = _get_json(f"{src['url']}?{q}")
        n = page.get("numberMatched", page.get("totalFeatures"))
        return int(n) if isinstance(n, (int, float)) else None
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


def fetch_staged(src: dict) -> list[dict]:
    """Re-read evidence already landed by `ama.sync` and staged by `ama.stage` (the local, git-ignored stage layer):
    the rows of `src["tables"]` of `src["product"]`, in bronze's record shape. Never touches the network. With several
    tables each record gains `_layer` (the table id); `exclude_keys_in: {product, table, column}` drops rows whose
    native id (int_text) is a key of that staged table."""
    import shapely

    from .model import engine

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
            if rec["geometry"] is None and row.get(
                "_geometry"
            ):  # an outline: its centroid (SPEC-MODEL 9.1), in the staged CRS
                c = shapely.from_wkb(row["_geometry"]).centroid
                rec["geometry"] = [c.x, c.y]
            if len(tables) > 1:
                rec["properties"]["_layer"] = tid
            out.append({"geometry": rec["geometry"], "properties": rec["properties"]})
    return out


FETCHERS = {
    "wfs": fetch_wfs,
    "arcgis": fetch_arcgis,
    "arcgis_gappy": fetch_arcgis_gappy,
    "csv_zip": fetch_csv_zip,
    "staged": fetch_staged,
}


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


def mirror(source_id: str) -> bool:
    src = config.all_sources()[source_id]
    records = FETCHERS[src["kind"]](src)
    redacted = redact_emails(records) if src.get("redact_emails") else 0
    # Completeness: rows fetched (before de-duplication) must equal the service's own count, unless the
    # catalogue gives a written reason (`count_mismatch_reason`).
    reported = reported_count(src)
    if reported is not None and reported != len(records) and not src.get("count_mismatch_reason"):
        raise SystemExit(
            f"{source_id}: fetched {len(records)} rows but the service reports {reported}; "
            "not complete (add `count_mismatch_reason` to the catalogue entry only with a written reason)"
        )
    id_field = src["native_id"]
    # Upstream layers can repeat a native id (join fan-out, e.g. one row per commodity
    # species). Raw/bronze keep every row; silver collapses to one row per native id.
    keyed: list[tuple[str, str]] = []
    for r in records:
        nid = r["properties"].get(id_field)
        if nid is None:
            raise SystemExit(f"{source_id}: record without native id field {id_field!r}")
        nid = str(nid)
        if src.get("native_id_last_segment"):  # ids that are URIs: keep the final path segment
            nid = nid.rstrip("/").rsplit("/", 1)[-1]
        if src.get("native_id_normalise") == "int_text":  # "036271" and 36271 are one site (format-2 int_text)
            nid = _int_text(nid)
        keyed.append((nid, json.dumps({"id": nid, **r}, sort_keys=True, ensure_ascii=False)))
    keyed = sorted(set(keyed))  # deterministic order; exact duplicate rows dropped
    ids = {k for k, _ in keyed}
    dupes = len(keyed) - len(ids)

    n = int(src.get("buckets", 1))
    buckets: list[list[str]] = [[] for _ in range(n)]
    for nid, line in keyed:
        buckets[bucket_of(nid, n)].append(line)

    raw_dir = config.RAW / source_id
    raw_dir.mkdir(parents=True, exist_ok=True)
    for old in raw_dir.glob("bucket-*.ndjson"):
        old.unlink()
    bucket_hashes = {}
    total = hashlib.sha256()
    for i, lines in enumerate(buckets):
        body = ("\n".join(lines) + "\n").encode()
        name = f"bucket-{i:02d}.ndjson"
        (raw_dir / name).write_bytes(body)
        bucket_hashes[name] = hashlib.sha256(body).hexdigest()
        total.update(body)

    new = {
        "source_id": source_id,
        "url": src["url"],
        "type_name": src.get("type_name"),
        "content_sha256": total.hexdigest(),
        "rows": len(keyed),
        "sites": len(ids),
        "extra_rows_sharing_native_id": dupes,
        "buckets": bucket_hashes,
        "schema": infer_schema(records),
        "fetched_rows": len(records),
        "reported_rows": reported if reported is not None else len(records),
        "positions": sum(1 for r in records if r.get("geometry")),
        **({"redacted_values": redacted} if src.get("redact_emails") else {}),
    }
    old = config.manifest(source_id)
    changed = old is None or old.get("content_sha256") != new["content_sha256"]
    if changed:
        # Keep the previous schema so `ama.checks` can diff it after the pipeline runs.
        new["previous_schema"] = old.get("schema") if old else None
        new["previous_rows"] = old.get("rows") if old else None
        new["fetched_at"] = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        config.MANIFESTS.mkdir(parents=True, exist_ok=True)
        (config.MANIFESTS / f"{source_id}.json").write_text(json.dumps(new, indent=2, sort_keys=True) + "\n")
    print(
        f"{source_id}: rows={new['rows']} sites={new['sites']} sha256={new['content_sha256'][:12]} changed={str(changed).lower()}"
    )
    if gh := os.environ.get("GITHUB_OUTPUT"):
        with open(gh, "a") as f:
            f.write(f"changed={str(changed).lower()}\n")
    return changed


if __name__ == "__main__":
    failed = []
    for sid in sys.argv[1:] or list(config.all_sources()):
        try:
            mirror(sid)
        except Exception as e:  # noqa: BLE001 - one source being down must not stop the others
            print(f"{sid}: FETCH FAILED {type(e).__name__}: {e}", file=sys.stderr)
            failed.append(sid)
    sys.exit(3 if failed else 0)
