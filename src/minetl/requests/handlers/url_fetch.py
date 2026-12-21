"""`url.fetch`: stage the bytes of URLs by URL, with no catalogue behind them (PLATFORM 3.6).

The by-URL counterpart of `document.fetch`: each URL goes through the one client (the access ladder, a host's own
runtime and headers from `fetch.yaml`), the bytes are kept content-addressed and always private (`Destination.WITHHELD`,
under `private/` in `minetl-ops`: staging is not publishing, the gate decides that later), and a record per URL (source
URL, final URL, rung, ladder log, retrieval time, hash, size) is written beside it. Targets are `source` URNs (the
product the files belong to); `params.urls` lists the URLs. It does no HTTP, pacing or pricing of its own."""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime
from typing import cast

from pydantic import BaseModel, ConfigDict

from minetl.core.canon import canonical_json, sha256_hex
from minetl.core.errors import MinetlError, RefusedError
from minetl.core.http import FetchConfig
from minetl.core.ids import Kind, from_urn
from minetl.core.paths import OPS, fetched_url_path
from minetl.core.results import Result
from minetl.core.status import Destination
from minetl.core.telemetry import emit, span
from minetl.publish.artifacts import original_urn
from minetl.requests.handlers.document_fetch import sniff
from minetl.requests.model import RequestSpec
from minetl.requests.ports import Context, Estimate, HandlerResult

KIND = "url.fetch"


class UrlRecord(BaseModel):
    """What was fetched from a URL, how and when; private, in `minetl-ops`
    at `fetched/by-url/<sha256 of the URL>.json`."""

    model_config = ConfigDict(frozen=True)

    url: str
    final_url: str
    product: str
    rung: str
    attempts: str
    retrieved_at: datetime
    sha256: str
    bytes: int
    media_type: str
    ext: str


class UrlFetchHandler:
    kind = KIND
    version = "1"

    def __init__(self, config: FetchConfig) -> None:
        self._config = config

    def validate(self, spec: RequestSpec) -> None:
        if len(spec.targets) != 1 or spec.targets[0].kind is not Kind.SOURCE:
            raise MinetlError("url.fetch takes exactly one `source` URN (the product the files belong to)")
        urls = spec.params.get("urls")
        if (
            not isinstance(urls, list)
            or not urls
            or not all(isinstance(u, str) and u.startswith("https://") for u in urls)
        ):
            raise MinetlError("url.fetch needs `params.urls`: a non-empty list of https URLs")

    @staticmethod
    def _urls(spec: RequestSpec) -> list[str]:
        return cast("list[str]", spec.params["urls"])

    @staticmethod
    def _record(ctx: Context, url: str) -> UrlRecord | None:
        data = ctx.objects[OPS].get(fetched_url_path(hashlib.sha256(url.encode()).hexdigest()))
        return None if data is None else UrlRecord.model_validate_json(data)

    def estimate(self, spec: RequestSpec, ctx: Context) -> Estimate:
        urls = self._urls(spec)
        pending = [u for u in urls if self._record(ctx, u) is None]
        return Estimate(
            usd=0.0,
            latency="instant" if not pending else "minutes",
            known=not pending,
            note=f"{len(pending)} of {len(urls)} URLs to fetch; no metered service",
        )

    def run(self, spec: RequestSpec, ctx: Context) -> HandlerResult:
        product = from_urn(spec.targets[0]).machine_id
        urls = self._urls(spec)
        results: list[Result] = []
        hits = 0
        for i, url in enumerate(urls):
            ctx.check_budget()
            ctx.progress(i / len(urls), f"{i + 1} of {len(urls)}")
            with span("url.fetch", **{"url.full": url.split("?")[0]}):
                result, cached = self._fetch(ctx, product, url)
            hits += cached
            results.append(result)
        return HandlerResult(
            results=tuple(results),
            cache="hit" if hits == len(urls) else "miss",
            inputs=((spec.targets[0], None),),
            message=f"{len(urls)} URL(s), {hits} from the store",
        )

    def _fetch(self, ctx: Context, product: str, url: str) -> tuple[Result, bool]:
        record = self._record(ctx, url)
        if record is not None:
            pointer = ctx.artifacts.pointer(record.sha256)
            if pointer is not None:
                return (
                    Result(
                        urn=original_urn(record.sha256),
                        sha256=record.sha256,
                        media_type=record.media_type,
                        bytes=record.bytes,
                        destination=Destination.WITHHELD.value,
                        store=f"{pointer.bucket}:{pointer.path}",
                    ),
                    True,
                )
        reply = ctx.http.get(url, max_bytes=self._config.max_bytes)
        body = reply.body
        media_type, ext = sniff(body, url.split("?")[0])
        if media_type == "text/html" and not url.split("?")[0].lower().endswith((".html", ".htm")):
            raise RefusedError(f"{url}: got an HTML page where a file was expected (a challenge or error page)")
        result = ctx.artifacts.put(
            body, product=product, media_type=media_type, ext=ext, destination=Destination.WITHHELD
        )
        emit("storage.bytes", len(body), "byte", artifact=str(result.urn))
        record = UrlRecord(
            url=url,
            final_url=reply.headers.get("x-minetl-url", url),
            product=product,
            rung=reply.headers.get("x-minetl-rung", "plain"),
            attempts=reply.headers.get("x-minetl-ladder", ""),
            retrieved_at=datetime.now(UTC),
            sha256=sha256_hex(body),
            bytes=len(body),
            media_type=media_type,
            ext=ext,
        )
        ctx.objects[OPS].put(
            fetched_url_path(hashlib.sha256(url.encode()).hexdigest()), canonical_json(record), overwrite=True
        )
        return result, False
