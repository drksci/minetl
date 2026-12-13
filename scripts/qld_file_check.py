#!/usr/bin/env python3
"""Check whether Queensland (GSQ Open Data Portal) report files download from THIS machine.

Run it as a single file on a home or office connection (not a cloud host):

    python3 qld_file_check.py [--out qld_file_check_report.json]

Standard library only, no repo imports. For each of the RECORDS below it asks the public
catalogue API for the record, then for up to FILES_PER_RECORD files (different formats)
it sends a few 1 KB Range requests:

  * the raw storage URL: one request, status only, body not read;
  * the portal download link built by portal_link() (a copy of ama.qld_links.portal_link),
    following the redirect by hand, honest User-Agent, body read up to 1 KB.

At most one request per second overall, at most two attempts for a network error, never
more than 1 KB read per file. A bot challenge or CAPTCHA is recorded and the script moves
on: nothing is bypassed, no browser is driven, TLS is always verified. The signed URL's
query string is never printed or stored. It prints an aggregate table and writes the
per-file results to the JSON report.
"""
import argparse
import collections
import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

UA = "ama-atlas-reach-check/0.2 (+https://drksci.com/dossier-ama; Abandoned Mines Atlas, non-commercial)"
API = "https://geoscience.data.qld.gov.au/api/3/action/package_show?id="
PORTAL_HOST = "geoscience.data.qld.gov.au"
MAX_BYTES = 1024
MIN_GAP = 1.0  # seconds between any two requests
MAX_HOPS = 3
FILES_PER_RECORD = 3

# Company reports (cr...) and map-collection items (mr...), chosen from the public API on
# 2026-12-13 to span age, format and size: scanned TIFF/JPEG plans, PDFs, ZIPs, a 1905
# report, a report opened that day, and early goldfield maps.
RECORDS = [
    "cr008891",  # 1981, the record verified by hand: zip, tif, json
    "cr006042",  # 1975 Palmer River, many tif
    "cr004237",  # 1972, tif
    "cr033279",  # 2004 Charters Towers, zip + tif
    "cr007475",  # 1989, jpeg + tif
    "cr011462",  # 1982, tiff + jpeg
    "cr040191",  # 2006, pdf
    "cr067749",  # 2013, pdf + zip
    "cr134306",  # opened 2026-12-13: pdf, zip, xlsx
    "mr010354",  # map-collection, Gympie goldfield 1899, pdf
    "mr001909",  # map-collection, Gympie, pdf
]


# --- copy of ama.qld_links.portal_link (tests/test_qld_links.py keeps the two identical) ---
def portal_link(dataset_id, resource_id, raw_url):
    """Portal download link for a report-file URL; a portal URL comes back unchanged."""
    parts = urllib.parse.urlsplit(raw_url)
    if parts.scheme == "https" and parts.hostname == PORTAL_HOST:
        return raw_url
    host = parts.hostname or ""
    marker = ".amazonaws.com/"
    if parts.scheme != "https" or not host.endswith(".amazonaws.com") or marker not in raw_url:
        raise ValueError(f"not a portal or S3 URL: {raw_url[:80]!r}")
    for name, value in (("dataset_id", dataset_id), ("resource_id", resource_id)):
        if not value or any(c in value for c in "/?#% "):
            raise ValueError(f"bad {name}: {value!r}")
    path = raw_url.split(marker, 1)[1]
    if not path or "?" in path or "#" in path:
        raise ValueError(f"S3 URL has no plain object path: {raw_url[:80]!r}")
    q = urllib.parse.quote(urllib.parse.quote("/" + path, safe=""), safe="")
    return "https://" + PORTAL_HOST + f"/data/dataset/{dataset_id}/resource/{resource_id}/download/{q}"
# --- end of copy ---


MAGIC = {  # extension -> predicate on the first bytes
    "pdf": lambda b: b.startswith(b"%PDF"),
    "tif": lambda b: b[:4] in (b"II*\x00", b"MM\x00*"),
    "tiff": lambda b: b[:4] in (b"II*\x00", b"MM\x00*"),
    "jpg": lambda b: b.startswith(b"\xff\xd8\xff"),
    "jpeg": lambda b: b.startswith(b"\xff\xd8\xff"),
    "png": lambda b: b.startswith(b"\x89PNG"),
    "zip": lambda b: b.startswith(b"PK\x03\x04"),
    "docx": lambda b: b.startswith(b"PK\x03\x04"),
    "xlsx": lambda b: b.startswith(b"PK\x03\x04"),
    "json": lambda b: b.lstrip()[:1] in (b"{", b"["),
}


def magic_ok(ext, head):
    """True/False when the first bytes do/don't fit the extension; None when unknown or empty."""
    check = MAGIC.get(ext.lower())
    return None if not head or check is None else bool(check(head))


def extension(res):
    name = urllib.parse.urlsplit(res.get("url") or "").path.rsplit("/", 1)[-1]
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    return ext or (res.get("format") or "").lower()


def pick_files(resources, n=FILES_PER_RECORD):
    """Up to n resources with distinct extensions, skipping the metadata JSON and OCR text."""
    seen, out = set(), []
    for res in resources:
        ext = extension(res)
        name = (res.get("url") or "").lower()
        if not res.get("url") or ext in seen or name.endswith("metadata.json") or name.endswith("_ocr.docx"):
            continue
        seen.add(ext)
        out.append(res)
    return out[:n]


def classify(status, waf, head=b""):
    """ok | challenged | refused | error, from the final status, WAF header and first bytes."""
    low = head.lower()
    if waf == "challenge" or status == 202 or b"captcha" in low or b"awswaf" in low:
        return "challenged"
    if status in (200, 206) and head:
        return "ok"
    if isinstance(status, int):
        return "refused"
    return "error"


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


OPENER = urllib.request.build_opener(_NoRedirect)
_last = [0.0]


def request(url, read=0, ranged=True):
    """One polite request. Returns (status, waf header, redirect target, body bytes <= read).

    Waits so requests are >= MIN_GAP apart; retries only a network error, once. The redirect
    target (a signed URL) is returned for the next hop only; callers never print or store it.
    """
    headers = {"User-Agent": UA}
    if ranged:
        headers["Range"] = f"bytes=0-{MAX_BYTES - 1}"
    for attempt in (1, 2):
        wait = _last[0] + MIN_GAP - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        _last[0] = time.monotonic()
        try:
            with OPENER.open(urllib.request.Request(url, headers=headers), timeout=40) as r:
                return r.status, r.headers.get("x-amzn-waf-action", ""), "", (r.read(read) if read else b"")
        except urllib.error.HTTPError as e:  # 3xx (not followed) and 4xx/5xx
            loc = urllib.parse.urljoin(url, e.headers.get("Location", "")) if e.headers.get("Location") else ""
            body = e.read(read) if read and not loc else b""
            return e.code, e.headers.get("x-amzn-waf-action", ""), loc, body
        except Exception as e:  # noqa: BLE001 - record the kind, never the URL
            if attempt == 2:
                return type(e).__name__, "", "", b""
    return "error", "", "", b""


def get_json(url):
    status, _w, _l, body = request(url, read=8_000_000, ranged=False)
    if status != 200:
        raise RuntimeError(f"catalogue API answered {status}")
    return json.loads(body)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--out", default="qld_file_check_report.json")
    args = ap.parse_args()
    results = []
    for name in RECORDS:
        try:
            pkg = get_json(API + name)["result"]
        except Exception as e:  # noqa: BLE001
            print(f"{name}: catalogue lookup failed ({type(e).__name__})", file=sys.stderr)
            continue
        for res in pick_files(pkg.get("resources", [])):
            raw = res["url"]
            ext = extension(res)
            row = {"record": name, "type": pkg.get("type", ""), "ext": ext, "raw_status": None, "portal_status": None,
                   "final_status": None, "bytes": 0, "magic_ok": None, "waf": "", "outcome": "", "final_host": ""}
            try:
                link = portal_link(pkg["id"], res["id"], raw)
            except ValueError:
                row["outcome"] = "error"
                results.append(row)
                continue
            if link != raw:  # a raw storage URL: one status-only probe, body not read
                row["raw_status"] = request(raw, read=0)[0]
            statuses, waf, host, head = follow_portal(link)
            row.update(portal_status=statuses[0], final_status=statuses[-1], bytes=len(head),
                       magic_ok=magic_ok(ext, head), waf=waf, final_host=host,
                       outcome=classify(statuses[-1], waf, head))
            results.append(row)
    report(results, args.out)


def follow_portal(link):
    """Portal link -> (status per hop, waf header, last host, first <=1 KB). Signed query never stored."""
    statuses, waf, url = [], "", link
    for _ in range(MAX_HOPS + 1):
        status, w, loc, body = request(url, read=MAX_BYTES)
        statuses.append(status)
        waf = waf or w
        if isinstance(status, int) and status in (301, 302, 303, 307, 308) and loc:
            url = loc
            continue
        return statuses, waf, urllib.parse.urlsplit(url).hostname or "", body
    return statuses, waf, urllib.parse.urlsplit(url).hostname or "", b""


def report(results, out):
    def table(title, key):
        c = collections.Counter(str(key(r)) for r in results)
        print(f"{title}: " + (", ".join(f"{k} x{v}" for k, v in sorted(c.items())) or "none"))

    print(f"\nQLD report-file check: {len(results)} files from {len({r['record'] for r in results})} records")
    by = collections.Counter((r["type"], r["ext"], r["outcome"]) for r in results)
    print(f"\n{'type':15} {'ext':6} {'outcome':11} files")
    for (t, e, o), n in sorted(by.items()):
        print(f"{t:15} {e:6} {o:11} {n:>5}")
    print()
    table("raw storage URL status", lambda r: r["raw_status"])
    table("portal link status    ", lambda r: r["portal_status"])
    table("final status          ", lambda r: r["final_status"])
    table("WAF action header     ", lambda r: r["waf"] or "none")
    table("magic bytes match     ", lambda r: r["magic_ok"])
    print(f"bytes read: {sum(r['bytes'] for r in results)} in total (cap {MAX_BYTES} per file)")
    ok = sum(r["outcome"] == "ok" for r in results)
    print(f"\n{ok} of {len(results)} files downloaded their first kilobyte from this connection.")
    print("ok = 200/206 with bytes; challenged = bot challenge or CAPTCHA (recorded, not bypassed);"
          " refused = 4xx/5xx.")
    with open(out, "w") as f:
        json.dump({"checked": time.strftime("%Y-%m-%d", time.gmtime()), "ua": UA, "files": results}, f, indent=1)
    print(f"per-file results: {out}")


if __name__ == "__main__":
    main()
