"""`url.fetch` (by-URL staging) and the per-host runtime and headers of `fetch.yaml`. No network."""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from test_minetl_http import Reply, Script, client
from test_minetl_requests import NOW, PRICES, Gate

from minetl.core.errors import MinetlError, RefusedError
from minetl.core.http import FetchConfig, HostRule, HttpResponse
from minetl.core.ids import Kind, to_urn
from minetl.core.paths import DERIVED, OPS, ORIGINALS, SOURCES, fetched_url_path
from minetl.publish.stores import LocalObjectStore
from minetl.requests.engine import HandlerRegistry, RequestEngine
from minetl.requests.handlers.url_fetch import UrlFetchHandler, UrlRecord
from minetl.requests.model import RequestSpec, State
from minetl.requests.store import ObjectRequestStore
from minetl.usage.ledger import UsageLedger
from minetl.usage.pricebook import PriceBook

SOURCE = to_urn(Kind.SOURCE, "au_qld_gsq_reports")
URL = "https://geoscience.data.qld.gov.au/data/dataset/u/resource/r/download/a.pdf"
PDF = b"%PDF-1.4 a report"


class Http:
    def __init__(self) -> None:
        self.calls: list[str] = []

    def get(self, url: str, *a: Any, **k: Any) -> HttpResponse:
        self.calls.append(url)
        return HttpResponse(200, {"x-minetl-rung": "plain", "x-minetl-url": url, "x-minetl-ladder": ""}, PDF)

    def stats(self) -> Any:
        return {}


def engine(tmp_path: Path, http: Any) -> tuple[RequestEngine, dict[str, LocalObjectStore]]:
    buckets = {n: LocalObjectStore(tmp_path / n) for n in (ORIGINALS, OPS, SOURCES, DERIVED)}
    handlers = HandlerRegistry()
    handlers.register(UrlFetchHandler(FetchConfig()))
    ledger = UsageLedger(buckets[OPS], PriceBook(version="t", prices=PRICES.prices), run_id="r", now=lambda: NOW)
    return (
        RequestEngine(
            store=ObjectRequestStore(buckets[OPS]),
            handlers=handlers,
            buckets=buckets,
            ledger=ledger,
            http=http,
            gate=Gate(),
            clock=lambda: NOW,
        ),  # pyright: ignore[reportArgumentType]
        buckets,
    )


def spec(*urls: str) -> RequestSpec:
    return RequestSpec(kind="url.fetch", targets=(SOURCE,), params={"urls": list(urls)})


def test_bytes_are_kept_private_and_content_addressed_with_a_record(tmp_path: Path) -> None:
    http = Http()
    eng, buckets = engine(tmp_path, http)
    done = eng.wait(eng.submit(spec(URL)).request.urn)
    assert done.state is State.SUCCEEDED
    sha = hashlib.sha256(PDF).hexdigest()
    assert buckets[OPS].get(f"private/originals/au_qld_gsq_reports/{sha}.pdf") == PDF  # private, never in originals
    assert not list(buckets[ORIGINALS].list(""))
    record = UrlRecord.model_validate_json(
        buckets[OPS].get(fetched_url_path(hashlib.sha256(URL.encode()).hexdigest())) or b""
    )
    assert (record.sha256, record.bytes, record.rung, record.media_type) == (sha, len(PDF), "plain", "application/pdf")
    assert record.retrieved_at <= datetime.now(UTC)


def test_a_second_request_for_the_same_url_reads_the_store(tmp_path: Path) -> None:
    http = Http()
    eng, _ = engine(tmp_path, http)
    eng.wait(eng.submit(spec(URL)).request.urn)
    second = eng.wait(eng.submit(spec(URL, URL + "?x=1")).request.urn)
    assert second.state is State.SUCCEEDED and len(http.calls) == 2  # the first URL once, the new one once


def test_an_html_page_for_a_file_is_refused(tmp_path: Path) -> None:
    class Page(Http):
        def get(self, url: str, *a: Any, **k: Any) -> HttpResponse:
            return HttpResponse(200, {}, b"<html><body>challenge</body></html>")

    eng, _ = engine(tmp_path, Page())
    assert eng.wait(eng.submit(spec(URL)).request.urn).state is State.FAILED


def test_spec_needs_one_source_and_https_urls(tmp_path: Path) -> None:
    eng, _ = engine(tmp_path, Http())
    with pytest.raises(MinetlError):
        eng.submit(RequestSpec(kind="url.fetch", targets=(SOURCE,), params={"urls": ["http://x/y"]}))


RULE = FetchConfig(
    hosts={
        "geoscience.data.qld.gov.au": HostRule(
            runtime="home-imac-01", runtime_paths=("/data/dataset/",), headers={"Accept-Language": "en-AU"}
        )
    }
)


def test_a_host_that_needs_a_runtime_is_refused_elsewhere_without_a_request() -> None:
    script = Script(Reply())
    with pytest.raises(RefusedError, match="home-imac-01"):
        client(script, [], config=RULE).get(URL)
    assert script.seen == []


def test_the_runtime_sends_the_hosts_headers_and_other_paths_need_no_runtime() -> None:
    script = Script(Reply(), Reply())
    c = client(script, [], config=RULE, runtime="home-imac-01")
    c.get(URL)
    assert script.seen[0].get_header("Accept-language") == "en-AU"
    elsewhere = client(script, [], config=RULE)
    elsewhere.get("https://geoscience.data.qld.gov.au/api/3/action/package_show")  # the API is open everywhere
    assert len(script.seen) == 2


def test_fetch_yaml_declares_the_gsq_runtime() -> None:
    from minetl.jobs.wiring import load_fetch_config

    config = load_fetch_config(Path("catalog"))
    assert config.hosts["geoscience.data.qld.gov.au"].runtime in config.runtimes
