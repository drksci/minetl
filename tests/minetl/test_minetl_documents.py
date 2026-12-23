"""The documents stream on the generic parts: the `ckan` connector, the two document facets, ingest, and
`document.fetch`
through the engine, the one HTTP client and its access ladder. No network, no sleeping."""

from __future__ import annotations

import io
import json
import re
import threading
import urllib.error
import urllib.parse
from collections.abc import Generator, Iterator, Mapping
from contextlib import contextmanager
from datetime import UTC, datetime
from email.message import Message
from pathlib import Path
from typing import Any

import pyarrow as pa
import pytest
import yaml

from minetl.connectors.ckan import CkanConnector, CkanOptions
from minetl.connectors.ports import ConnectorContext, ConnectorSpec
from minetl.core.arrow import parquet_bytes, read_parquet_bytes
from minetl.core.http import FetchConfig
from minetl.core.ids import Kind, Urn, document_urn, to_urn
from minetl.core.paths import DERIVED, OPS, ORIGINALS, SOURCES, facet_table, source_table, staged_url_path
from minetl.facets.documents_classify import ClassifyDocuments
from minetl.facets.documents_link import DocumentRef, KeyLink, LinkDocuments, Linker, SiteRef
from minetl.jobs.wiring import load_params, wire
from minetl.requests.handlers.document_fetch import DocumentFile, sniff
from minetl.requests.model import Request, RequestSpec, State
from minetl.services.http import Client
from minetl.sources.ingest import Scope, ingest

CATALOG = Path(__file__).resolve().parents[2] / "catalog"
BASE = "https://geoscience.data.qld.gov.au"
SOURCE = "au_qld_gsq_reports"
CLASSIFY = CATALOG / "minetl" / "facets" / "documents" / "classify_documents.yaml"
LINK = CATALOG / "minetl" / "facets" / "documents" / "link_documents.yaml"
PORTAL = f"{BASE}/data/dataset/id-cr015690/resource/1/download/x"
RAW = "https://raw.example.test/cr015690/1.tif"
PDF = b"%PDF-1.4 fake body"


def package(
    name: str, title: str, *, ptype: str = "report", isopen: bool = True, spatial: str = "", n_files: int = 1
) -> dict[str, Any]:
    return {
        "id": f"id-{name}",
        "name": name,
        "title": title,
        "notes": title,
        "type": ptype,
        "isopen": isopen,
        "license_title": "Creative Commons Attribution",
        "license_url": "http://www.opendefinition.org/licenses/cc-by",
        "georesource_report_type": "http://linked.data.gov.au/def/georesource-report/any-other-report",
        "owner": "NEWMONT HOLDINGS PTY LTD",
        "resource_authority_permit": "ML 201821,ML 3845",
        "commodity": ["http://linked.data.gov.au/def/geo-commodities/tin"],
        "dataset_start_date": "1977-05-01",
        "open_file_date": "2007-05-16",
        "metadata_modified": "2026-07-28T09:33:30.304687",
        "spatial": spatial,
        "resources": [
            {
                "id": f"geo-doc{i}-{name}",
                "name": f"BODY OF REPORT {i}",
                "format": "tif",
                "state": "active",
                "resource:size": "1.5 MB",
                "download_url": f"{BASE}/data/dataset/id-{name}/resource/{i}/download/x",
                "url": f"https://raw.example.test/{name}/{i}.tif",
            }
            for i in range(1, n_files + 1)
        ],
    }


def http_error(url: str, code: int) -> urllib.error.HTTPError:
    return urllib.error.HTTPError(url, code, f"status {code}", Message(), io.BytesIO())


class Reply:
    def __init__(self, status: int, body: bytes, headers: Mapping[str, str] | None = None) -> None:
        self.status, self.body, self.headers = status, body, dict(headers or {})
        self._pos = 0

    def read(self, n: int = -1) -> bytes:
        end = len(self.body) if n < 0 else self._pos + n
        chunk, self._pos = self.body[self._pos : end], min(end, len(self.body))
        return chunk


class Web:
    """The opener of the real `Client`: a CKAN `package_search` over `packages` (keyset-aware) and a table of file
    routes."""

    def __init__(self, packages: list[dict[str, Any]] | None = None, routes: Mapping[str, Any] | None = None) -> None:
        self.packages = sorted(packages or [], key=lambda p: p["id"])
        self.routes: dict[str, Any] = dict(routes or {})
        self.calls: list[str] = []
        self._lock = threading.Lock()

    def add(self, url: str, route: Any) -> None:
        self.routes[url] = route

    def __call__(self, req: Any, timeout: float) -> Any:
        url: str = req.full_url
        with self._lock:
            self.calls.append(url)
        if "/api/3/action/package_search" in url:
            query: str = urllib.parse.urlsplit(url).query
            route: Any = self._ckan(dict(urllib.parse.parse_qsl(query)))
        else:
            route = self.routes[url]
        if isinstance(route, int):
            raise http_error(url, route)
        reply = Reply(route.status, route.body, route.headers) if isinstance(route, Reply) else Reply(200, route)

        @contextmanager
        def ctx() -> Generator[Reply]:
            yield reply

        return ctx()

    def _ckan(self, q: dict[str, str]) -> bytes:
        items = self.packages
        title = re.search(r'title:"([^"]+)"', q.get("q", ""))
        if title:
            items = [p for p in items if title.group(1).lower() in p["title"].lower()]
        after = re.search(r'id:\{"([^"]+)" TO \*\}', q.get("fq", ""))
        if after:
            items = [p for p in items if p["id"] > after.group(1)]
        rows = int(q.get("rows", 10))
        return json.dumps({"success": True, "result": {"count": len(items), "results": items[:rows]}}).encode()

    def count(self, needle: str) -> int:
        return sum(needle in c for c in self.calls)


def client(web: Web, ops: Any = None, **kw: Any) -> Client:
    return Client(
        opener=web, sleep=lambda _s: None, clock=lambda: 0.0, rand=lambda: 0.0, log=lambda _m: None, pinned=ops, **kw
    )


def ckan(options_: CkanOptions, http: Any) -> CkanConnector:
    none: Any = None
    return CkanConnector(ConnectorSpec(source_id=SOURCE, kind="ckan", url=BASE), options_, ConnectorContext(http, none))


def options(**kw: Any) -> CkanOptions:
    entry = yaml.safe_load((CATALOG / "sources" / "au.yaml").read_text())[SOURCE]
    return CkanOptions.model_validate({**entry["options"], **kw})


# -- the connector
# -----------------------------------------------------------------------------------------------------------


def test_decode_gives_documents_and_files_from_a_ckan_package() -> None:
    gj = json.dumps(
        {"type": "Polygon", "coordinates": [[[145.0, -17.5], [145.3, -17.5], [145.3, -17.3], [145.0, -17.5]]]}
    )
    point = {
        "type": "Point",
        "coordinates": [145.1, -17.4],
        "crs": {"type": "name", "properties": {"name": "EPSG:7844"}},
    }
    pkg = package("cr015690", "REPORT ON THE VULCAN TIN PROSPECT", spatial=gj, n_files=2)
    web = Web([{**pkg, "GeoJSONextent": json.dumps(point), "was_generated_by": ["UK106648"]}])
    c = ckan(options(), client(web))
    tables = c.decode(c.pages())
    d, f = tables["documents"].to_pylist()[0], tables["document_files"].to_pylist()
    assert d["urn"] == "urn:minetl:document:au/qld/gsq-reports/cr015690" and d["publisher_type"] == "any-other-report"
    assert d["permits"] == ["ML 201821", "ML 3845"] and d["commodities"] == ["tin"] and d["is_open"]
    assert d["bbox"] == [145.1, -17.4, 145.1, -17.4] and d["landing_url"] == f"{BASE}/data/dataset/id-cr015690"
    assert (d["geometry_field"], d["crs"], d["was_generated_by"]) == ("GeoJSONextent", "EPSG:7844", ["UK106648"])
    assert d["geometry_wkb"] and d["geometry_missing"] is None
    bad = ckan(options(), client(Web([package("cr1", "T", spatial='{"type": "Point", "coordinates": []}')])))
    d1 = bad.decode(bad.pages())["documents"].to_pylist()[0]
    assert (d1["geometry_wkb"], d1["bbox"], d1["geometry_missing"]) == (None, None, "invalid")
    assert next(x["urn"] for x in f) == "urn:minetl:document:au/qld/gsq-reports/cr015690/geo-doc1-cr015690"
    assert f[0]["size_bytes"] == int(1.5 * 1024**2) and f[0]["urls"] == [PORTAL, RAW] and d["file_count"] == 2


def test_pages_are_keyset_paged_and_probe_is_strong() -> None:
    web = Web([package(f"cr{i}", f"T{i}") for i in range(5)])
    c = ckan(options(page_size=2), client(web))
    assert c.count() == 5 and c.probe().strong
    assert [len(json.loads(p.body)["result"]["results"]) for p in c.pages()] == [2, 2, 1]
    assert not any("start=" in u for u in web.calls)  # no deep offsets


def test_document_urn_is_normalised() -> None:
    assert (
        str(document_urn(SOURCE, "CR015690", "Geo Doc_1"))
        == "urn:minetl:document:au/qld/gsq-reports/cr015690/geo-doc-1"
    )


# -- the facets
# --------------------------------------------------------------------------------------------------------------


def tables_for(*pkgs: dict[str, Any]) -> tuple[Any, Any]:
    c = ckan(options(), client(Web(list(pkgs))))
    t = c.decode(c.pages())
    return t["documents"].to_pylist(), t["document_files"].to_pylist()


def test_classification_is_a_facet_over_yaml_rules() -> None:
    docs, files = tables_for(
        package("cr1", "A REPORT"),
        package("mr1", "IRVINEBANK MINE PLANS", ptype="map-collection"),
        package("mr2", "SOIL SURVEY", ptype="map-collection"),
        package("g1", "Geochem", ptype="geochemistry"),
    )
    d, fl = Urn.parse("urn:minetl:table:sources/x/documents"), Urn.parse("urn:minetl:table:sources/x/document-files")
    rows = ClassifyDocuments(CLASSIFY, d, fl).run({d: docs, fl: files})
    by = {str(r["urn"]).rsplit("/", 1)[-1]: r for r in rows if r["level"] == "document"}
    assert (by["cr1"]["term"], by["cr1"]["basis"]) == ("COMPANY_REPORT", "publisher_code")
    assert by["mr1"]["term"] == "PLAN" and by["mr2"]["term"] == "MAP" and by["g1"]["term"] == "DATASET"
    assert {r["term"] for r in rows if r["level"] == "file"} == {"text"}


def sites() -> list[SiteRef]:
    return [
        SiteRef(site_id="S1", name="VULCAN TIN", area="Irvinebank", lon=145.196, lat=-17.427),
        SiteRef(site_id="S2", name="GOVERNOR NORMAN", area="Irvinebank", lon=145.22, lat=-17.43),
        SiteRef(site_id="S4", name="CHARTERS TOWERS", area="Charters Towers", lon=146.26, lat=-20.07),
        SiteRef(site_id="S5", name="HOMONYM", area="A", lon=1, lat=1),
        SiteRef(site_id="S6", name="HOMONYM", area="B", lon=2, lat=2),
    ]


def test_linking_levels_and_the_footprint_never_gives_a_site_link() -> None:
    small = json.dumps(
        {
            "type": "Polygon",
            "coordinates": [[[145.1, -17.5], [145.3, -17.5], [145.3, -17.4], [145.1, -17.4], [145.1, -17.5]]],
        }
    )
    huge = json.dumps(
        {"type": "Polygon", "coordinates": [[[100, -40], [160, -40], [160, -10], [100, -10], [100, -40]]]}
    )
    docs, _ = tables_for(
        package("cr1", "REPORT ON THE VULCAN TIN PROSPECT, IRVINEBANK"),
        package("cr2", "ANNUAL REPORT, CHARTERS TOWERS GOLDFIELD"),
        package("cr3", "HOMONYM LEASE REPORT"),
        package("cr4", "EPM 1 ANNUAL REPORT", spatial=small),
        package("cr5", "EPM 2 REPORT", spatial=huge),
        package("cr6", "UNRELATED"),
    )
    refs = [DocumentRef.model_validate({**d, "bbox": tuple(d["bbox"]) if d["bbox"] else None}) for d in docs]
    rows = Linker.load(LINK).link(refs, sites(), [KeyLink(site_id="S2", native_id="CR6")])
    by = {(r.document_urn.rsplit("/", 1)[1], r.site_id): r for r in rows}
    assert by[("cr1", "S1")].link_level == "site" and by[("cr1", "S1")].method == "title_phrase"
    assert by[("cr2", "S4")].link_level == "field"  # the site's own place name: about the field
    assert {by[("cr3", "S5")].link_level, by[("cr3", "S6")].link_level} == {"group"}
    assert by[("cr4", "S1")].link_level == "region" and by[("cr4", "S1")].method == "footprint"
    assert not any(r.document_urn.endswith("cr5") for r in rows)  # a footprint over the cap is ignored
    assert by[("cr6", "S2")].method == "key" and by[("cr6", "S2")].link_level == "site"
    assert not any(r.method == "footprint" and r.link_level == "site" for r in rows)
    assert LinkDocuments is not None


# -- ingest and fetch, end to end
# --------------------------------------------------------------------------------------------


def test_scoped_ingest_upserts_one_table(tmp_path: Path) -> None:
    web = Web([package("cr015690", "REPORT ON THE VULCAN TIN PROSPECT, IRVINEBANK"), package("cr9", "OTHER")])
    sources = wire(root=tmp_path, catalog=CATALOG, http=client(web), trace=False).buckets[SOURCES]
    kw: dict[str, Any] = {
        "source_id": SOURCE,
        "catalog": CATALOG,
        "http": client(web),
        "sources": sources,
        "cache_root": tmp_path / "c",
    }
    s = ingest(**kw, scopes=[Scope(q='title:"VULCAN TIN"')])  # pyright: ignore[reportArgumentType]
    assert s.rows == {"documents": 1, "document_files": 1}
    again = ingest(**{**kw, "cache_root": tmp_path / "c2"})  # pyright: ignore[reportArgumentType]
    assert again.rows["documents"] == 2  # an upsert into the same table, not a second copy
    assert read_parquet_bytes(sources.get(source_table(SOURCE, "documents")) or b"").num_rows == 2


def seeded(tmp_path: Path, web: Web, *, isopen: bool = True, files: int = 2, config: FetchConfig | None = None) -> Any:
    pkgs = [package("cr015690", "REPORT ON THE VULCAN TIN PROSPECT", isopen=isopen, n_files=files)]
    ckan = Web(pkgs)
    from minetl.publish.stores import LocalObjectStore

    pinned = LocalObjectStore(tmp_path / "blobs" / OPS)  # the directory `wire` uses for the ops store
    w = wire(root=tmp_path, catalog=CATALOG, http=client(web, pinned, config=config), trace=False, config=config)
    ingest(source_id=SOURCE, catalog=CATALOG, http=client(ckan), sources=w.buckets[SOURCES], cache_root=tmp_path / "c")
    # classify the catalogue: the facet request the fetch handler reads roles from
    spec = RequestSpec(
        kind="facet.run",
        targets=(to_urn(Kind.SOURCE, SOURCE),),
        params={"facets": ["urn:minetl:facet:documents/classify-documents"], "sources": [SOURCE]},
    )
    assert w.engine.wait(w.engine.submit(spec).request.urn).state is State.SUCCEEDED
    return w


FILE1 = "urn:minetl:document:au/qld/gsq-reports/cr015690/geo-doc1-cr015690"
RECORD = "urn:minetl:document:au/qld/gsq-reports/cr015690"


def fetch_spec(urn: str = FILE1, **params: Any) -> RequestSpec:
    return RequestSpec(kind="document.fetch", targets=(Urn.parse(urn),), params=params)


def run(w: Any, spec: RequestSpec) -> Any:
    return w.engine.wait(w.engine.submit(spec).request.urn)


def test_fetch_persists_once_then_serves_from_the_store(tmp_path: Path) -> None:
    web = Web(routes={PORTAL: PDF})
    w = seeded(tmp_path, web)
    done = run(w, fetch_spec())
    assert done.state is State.SUCCEEDED and done.results[0].media_type == "application/pdf"
    sha = done.results[0].sha256 or ""
    assert w.buckets[ORIGINALS].exists(f"originals/{SOURCE}/{sha}.pdf")
    assert any(p.endswith(f"{sha}.prov.json") for p in w.buckets[ORIGINALS].list("originals"))
    assert done.usage.calls == 1 and done.usage.bytes == len(PDF) and done.usage.cache == "miss"
    again = run(w, fetch_spec(roles=["text"]))  # a different request over the same file: no second upstream call
    assert web.count("/download/x") == 1 and again.usage.cache == "hit" and again.usage.marginal_cost_usd == "0"
    assert again.results[0].sha256 == sha


def test_the_ladder_tries_the_alternate_url_then_reports_every_rung(tmp_path: Path) -> None:
    w = seeded(tmp_path, Web(routes={PORTAL: 403, RAW: b"II*\x00tiffbytes"}))
    done = run(w, fetch_spec())
    assert done.state is State.SUCCEEDED and done.results[0].media_type == "image/tiff"
    web = Web(routes={PORTAL: 403, RAW: 403})
    failed = run(seeded(tmp_path / "b", web), fetch_spec())
    assert failed.state is State.FAILED and failed.error_code == "refused"
    assert "alternate_url" in (failed.error or "") and "pinned: none staged" in (failed.error or "")


def test_a_challenge_page_is_a_refusal_never_a_file(tmp_path: Path) -> None:
    web = Web(
        routes={
            PORTAL: Reply(202, b"<html>challenge</html>", {"x-amzn-waf-action": "challenge"}),
            RAW: b"<!DOCTYPE html><html>",
        }
    )
    done = run(seeded(tmp_path, web), fetch_spec())
    assert done.state is State.FAILED and done.error_code == "refused"


def test_a_pinned_copy_is_the_last_rung(tmp_path: Path) -> None:
    import hashlib

    web = Web(routes={PORTAL: 403, RAW: 403})
    w = seeded(tmp_path, web)
    w.buckets[OPS].put(staged_url_path(hashlib.sha256(PORTAL.encode()).hexdigest()), PDF)
    done = run(w, fetch_spec())
    assert done.state is State.SUCCEEDED and done.results[0].media_type == "application/pdf"


def test_size_cap_and_gate(tmp_path: Path) -> None:
    capped = run(seeded(tmp_path, Web(routes={PORTAL: b"x" * 100}), config=FetchConfig(max_bytes=10)), fetch_spec())
    assert capped.state is State.FAILED and capped.error_code == "upstream_413"
    w2 = seeded(tmp_path / "p", Web(routes={PORTAL: PDF}), isopen=False)  # a record that is not open is kept private
    done = run(w2, fetch_spec())
    assert done.results[0].destination == "withheld" and (done.results[0].store or "").startswith("ops:private/")
    assert not list(w2.buckets[ORIGINALS].list("originals"))


def test_a_record_fetches_its_files_and_roles_narrow(tmp_path: Path) -> None:
    web = Web(
        routes={
            f"{BASE}/data/dataset/id-cr015690/resource/1/download/x": PDF,
            f"{BASE}/data/dataset/id-cr015690/resource/2/download/x": PDF + b"2",
        }
    )
    w = seeded(tmp_path, web)
    done = run(w, fetch_spec(RECORD))
    assert done.state is State.SUCCEEDED and len(done.results) == 2
    narrowed = w.engine.submit(fetch_spec(RECORD, roles=["plan"]), dry_run=True)
    assert narrowed.estimate and narrowed.estimate.known  # nothing of that role is left to fetch


def test_concurrent_requests_for_one_file_make_one_upstream_call(tmp_path: Path) -> None:
    web = Web(routes={PORTAL: PDF})
    w = seeded(tmp_path, web)
    specs = [fetch_spec(roles=["text"], n=i) for i in range(6)]
    ids = [w.engine.submit(s).request.urn for s in specs]
    threads = [threading.Thread(target=w.engine.wait, args=(i,)) for i in ids]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert web.count("/resource/1/download/x") == 1


def test_a_site_target_fetches_its_linked_documents(tmp_path: Path) -> None:
    web = Web(routes={PORTAL: PDF})
    w = seeded(tmp_path, web, files=1)
    link = RequestSpec(
        kind="facet.run",
        targets=(to_urn(Kind.SOURCE, SOURCE),),
        params={
            "facets": ["urn:minetl:facet:documents/link-documents"],
            "sources": [SOURCE],
            "sites": [
                {"ama_id": "AMA-AAAAAAAAAA", "name": "VULCAN TIN", "area": "Irvinebank", "lon": 145.196, "lat": -17.427}
            ],
        },
    )
    assert run(w, link).state is State.SUCCEEDED
    rows = read_parquet_bytes(w.buckets[DERIVED].get(facet_table("documents", "document_links")) or b"").to_pylist()
    assert rows and rows[0]["link_level"] == "site"
    done = run(
        w,
        RequestSpec(
            kind="document.fetch",
            targets=(Urn.parse("urn:minetl:site:aaaaaaaaaa"),),
            params={"levels": ["site"], "max_documents": 1},
        ),
    )
    assert done.state is State.SUCCEEDED and len(done.results) == 1


def test_submit_cost_does_not_grow_with_stored_requests_or_catalogue_size(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A submit reads its own record and the catalogue rows it names: never every request, never the whole catalogue."""

    def cost(root: Path, stored: int, extra: int) -> tuple[list[str], int]:
        w = seeded(root, Web(routes={PORTAL: PDF}))
        sources = w.buckets[SOURCES]
        path = source_table(SOURCE, "document_files")
        files = read_parquet_bytes(sources.get(path))
        filler = [
            {**files.to_pylist()[0], "urn": f"{RECORD}-{i}/f", "document_urn": f"{RECORD}-{i}"} for i in range(extra)
        ]
        grown = pa.Table.from_pylist([*files.to_pylist(), *filler], schema=files.schema)
        sources.put(path, parquet_bytes(grown, {}), overwrite=True)
        for i in range(stored):
            w.engine.store.put(Request.new(fetch_spec(f"{RECORD}-{i}/f"), "1", None, datetime.now(UTC)))
        ops = w.buckets[OPS]
        reads: list[str] = []
        parsed: list[object] = []
        get, listing, validate = ops.get, ops.list, DocumentFile.model_validate

        def counted_get(path: str) -> bytes | None:
            reads.append("get")
            return get(path)

        def counted_list(prefix: str = "") -> Iterator[str]:
            reads.append(f"list {prefix}")
            return listing(prefix)

        def counted_validate(row: object) -> DocumentFile:
            parsed.append(row)
            return validate(row)

        monkeypatch.setattr(ops, "get", counted_get)
        monkeypatch.setattr(ops, "list", counted_list)
        monkeypatch.setattr(DocumentFile, "model_validate", counted_validate)
        parent = Request.new(fetch_spec(RECORD), "1", None, datetime.now(UTC))
        assert w.engine.run_inline(fetch_spec(), parent=parent).state is State.SUCCEEDED
        monkeypatch.undo()
        return reads, len(parsed)

    small, large = cost(tmp_path / "a", 0, 0), cost(tmp_path / "b", 400, 2000)
    assert large == small
    assert not [r for r in large[0] if r.startswith("list")]
    assert large[1] == 2  # the one file asked for, once to estimate and once to run


def test_sniff_and_params() -> None:
    assert sniff(b"%PDF-1", None) == ("application/pdf", "pdf")
    assert sniff(b"a,b\n1,2\n", "csv") == ("text/csv", "csv")
    assert sniff(b"<html>", "tif")[0] == "text/html"
    assert load_params(["a=1", "b=x", 'c=["y"]']) == {"a": 1, "b": "x", "c": ["y"]}
    with pytest.raises(FileNotFoundError):
        load_params(["x=@/nonexistent.yaml"])
