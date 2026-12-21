"""Land the publisher's full product as evidence (SPEC-INGEST section 4).

    python -m ama.sync --product au_qld_miningresources [--table 12] [--discover-only] [--store <base>]

Discover every table of a product, fetch what changed, write evidence (content-addressed) and the manifest
(data/manifests/products/<product>.json), print one line per table (aggregates only). Exit 1 when a product
fails; the other products continue. A product that reaches its budget is `partial` with what is missing.
"""

from __future__ import annotations

import argparse
import datetime as dt
import functools
import os
import pathlib
import sys
import time

from .acquire import catalog, evidence, manifest
from .acquire import adapters as adapter_registry
from .acquire.adapters import pinned
from .acquire.ladder import Budget, BudgetReached, Http, HttpError, Ladder, PinNeeded

# Waits (seconds) before discovery is tried again after a transport failure or a 5xx: the client's own retries cover
# a few minutes; a host that drops connections for longer (SARIG, run 49191178838: a TLS handshake timeout and a reset
# for about 20 minutes) gets these. A product may set `discovery_waits: [...]`.
DISCOVERY_WAITS = (300, 900)


class CountMismatch(Exception):
    pass


class Observer:
    """Reads the rows as they stream into the writer: the fields actually seen (name, JSON types, in first-seen
    order) and, for a WFS type with no declared key, whether the feature ids are distinct."""

    def __init__(self, track_ids: bool):
        self.fields: dict[str, set] = {}
        self.ids: set = set()
        self.dupes = 0
        self.track_ids = track_ids

    def __call__(self, rows):
        for row in rows:
            for name, v in (row.get("properties") or row.get("attributes") or {}).items():
                self.fields.setdefault(name, set()).add(_json_type(v))
            if self.track_ids:
                i = row.get("id")
                self.dupes += i in self.ids
                self.ids.add(i)
            yield row

    def observed(self) -> list[dict]:
        return [{"name": n, "types": sorted(t)} for n, t in self.fields.items()]


def _json_type(v) -> str:
    return (
        "null"
        if v is None
        else "boolean"
        if isinstance(v, bool)
        else "integer"
        if isinstance(v, int)
        else "number"
        if isinstance(v, float)
        else "string"
        if isinstance(v, str)
        else "array"
        if isinstance(v, list)
        else "object"
    )


def _iso(now: dt.datetime) -> str:
    return now.strftime("%Y-%m-%dT%H:%M:%SZ")


def _excluded(p: dict, t) -> str | None:
    if t.kind == "group":
        return "group layer: holds no rows of its own"
    if reason := (p.get("exclude") or {}).get(t.id):
        return reason
    if t.kind == "refused":
        return None  # not excluded without a written reason: it is reported as a failure below
    if p["tables"] != "all" and t.id not in p["tables"]:
        return "not in the product's table list"
    return None


def _describe(t, reason: str | None) -> dict:
    return {
        "name": t.name,
        "rows": t.rows,
        "geometry": t.geometry,
        "modified": t.modified,
        "key": t.key,
        "fields": [f["name"] for f in t.fields],
        "excluded": reason,
    }


@functools.lru_cache(maxsize=1)
def _held_paths() -> frozenset:
    """Object paths the evidence bucket already holds: the file named by AMA_EVIDENCE_HELD (`ama.acquire.hub list`),
    one path per line. Empty outside the workflow."""
    f = os.environ.get("AMA_EVIDENCE_HELD")
    if not f or not pathlib.Path(f).is_file():
        return frozenset()
    return frozenset(line.strip() for line in pathlib.Path(f).read_text().splitlines() if line.strip())


def _held(uri: str) -> bool:
    return uri.removeprefix("ama://evidence/") in _held_paths()


def _fresh(entry: dict | None, t, p: dict, now: dt.datetime, store=None) -> bool:
    """Skip a table whose publisher count and date are unchanged, whose copy is younger than max_age, and whose
    every object the manifest names exists in the store being written (an empty folder or bucket means fetch)."""
    if not entry or not entry.get("objects"):
        return False
    if store is not None and not all(store.exists(o["uri"]) or _held(o["uri"]) for o in entry["objects"]):
        return False
    if p["adapter"] == "package" and p.get("mode") not in ("ckan_search", "dspace_search"):
        return False  # a file is verified against its pin (or fetched) every run; it costs nothing when pinned
    age = now - dt.datetime.strptime(entry["fetched"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.timezone.utc)
    return (
        entry.get("rows_published") == t.rows
        and entry.get("modified") == t.modified
        and age < dt.timedelta(days=catalog.max_age_days(p))
    )


def _land(store, pid: str, p: dict, t, fetched, previous: dict | None, now: dt.datetime) -> dict:
    objects = []
    landed = None
    if fetched.rows is not None:
        w = evidence.TableWriter()
        obs = Observer(track_ids=p["adapter"] == "wfs_service" and not t.key)
        w.add(obs(fetched.rows))
        landed = w.rows
        if obs.dupes:
            raise CountMismatch(
                f"{obs.dupes:,} feature ids repeat and no `keys:` is declared for {t.id}: paging without a sort key is not safe here"
            )
        reason = (p.get("count_mismatch_reason") or {}).get(t.id)
        if t.rows is not None and landed != t.rows and not reason:
            raise CountMismatch(f"landed {landed:,} rows, the publisher counts {t.rows:,}")
        objects.append(w.commit(store, pid, t.id))
    if fetched.original is not None:
        objects.append(evidence.write_original(store, pid, *fetched.original))
    if fetched.meta is not None:
        objects.append(evidence.write_meta(store, pid, t.id, *fetched.meta))
    entry = {
        "objects": [
            {
                "role": o.role,
                "uri": o.uri,
                "sha256": o.sha256,
                "hash_of": "ndjson" if o.role == "data" else "bytes",
                "bytes": o.bytes,
                **({"rows": o.rows} if o.rows is not None else {}),
            }
            for o in objects
        ],
        "rows_landed": landed,
        "rows_published": t.rows,
        "fields": t.fields,
        "geometry": t.geometry,
        "key": t.key,
        "crs": fetched.crs,
        "modified": t.modified,
        "access_step": fetched.step,
        "access": fetched.attempts,
        "fetched": _iso(now),
        "geometry_gaps": fetched.gaps,
    }
    if landed is not None and not t.fields:
        entry["fields_observed"] = obs.observed()  # the service declared none: the names and order seen in the rows
    if (p.get("count_mismatch_reason") or {}).get(t.id):
        entry["count_mismatch_reason"] = p["count_mismatch_reason"][t.id]
    if previous:
        same = [o["sha256"] for o in previous["objects"]] == [o["sha256"] for o in entry["objects"]]
        for key, was, old in (
            ("previous_fields", "fields", "previous_fields"),
            ("previous_rows", "rows_landed", "previous_rows"),
        ):
            value = previous.get(old) if same else previous.get(was)
            if value is not None:
                entry[key] = value
    return entry


def _transient(e: HttpError) -> bool:
    return e.status is None or e.status in (429, 500, 502, 503, 504)


def _discover(pid: str, p: dict, adapter, http: Http, out, sleep) -> list:
    """The adapter's discovery, tried again after each of the product's discovery waits while it fails transiently."""
    waits = [float(w) for w in p.get("discovery_waits", DISCOVERY_WAITS)]
    for i in range(len(waits) + 1):
        try:
            return adapter.discover(p, http)
        except HttpError as e:
            if i == len(waits) or not _transient(e):
                raise
            out(f"{pid}: discovery failed ({e}), trying again in {waits[i]:g}s"[:300])
            sleep(waits[i])
    raise AssertionError


def sync_product(
    pid: str,
    p: dict,
    store,
    *,
    only: str | None = None,
    discover_only: bool = False,
    force: bool = False,
    now: dt.datetime | None = None,
    http: Http | None = None,
    ladder: Ladder | None = None,
    root=None,
    out=print,
    sleep=time.sleep,
) -> dict:
    """Run one product. Returns {"status", "landed", "skipped", "failed", "missing", "repin"}."""
    now = now or dt.datetime.now(dt.timezone.utc)
    budget = Budget(**p["budget"])
    http = http or Http(budget=budget, pause=float(p.get("pause", 0.5)), timeout=int(p.get("timeout", 300)))
    http.budget = http.budget or budget
    adapter = adapter_registry.get(p["adapter"])
    result = {
        "status": "complete",
        "landed": 0,
        "skipped": 0,
        "failed": 0,
        "missing": 0,
        "repin": None,
        "pin_needed": False,
        "tables": [],
    }
    doc = manifest.load(pid, root) or manifest.new(pid, p)
    try:
        tables = _discover(pid, p, adapter, http, out, sleep)
    except BudgetReached as e:
        out(f"{pid}: discovery stopped, {e}")
        return {**result, "status": "partial", "missing": 1}
    except Exception as e:  # noqa: BLE001 - one product failing must not stop the others
        out(f"{pid}: discovery failed, {type(e).__name__}: {e}"[:300])
        return {**result, "status": "failed", "failed": 1}
    previously = set(doc.get("discovered", {}))
    doc["discovered"] = {t.id: _describe(t, _excluded(p, t)) for t in tables}
    doc["gone"] = sorted(previously - set(doc["discovered"]))
    result["tables"] = [(t.id, t.name, t.rows, t.geometry, doc["discovered"][t.id]["excluded"]) for t in tables]
    if discover_only:
        if not doc[
            "tables"
        ]:  # a product not yet landed: record what the publisher lists, so the matrix shows it with its count
            doc["status"] = "discovered"
            doc["store"] = "hub" if os.environ.get("GITHUB_ACTIONS") == "true" else "local"
            manifest.save(doc, root)
        return result
    todo = [t for t in tables if not doc["discovered"][t.id]["excluded"] and (only is None or t.id == only)]
    doc["failed"], doc["missing"] = {}, {}
    for t in [t for t in todo if t.kind == "refused"]:
        doc["failed"][t.id] = f"the service refuses it ({t.extra['error']}); exclude it in the catalogue with a reason"[
            :300
        ]
        result["failed"] += 1
        out(f"{pid} {t.id}: FAILED {doc['failed'][t.id]}")
    todo = [t for t in todo if t.kind != "refused"]
    for i, t in enumerate(todo):
        entry = doc["tables"].get(t.id)
        if not force and _fresh(entry, t, p, now, store):
            result["skipped"] += 1
            out(f"{pid} {t.id}: unchanged, skipped ({t.rows:,} rows)")
            continue
        try:
            fetched = (
                adapter.fetch(p, t, http, store, ladder)
                if p["adapter"] == "package"
                else adapter.fetch(p, t, http, store)
            )
            doc["tables"][t.id] = _land(store, pid, p, t, fetched, entry, now)
            e = doc["tables"][t.id]
            size = sum(o["bytes"] for o in e["objects"] if o["role"] != "meta")
            gaps = f", {e['geometry_gaps']:,} without geometry" if e["geometry_gaps"] else ""
            rows = f"{e['rows_landed']:,} of {t.rows:,} rows" if e["rows_landed"] is not None else f"{size:,} bytes"
            out(f"{pid} {t.id}: landed {rows}, step {e['access_step']}{gaps}")
            result["landed"] += 1
        except PinNeeded as err:
            doc["missing"][t.id] = f"pinned copy needed: {err}"
            result["pin_needed"] = True
            out(f"{pid} {t.id}: pinned copy needed (no access step delivered it; supply one with --pin-url)")
        except BudgetReached as err:
            for rest in todo[i:]:
                doc["missing"][rest.id] = f"not reached: {err}"
            result["missing"] = len(todo) - i
            out(f"{pid}: partial, {err}; {len(todo) - i} table(s) not reached")
            break
        except Exception as err:  # noqa: BLE001
            doc["failed"][t.id] = f"{type(err).__name__}: {err}"[:300]
            result["failed"] += 1
            out(f"{pid} {t.id}: FAILED {type(err).__name__}: {err}"[:300])
    if p["adapter"] == "package" and p.get("pin") and doc["discovered"]:
        t = tables[0]
        result["repin"] = pinned.metadata_change(p["pin"], t.extra.get("listed", {}))
        if result["repin"]:
            out(f"{pid}: re-pin needed, {result['repin']}")
    result["missing"] = max(result["missing"], len(doc["missing"]))
    result["status"] = "failed" if result["failed"] else "partial" if doc["missing"] else "complete"
    doc["status"] = result["status"]
    doc["store"] = (
        "hub" if os.environ.get("GITHUB_ACTIONS") == "true" else "local"
    )  # a session's objects are on this disk only
    manifest.save(doc, root)
    return result


def store_pinned_copy(pid: str, p: dict, url: str, store, http: Http | None = None) -> str:
    """An owner-supplied copy (D83 step 5): download `url` with a plain request, accept it only when its sha256 and
    size equal the product's pin, then store it as evidence. Returns the object's uri."""
    import hashlib
    import pathlib
    import tempfile
    from .acquire.adapters import package

    pin = p.get("pin")
    if p["adapter"] != "package" or not pin:
        raise SystemExit(f"{pid} has no pin: pin_url only supplies a pinned package")
    with tempfile.TemporaryDirectory(prefix="ama-pin-") as tmp:
        dest = pathlib.Path(tmp) / "copy"
        (http or Http(pause=1.0)).download(url, dest)
        data = dest.read_bytes()
    if hashlib.sha256(data).hexdigest() != pin["sha256"] or len(data) != pin["bytes"]:
        raise SystemExit(
            f"{pid}: the copy at the given URL does not match the pin ({len(data):,} bytes, "
            f"sha256 {hashlib.sha256(data).hexdigest()[:12]}…); nothing stored"
        )
    return evidence.write_original(store, pid, data, package.ext_of(p)).uri


def _markdown(pid: str, rows) -> str:
    lines = [
        f"| {pid} | `{tid}` | {name} | {'' if n is None else f'{n:,}'} | {geom or ''} | {reason or 'to land'} |"
        for tid, name, n, geom, reason in rows
    ]
    return "\n".join(lines)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="ama.sync", description=__doc__.split("\n\n")[0])
    ap.add_argument("--product", action="append", help="product id (repeat; default all)")
    ap.add_argument("--table")
    ap.add_argument(
        "--discover-only", action="store_true", help="list the tables and the publisher's counts; write nothing"
    )
    ap.add_argument("--force", action="store_true", help="fetch even when the count and date are unchanged")
    ap.add_argument("--store", help="evidence base (path or fsspec URL); default catalog/storage.yaml")
    ap.add_argument(
        "--pin-url",
        help="with one --product: store an owner-supplied copy fetched from this URL, only if it matches the pin",
    )
    ap.add_argument("--markdown", action="store_true", help="with --discover-only, print table rows for a pull request")
    a = ap.parse_args(argv)
    products = catalog.load()
    if a.pin_url:
        if not a.product or len(a.product) != 1 or a.product[0] not in products:
            ap.error("--pin-url needs exactly one known --product")
        print(
            "stored "
            + store_pinned_copy(a.product[0], products[a.product[0]], a.pin_url, evidence.evidence_store(a.store))
        )
        return 0
    ids = a.product or sorted(products)
    unknown = [i for i in ids if i not in products]
    if unknown:
        ap.error(f"unknown product: {', '.join(unknown)}")
    store = None if a.discover_only else evidence.evidence_store(a.store)
    failed, repin, pin_needed = [], [], []
    for pid in ids:
        r = sync_product(pid, products[pid], store, only=a.table, discover_only=a.discover_only, force=a.force)
        if a.discover_only:
            if a.markdown:
                print(_markdown(pid, r["tables"]))
            else:
                for tid, name, n, geom, reason in r["tables"]:
                    print(
                        f"{pid} {tid}: {'' if n is None else f'{n:,} rows'} {geom or ''} {('excluded: ' + reason) if reason else ''}".rstrip()
                    )
        print(
            f"{pid}: {r['status']}, landed {r['landed']}, skipped {r['skipped']}, failed {r['failed']}, not reached {r['missing']}"
        )
        if r["status"] == "failed":
            failed.append(pid)
        if r["repin"]:
            repin.append(pid)
        if r["pin_needed"]:
            pin_needed.append(pid)
    if out := os.environ.get("GITHUB_OUTPUT"):
        with open(out, "a") as f:
            f.write(f"repin={' '.join(repin)}\nfailed={' '.join(failed)}\npin_needed={' '.join(pin_needed)}\n")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
