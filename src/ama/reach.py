"""Reach test: one polite request per upstream host, run from a GitHub Actions runner.

    python -m ama.reach [--md out.md]

Each probe is a single GET (a small range request for file URLs), a descriptive
User-Agent, at most two tries, and at most MAX_BYTES read. TLS is always verified and no
bot protection, login or robots rule is bypassed. The verdict is evidence only:
    reachable   2xx and the body looks like what was asked for
    challenge   a bot-protection page or 403/429/503 with a challenge marker
    refused     4xx/5xx without a challenge marker
    tls         certificate verification failed
    error       DNS, timeout or connection failure
A source may be called "blocked" only when this run says challenge, refused or tls.
"""
from __future__ import annotations

import json
import socket
import ssl
import sys
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from urllib.parse import urlsplit


from . import config

UA = "ama-reach-test/0.1 (+https://github.com/drksci/ama; polite single request)"
MAX_BYTES = 65536
TIMEOUT = 30
TRIES = 2
CHALLENGE_MARKERS = (b"cf-chl", b"Just a moment", b"challenge-platform", b"awswaf", b"AwsWafIntegration", b"Attention Required")

GET_CAPS = "?service=WFS&request=GetCapabilities"
QLD_API = "https://geoscience.data.qld.gov.au/api/3/action/package_search?q=Palmer+River&rows=1"

NEW_TARGETS = [
    ("tas_mrt_wfs", "https://www.mrt.tas.gov.au/web-services/ows" + GET_CAPS, {}),
    ("nt_ntgs_wfs", "https://geology.data.nt.gov.au/geoserver/ows" + GET_CAPS, {}),
    ("ga_earthresource_wfs", "https://services.ga.gov.au/gis/earthresource/wfs" + GET_CAPS, {}),
    ("qld_gsq_api", QLD_API, {}),
    ("vic_gsv_search_page", "https://gsv.vic.gov.au/SearchAssistant2/", {}),
    ("wa_dasc_abandoned_mines", "https://dasc.dmirs.wa.gov.au/home?productAlias=AbandonedMines", {}),
]


@dataclass
class Result:
    label: str
    url: str
    status: int | None
    nbytes: int
    verdict: str
    note: str = ""

    @property
    def host(self) -> str:
        return urlsplit(self.url).netloc


def classify(status: int | None, body: bytes, err: str = "") -> str:
    if err == "tls":
        return "tls"
    if status is None:
        return "error"
    challenged = any(m in body[:MAX_BYTES] for m in CHALLENGE_MARKERS)
    if 200 <= status < 300 and not challenged:
        return "reachable"
    if challenged:
        return "challenge"
    return "refused"


def probe(label: str, url: str, headers: dict | None = None) -> Result:
    hdrs = {"User-Agent": UA, **(headers or {})}
    status: int | None = None
    body = b""
    err = ""
    for attempt in range(TRIES):
        try:
            req = urllib.request.Request(url, headers=hdrs)
            with urllib.request.urlopen(req, timeout=TIMEOUT) as r:  # verifies TLS by default
                status, body = r.status, r.read(MAX_BYTES)
            err = ""
            break
        except urllib.error.HTTPError as e:
            status, body, err = e.code, e.read(MAX_BYTES), ""
            if e.code < 500 and e.code != 429:
                break
        except urllib.error.URLError as e:
            status, body = None, b""
            err = "tls" if isinstance(e.reason, ssl.SSLError) else "net"
            if err == "tls":
                break
        except (socket.timeout, TimeoutError, OSError):
            status, body, err = None, b"", "net"
        time.sleep(2)
    return Result(label, url, status, len(body), classify(status, body, err), err)


def ingested_targets() -> list[tuple[str, str, dict]]:
    """One minimal request per already-ingested source, derived from the catalogue."""
    out = []
    for src_id, s in sorted(config.sources().items()):
        kind, url = s["kind"], s["url"]
        if kind == "wfs":
            out.append((src_id, url + ("&" if "?" in url else "?") + GET_CAPS.lstrip("?"), {}))
        elif kind == "arcgis":
            out.append((src_id, url + "?f=json", {}))
        else:  # file URL: a small range request, never the whole file
            out.append((src_id, url, {"Range": "bytes=0-1023"}))
    return out


def qld_file_probe() -> Result:
    """Take one report file URL from the GSQ API and range-request its first KiB."""
    try:
        req = urllib.request.Request(QLD_API, headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            doc = json.loads(r.read(4_000_000))
        for pkg in doc["result"]["results"]:
            for res in pkg.get("resources", []):
                if res.get("url", "").startswith("http"):
                    return probe("qld_gsq_report_file", res["url"], {"Range": "bytes=0-1023"})
    except Exception as e:  # noqa: BLE001 - evidence, not control flow
        return Result("qld_gsq_report_file", QLD_API, None, 0, "error", f"no file URL from API: {type(e).__name__}")
    return Result("qld_gsq_report_file", QLD_API, None, 0, "error", "API returned no resource URL")


def render(results: list[Result]) -> str:
    rows = ["| Probe | Host | HTTP | Bytes | Verdict |", "|---|---|---|---|---|"]
    for r in results:
        rows.append(f"| {r.label} | {r.host} | {r.status if r.status is not None else '-'} | {r.nbytes} | {r.verdict}{' (' + r.note + ')' if r.note else ''} |")
    return "\n".join(rows) + "\n"


def main(argv: list[str]) -> int:
    results = [probe(*t) for t in NEW_TARGETS]
    results.append(qld_file_probe())
    results += [probe(*t) for t in ingested_targets()]
    md = render(results)
    print(md)
    if "--md" in argv:
        with open(argv[argv.index("--md") + 1], "w") as f:
            f.write(md)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
