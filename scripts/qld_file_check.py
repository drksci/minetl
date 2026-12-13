#!/usr/bin/env python3
"""Check whether Queensland (GSQ Open Data Portal) report files download from THIS machine.

Run on a home or office connection:   python3 scripts/qld_file_check.py
Standard library only. It asks the portal's public catalogue API for a few reports of
different ages and types, then requests the first kilobyte of each attached file two
ways (the storage URL and the portal's download URL), a second apart, and prints a
table. Nothing is saved, nothing is bypassed, no browser is driven.
"""
import collections
import json
import time
import urllib.error
import urllib.parse
import urllib.request

UA = {"User-Agent": "ama-atlas-reach-check/0.1 (+https://drksci.com/dossier-ama)"}
API = "https://geoscience.data.qld.gov.au/api/3/action/package_search?"
QUERIES = [("Palmer River", "fq=type:report"), ("Charters Towers", "fq=type:report"), ("Gympie", "fq=type:map-collection"),
           ("gold", "fq=type:report&sort=metadata_created+asc"), ("coal", "fq=type:report&sort=metadata_modified+desc")]


def probe(url):
    req = urllib.request.Request(url, headers={**UA, "Range": "bytes=0-1023"})
    try:
        with urllib.request.urlopen(req, timeout=40) as r:
            return r.status, r.headers.get("x-amzn-waf-action", ""), len(r.read(1024))
    except urllib.error.HTTPError as e:
        return e.code, e.headers.get("x-amzn-waf-action", ""), 0
    except Exception as e:  # noqa: BLE001 - report whatever went wrong
        return type(e).__name__, "", 0


rows = []
for q, extra in QUERIES:
    with urllib.request.urlopen(urllib.request.Request(API + "q=" + urllib.parse.quote(q) + "&rows=2&" + extra, headers=UA), timeout=60) as r:
        packages = json.load(r)["result"]["results"]
    for pkg in packages:
        seen = {}
        for res in pkg.get("resources", []):
            seen.setdefault((res.get("format") or "").upper(), res)
        for fmt, res in list(seen.items())[:3]:
            signed = any(k in (res.get("url") or "") for k in ("Signature=", "Expires=", "X-Amz-"))
            a = probe(res["url"]) if res.get("url") else ("-", "", 0)
            time.sleep(1)
            b = probe(res["download_url"]) if res.get("download_url") else ("-", "", 0)
            time.sleep(1)
            rows.append((pkg["name"], str(pkg.get("open_file_date") or "")[:10], fmt, urllib.parse.urlparse(res.get("url") or "").netloc[:28], signed, a[0], a[2], b[0], b[1]))

print(f"{'record':10} {'date':10} {'fmt':5} {'file host':28} {'signed':6} {'file':>5} {'bytes':>5} {'portal':>6} waf")
for r in rows:
    print(f"{r[0]:10} {r[1]:10} {r[2]:5} {r[3]:28} {str(r[4]):6} {str(r[5]):>5} {r[6]:>5} {str(r[7]):>6} {r[8]}")
print("\nfile URL statuses:  ", dict(collections.Counter(str(r[5]) for r in rows)))
print("portal URL statuses:", dict(collections.Counter(str(r[7]) for r in rows)))
print("200 or 206 with bytes means the file downloads from here; 403 or 202 'challenge' means it is refused.")
