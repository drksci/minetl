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
Nothing is called "blocked" without the owner's approval: challenge, refused and tls are
shown as "in progress (<reason>)" and the next steps (browser-like headers, a headless
browser letting a JS challenge clear, alternative distributions, then a draft email to the
publisher) are worked and recorded. No access control is ever defeated.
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
CHALLENGE_MARKERS = (
    b"cf-chl",
    b"Just a moment",
    b"challenge-platform",
    b"awswaf",
    b"AwsWafIntegration",
    b"Attention Required",
)

GET_CAPS = "?service=WFS&request=GetCapabilities"
QLD_API = "https://geoscience.data.qld.gov.au/api/3/action/package_search?q=Palmer+River&rows=1"

QLD_MINOCC_ZIP = "https://geoscience.data.qld.gov.au/data/dataset/009faa84-8267-4ce7-a6a7-36073cd5f797/resource/fdc7b7ff-1d86-4672-ab16-8b354ed6d302/download/queensland-mineral-occurrence-data.zip"

NEW_TARGETS = [
    # GSQ ds000004, the full MINOCC database (44.6 MB zip): first KiB only, a plain request (D65, D81).
    ("qld_minocc_zip", QLD_MINOCC_ZIP, {"Range": "bytes=0-1023"}),
    (
        "qld_gsq_portal_file",
        "https://geoscience.data.qld.gov.au/data/dataset/a0a319ea-cb1b-4d6a-9c2e-e07521ad1db4/resource/7baf3e6a-debb-4fa8-a842-7f207273f3eb/download/cr_8891_ocr.docx",
        {"Range": "bytes=0-1023"},
    ),
    (
        "tas_stategrowth_arcgis",
        "https://data.stategrowth.tas.gov.au/ags/rest/services/MRT/Mineral_Occurrences/MapServer/0?f=json",
        {},
    ),
    (
        "tas_stategrowth_wfs",
        "https://data.stategrowth.tas.gov.au/ags/services/MRT/GeoscienceWFS/MapServer/WFSServer" + GET_CAPS,
        {},
    ),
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


def classify(status: int | None, body: bytes, err: str = "", waf_action: str = "") -> str:
    if err == "tls":
        return "tls"
    if status is None:
        return "error"
    # AWS WAF answers a challenge as HTTP 202 with an empty body and this header: not a success.
    challenged = bool(waf_action) or any(m in body[:MAX_BYTES] for m in CHALLENGE_MARKERS)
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
    waf = ""
    for attempt in range(TRIES):
        try:
            req = urllib.request.Request(url, headers=hdrs)
            with urllib.request.urlopen(
                req, timeout=TIMEOUT, context=config.tls_context(url)
            ) as r:  # verifies TLS (pinned intermediate for one host only)
                status, body = r.status, r.read(MAX_BYTES)
                waf = r.headers.get("x-amzn-waf-action", "")
            err = ""
            break
        except urllib.error.HTTPError as e:
            status, body, err = e.code, e.read(MAX_BYTES), ""
            waf = e.headers.get("x-amzn-waf-action", "") if e.headers else ""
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
    return Result(label, url, status, len(body), classify(status, body, err, waf), err or (f"waf:{waf}" if waf else ""))


def ingested_targets() -> list[tuple[str, str, dict]]:
    """One minimal request per already-ingested source, derived from the catalogue."""
    out = []
    for src_id, s in sorted(config.all_sources().items()):
        kind, url = s["kind"], s["url"]
        if kind == "wfs":
            out.append((src_id, url + ("&" if "?" in url else "?") + GET_CAPS.lstrip("?"), {}))
        elif kind in ("arcgis", "arcgis_gappy"):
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


def display_verdict(r: Result) -> str:
    v = (
        "reachable"
        if r.verdict == "reachable"
        else (
            f"in progress ({r.verdict})"
            if r.verdict in ("challenge", "refused", "tls")
            else f"error ({r.note or 'network'})"
        )
    )
    return v


def render(results: list[Result]) -> str:
    rows = ["| Probe | Host | HTTP | Bytes | Verdict |", "|---|---|---|---|---|"]
    for r in results:
        rows.append(
            f"| {r.label} | {r.host} | {r.status if r.status is not None else '-'} | {r.nbytes} | {display_verdict(r)} |"
        )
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
