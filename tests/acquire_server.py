"""A local HTTP server that behaves like the three kinds of upstream (ArcGIS, WFS, a file) for the offline tests of
src/ama/acquire. Counts requests per path; switches on the odd behaviours the adapters must survive."""

from __future__ import annotations

import http.server
import json
import re
import threading
import urllib.parse

PKG = b"PK\x03\x04 a small original file " * 40
ALT = b"the same product from another distribution"

GROUP = {"id": 0, "name": "Group", "type": "Group Layer"}
POINTS = 5  # layer 1, complete
GAPPY = 7  # layer 2, geometry refused for object ids 3..5
TABLE = 4  # layer 3, a non-spatial table
GAP_IDS = {3, 4, 5}


def _layer(i: int, name: str, geometry: str | None, count_field=True) -> dict:
    d = {
        "id": i,
        "name": name,
        "type": "Feature Layer" if geometry else "Table",
        "geometryType": geometry,
        "maxRecordCount": 3,
        "fields": [{"name": "oid", "type": "esriFieldTypeOID"}, {"name": "label", "type": "esriFieldTypeString"}],
        "sourceSpatialReference": {"wkid": 4283},
        "editingInfo": {"dataLastEditDate": 1700000000000},
    }
    return d


LAYERS = {
    1: _layer(1, "Points", "esriGeometryPoint"),
    2: _layer(2, "Gappy points", "esriGeometryPoint"),
    3: _layer(3, "A table", None),
    0: GROUP,
}
ROWS = {1: POINTS, 2: GAPPY, 3: TABLE}


def _wfs_rows(n: int) -> list[dict]:
    return [
        {
            "type": "Feature",
            "id": f"T.{i}",
            "geometry": {"type": "Point", "coordinates": [140 + i, -20]},
            "properties": {"code": i, "label": f"row {i}"},
        }
        for i in range(1, n + 1)
    ]


WFS_ROWS = {"ns:Alpha": _wfs_rows(5), "ns:Beta": _wfs_rows(3)}

CAPS = """<?xml version="1.0"?>
<wfs:WFS_Capabilities xmlns:wfs="http://www.opengis.net/wfs/2.0" xmlns:ows="http://www.opengis.net/ows/1.1"
  xmlns:xlink="http://www.w3.org/1999/xlink" xmlns:fes="http://www.opengis.net/fes/2.0" version="2.0.0">
  <ows:ServiceIdentification><ows:Title>Test</ows:Title><ows:ServiceType>WFS</ows:ServiceType><ows:ServiceTypeVersion>2.0.0</ows:ServiceTypeVersion></ows:ServiceIdentification>
  <ows:OperationsMetadata><ows:Operation name="GetCapabilities"><ows:DCP><ows:HTTP><ows:Get xlink:href="http://x/wfs"/></ows:HTTP></ows:DCP></ows:Operation></ows:OperationsMetadata>
  <wfs:FeatureTypeList>
    <wfs:FeatureType><wfs:Name>ns:Alpha</wfs:Name><wfs:Title>Alpha</wfs:Title><wfs:DefaultCRS>urn:ogc:def:crs:EPSG::4283</wfs:DefaultCRS></wfs:FeatureType>
    <wfs:FeatureType><wfs:Name>ns:Beta</wfs:Name><wfs:Title>Beta</wfs:Title><wfs:DefaultCRS>urn:ogc:def:crs:EPSG::4283</wfs:DefaultCRS></wfs:FeatureType>
  </wfs:FeatureTypeList>
</wfs:WFS_Capabilities>"""

DESCRIBE = """<?xml version="1.0"?><xsd:schema xmlns:xsd="http://www.w3.org/2001/XMLSchema" xmlns:gml="http://www.opengis.net/gml/3.2" xmlns:ns="urn:ns">
<xsd:complexType name="T"><xsd:complexContent><xsd:extension base="gml:AbstractFeatureType"><xsd:sequence>
<xsd:element name="code" type="xsd:int"/><xsd:element name="label" type="xsd:string"/><xsd:element name="geom" type="gml:PointPropertyType"/>
</xsd:sequence></xsd:extension></xsd:complexContent></xsd:complexType></xsd:schema>"""


class Upstream:
    """`with Upstream() as up:` then `up.url`. `up.hits[path]` counts requests; toggles are plain attributes."""

    def __init__(self):
        self.hits: dict[str, int] = {}
        self.arc_down = 0  # the MapServer root answers its next n requests with HTTP 503 (a host that is down)
        self.arc_short = False  # layer 1 returns one row fewer than it counts
        self.arc_flaky = 0  # layer 1 answers its next n queries with an error body and HTTP 200 (a passing overload)
        self.arc_big = None  # (oid, n): layer 1 refuses a query of more than n rows holding an id above oid
        self.arc_bad = frozenset()  # layer 1 refuses any attribute query holding one of these ids
        self.wfs_short = False  # ns:Beta returns one row fewer than it counts
        self.pkg_challenge = True  # /pkg/file.zip answers 202 + x-amzn-waf-action
        self.wfs_nofields = False  # DescribeFeatureType only includes an external schema (GeoSciML app-schema)
        self.wfs_dupes = False  # the feature ids repeat across pages
        self.dspace_grow = 0  # items the DSpace collection gained since the snapshot cut-off
        self.ckan_repeat = False  # the CKAN repeats a record on its second page (it ignores the keyset bound)
        self.ckan_pages = 0  # pages (rows > 0) the CKAN has served
        self.ckan_insert = 0  # reports created with low ids once the first page was served (after any cut-off)
        self.requests: list[str] = []

    # -- server ----------------------------------------------------------------
    def __enter__(self):
        outer = self

        class H(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                u = urllib.parse.urlsplit(self.path)
                q = {k: v[0] for k, v in urllib.parse.parse_qs(u.query, keep_blank_values=True).items()}
                outer.requests.append(u.path)
                outer.hits[u.path] = outer.hits.get(u.path, 0) + 1
                try:
                    status, headers, body = outer.route(u.path, q)
                except KeyError:
                    status, headers, body = 404, {}, b"not found"
                self.send_response(status)
                for k, v in headers.items():
                    self.send_header(k, v)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        return self

    def __exit__(self, *a):
        self.server.shutdown()
        self.server.server_close()

    # -- routes ----------------------------------------------------------------
    def route(self, path: str, q: dict):
        j = {"Content-Type": "application/json"}
        if path == "/arc/MapServer" and self.arc_down:
            self.arc_down -= 1
            return 503, {}, b"down"
        if path == "/arc/MapServer":
            return (
                200,
                j,
                json.dumps(
                    {
                        "layers": [
                            {"id": 0, "name": "Group", "subLayerIds": [1, 2]},
                            {"id": 1, "name": "Points"},
                            {"id": 2, "name": "Gappy points"},
                        ],
                        "tables": [{"id": 3, "name": "A table"}],
                    }
                ).encode(),
            )
        if m := re.fullmatch(r"/arc/MapServer/(\d+)", path):
            return 200, j, json.dumps(LAYERS[int(m.group(1))]).encode()
        if m := re.fullmatch(r"/arc/MapServer/(\d+)/query", path):
            out = self.arc_query(int(m.group(1)), q)
            return (
                (200, j, json.dumps(out).encode())
                if out is not None
                else (400, j, b'{"error":{"code":400,"message":"Failed to execute query."}}')
            )
        if path == "/wfs":
            return self.wfs(q)
        if path == "/pkg/file.zip":
            if self.pkg_challenge:
                return 202, {"x-amzn-waf-action": "challenge"}, b""
            return 200, {}, PKG
        if path == "/pkg/alt.zip":
            return 200, {}, ALT
        if path == "/pkg/meta.json":
            return (
                200,
                j,
                json.dumps(
                    {
                        "result": {
                            "metadata_modified": "2024-01-01T00:00:00",
                            "resources": [
                                {
                                    "name": "file.zip",
                                    "url": f"{self.url}/pkg/file.zip",
                                    "size": len(PKG),
                                    "last_modified": None,
                                }
                            ],
                        }
                    }
                ).encode(),
            )
        if path == "/ckan/package_search":
            return self.ckan(q)
        if path == "/dspace/discover/search/objects":
            return self.dspace(q)
        raise KeyError(path)

    def ckan(self, q: dict):
        """A CKAN with 7 reports and 2 map collections, sorted on id. It honours the filters the adapter sends: the
        search's own (`type:...`), a snapshot (`metadata_created:[* TO cut]`) and a keyset bound (`id:{"x" TO *]`), and
        offset paging with `start`. `ckan_insert` adds reports with ids that sort first and last (`a0`, `z0`...), created after the first page
        was served (as a portal that gains records during a long read); `ckan_repeat` makes later pages repeat a record."""
        fq = q["fq"]
        kind = re.search(r"type:[a-z-]+", fq).group(0)
        pool = {
            "type:report": [(f"r{i:02d}", "2024-01-01T00:00:00") for i in range(7)],
            "type:map-collection": [("m0", "2024-01-01T00:00:00"), ("m1", "2024-01-01T00:00:00")],
        }[kind]
        served = self.ckan_pages
        if kind == "type:report" and self.ckan_insert and served:
            pool = sorted(pool + [(f"{c}{i}", "2099-01-01T00:00:00") for i in range(self.ckan_insert) for c in "az"])
        if m := re.search(r"metadata_created:\[\* TO ([^\]]+)\]", fq):
            pool = [x for x in pool if x[1] <= m.group(1)]
        if m := re.search(r'id:\{"([^"]+)" TO \*\]', fq):
            pool = [x for x in pool if x[0] > m.group(1)]
        start, rows = int(q.get("start", 0)), int(q.get("rows", 10))
        page = [i for i, _ in pool[start : start + rows]]
        if rows:
            self.ckan_pages += 1
        if self.ckan_repeat and (start or "id:{" in fq):
            page = ["r00"] + page[1:]
        body = {
            "success": True,
            "result": {
                "count": len(pool),
                "results": [{"id": i, "title": f"T {i}", "resources": [{"name": "file"}]} for i in page],
            },
        }
        return 200, {"Content-Type": "application/json"}, json.dumps(body).encode()

    def dspace(self, q: dict):
        """A DSpace collection of 5 items. `size` and `page` as DSpace 7 takes them."""
        size, page = int(q.get("size", 20)), int(q.get("page", 0))
        items = [
            {"uuid": f"u{i}", "name": f"item {i}", "metadata": {"dc.title": [{"value": f"Report {i}"}]}}
            for i in range(5 + self.dspace_grow)
        ]
        if (
            "query" in q
        ):  # a snapshot: the items added while the fetch ran (the last `dspace_grow`) are accessioned after the cut-off
            items = items[:5]
        total = len(items)
        items = items[page * size : (page + 1) * size]
        body = {
            "_embedded": {
                "searchResult": {
                    "page": {"number": page, "size": size, "totalElements": total},
                    "_embedded": {"objects": [{"_embedded": {"indexableObject": x}} for x in items]},
                }
            }
        }
        return 200, {"Content-Type": "application/json"}, json.dumps(body).encode()

    def arc_query(self, layer: int, q: dict) -> dict | None:
        n = ROWS[layer]
        if q.get("returnCountOnly") == "true":
            return {"count": n}
        if layer == 1 and self.arc_flaky:
            self.arc_flaky -= 1
            return {"error": {"code": 500, "message": "Error performing query operation", "details": []}}
        where, geo = q.get("where", "1=1"), q.get("returnGeometry") == "true"
        lo, hi = 1, n
        if m := re.fullmatch(r"oid>(\d+)", where):
            lo = int(m.group(1)) + 1
        elif m := re.fullmatch(r"oid>=(\d+) AND oid<=(\d+)", where):
            lo, hi = int(m.group(1)), int(m.group(2))
        ids = [i for i in range(lo, hi + 1) if i <= n]
        if layer == 1 and self.arc_short:
            ids = [i for i in ids if i != n]
        if q.get("returnIdsOnly") == "true":
            return {"objectIdFieldName": "oid", "objectIds": ids}
        ids = ids[: int(q.get("resultRecordCount", 1000))]
        if layer == 1 and self.arc_big and len(ids) > self.arc_big[1] and max(ids) > self.arc_big[0]:
            return None
        if layer == 1 and q.get("outFields") != "oid" and self.arc_bad & set(ids):
            return None
        if geo and layer == 2 and any(i in GAP_IDS for i in ids):
            return None  # the real server answers HTTP 400 for a window holding a bad object id
        feats = []
        for i in ids:
            f = {"attributes": {"oid": i, "label": f"r{i}"} if q.get("outFields") != "oid" else {"oid": i}}
            if geo and layer != 3:
                f["geometry"] = {"x": 140.0 + i, "y": -20.0}
            feats.append(f)
        return {"features": feats}

    def wfs(self, q: dict):
        req = q["request"]
        if req == "GetCapabilities":
            return 200, {"Content-Type": "text/xml"}, CAPS.encode()
        name = q.get("typeNames")
        if req == "DescribeFeatureType":
            if self.wfs_nofields:
                return (
                    200,
                    {"Content-Type": "text/xml"},
                    b'<xsd:schema xmlns:xsd="http://www.w3.org/2001/XMLSchema"><xsd:include schemaLocation="http://x/y.xsd"/></xsd:schema>',
                )
            return 200, {"Content-Type": "text/xml"}, DESCRIBE.encode()
        rows = WFS_ROWS[name]
        if req == "GetFeature" and q.get("resultType") == "hits":
            return (
                200,
                {"Content-Type": "text/xml"},
                f'<wfs:FeatureCollection xmlns:wfs="http://www.opengis.net/wfs/2.0" numberMatched="{len(rows)}" numberReturned="0"/>'.encode(),
            )
        start, count = int(q.get("startIndex", 0)), int(q.get("count", 1000))
        page = rows[start : start + count]
        if self.wfs_dupes:
            page = [{**r, "id": f"T.{(int(r['id'][2:]) - 1) % 2}"} for r in page]
        if self.wfs_short and name == "ns:Beta":
            page = [r for r in page if r["id"] != f"T.{len(rows)}"]
        return (
            200,
            {"Content-Type": "application/json"},
            json.dumps({"type": "FeatureCollection", "features": page}).encode(),
        )

    # -- catalogue helpers -----------------------------------------------------
    def product(self, adapter: str, **over) -> dict:
        base = {
            "id": "xx_test_" + adapter.split("_")[0],
            "title": "t",
            "publisher": "p",
            "country": "XX",
            "admin1": None,
            "family": "registry",
            "adapter": adapter,
            "cadence": "weekly",
            "tables": "all",
            "exclude": {},
            "budget": {"requests": 500, "bytes": 10**9, "minutes": 5},
            "licence": "CC-BY-4.0",
            "licence_url": "u",
            "attribution": "a",
            "redistribute": True,
            "licence_evidence": "confirmed",
            "licence_statement": "s",
            "licence_statement_url": "u",
            "licence_checked": "2026-12-13",
            "licence_conditions": ["attribution"],
        }
        urls = {
            "arcgis_service": f"{self.url}/arc/MapServer",
            "wfs_service": f"{self.url}/wfs",
            "package": f"{self.url}/pkg/file.zip",
        }
        if over.get("mode") == "ckan_search":
            urls["package"] = f"{self.url}/ckan"
        elif over.get("mode") == "dspace_search":
            urls["package"] = f"{self.url}/dspace"
        return {**base, "url": urls[adapter], **over}
