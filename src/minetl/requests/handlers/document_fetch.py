"""`document.fetch`: fetch and persist the bytes of documents a catalogue lists. Generic over every document
catalogue (PLATFORM 3.6).

Targets are `document` URNs (a file, `…/<native-id>/<file-id>`, or a record, all its files up to the cap) or `site` URNs
(the documents linked to the site at `params.levels`, best first, at most `params.max_documents`). `params.roles`
narrows files
by their role in the `classify_documents` output. The same handler serves the scheduled prefetch and an on-demand
request,
so the bytes, the record and the provenance are identical either way. It does no HTTP, pacing or pricing of its own:
the one
client climbs the access ladder, the artifact store decides the path, the ledger prices."""

from __future__ import annotations

import threading
from datetime import UTC, datetime
from typing import Any, cast

from pydantic import BaseModel, ConfigDict

from minetl.core.arrow import read_parquet_matching
from minetl.core.canon import canonical_json, sha256_hex
from minetl.core.errors import MinetlError, RefusedError
from minetl.core.http import FetchConfig
from minetl.core.ids import Kind, Urn, from_urn, source_of_document, to_urn
from minetl.core.paths import DERIVED, OPS, SOURCES, facet_table, fetched_path, source_table
from minetl.core.results import Result
from minetl.core.status import Destination
from minetl.core.telemetry import emit, span
from minetl.policy.ports import GateItem
from minetl.publish.artifacts import original_urn
from minetl.requests.model import RequestSpec
from minetl.requests.ports import Context, Estimate, HandlerResult

KIND = "document.fetch"
_TEXT = {
    "csv": ("text/csv", "csv"),
    "json": ("application/json", "json"),
    "xml": ("application/xml", "xml"),
    "tsv": ("text/tab-separated-values", "tsv"),
}
_MAGIC = (
    (b"%PDF", "application/pdf", "pdf"),
    (b"II*\x00", "image/tiff", "tif"),
    (b"MM\x00*", "image/tiff", "tif"),
    (b"\xff\xd8\xff", "image/jpeg", "jpg"),
    (b"\x89PNG", "image/png", "png"),
)
_DOCX = ("application/vnd.openxmlformats-officedocument.wordprocessingml.document", "docx")


class DocumentFile(BaseModel):
    model_config = ConfigDict(frozen=True)

    urn: str
    document_urn: str
    source_id: str
    name: str
    format: str | None
    size_bytes: int | None
    urls: tuple[str, ...]
    is_open: bool


class FetchRecord(BaseModel):
    """What was fetched, from where and when; private, beside the artifact (`fetched/<file>.json` in minetl-ops)."""

    model_config = ConfigDict(frozen=True)

    file_urn: str
    source_url: str
    rung: str
    attempts: str
    retrieved_at: datetime
    licence: str | None
    licence_url: str | None
    sha256: str
    bytes: int
    media_type: str
    ext: str
    destination: Destination
    cost_usd: str = "0"


def sniff(data: bytes, hint: str | None) -> tuple[str, str]:
    """(media type, extension) from the bytes, with the file's own format as the tie-break for containers and text."""
    for magic, media_type, ext in _MAGIC:
        if data.startswith(magic):
            return media_type, ext
    hint = (hint or "").rsplit(".", 1)[-1].lower()
    if data.startswith(b"PK\x03\x04"):
        return _DOCX if hint == "docx" else ("application/zip", "zip")
    if data[:512].lstrip().lower().startswith((b"<!doctype html", b"<html")):
        return "text/html", "html"
    try:
        data[:4096].decode("utf-8")
    except UnicodeDecodeError:
        return "application/octet-stream", hint or "bin"
    return _TEXT.get(hint, ("text/plain", "txt"))


class _KeyedLocks:
    def __init__(self) -> None:
        self._locks: dict[str, threading.Lock] = {}
        self._guard = threading.Lock()

    def __call__(self, key: str) -> threading.Lock:
        with self._guard:
            return self._locks.setdefault(key, threading.Lock())


class DocumentFetchHandler:
    kind = KIND
    version = "1"

    def __init__(self, config: FetchConfig) -> None:
        self._config = config
        self._locks = _KeyedLocks()

    def validate(self, spec: RequestSpec) -> None:
        if not spec.targets or any(t.kind not in (Kind.DOCUMENT, Kind.SITE) for t in spec.targets):
            raise MinetlError("document.fetch takes `document` or `site` URNs as targets")

    # -- what the catalogue says --------------------------------------------------------------------------------------

    @staticmethod
    def _rows(
        ctx: Context, bucket: str, path: str, columns: tuple[str, ...], values: list[str]
    ) -> list[dict[str, Any]]:
        """The rows of a table naming one of `values`. A catalogue has hundreds of thousands of rows and every
        request looks a few up, so the rest are never materialised (and nothing is cached that could go stale)."""
        data = ctx.objects[bucket].get(path)
        return [] if data is None else read_parquet_matching(data, columns, values).to_pylist()

    def _files_of(self, ctx: Context, source_id: str, documents: list[str]) -> list[DocumentFile]:
        """The catalogue's files that are, or belong to, one of `documents`."""
        data = ctx.objects[SOURCES].get(source_table(source_id, "document_files"))
        if data is None:
            raise MinetlError(f"no document catalogue for {source_id}: ingest it first")
        rows = read_parquet_matching(data, ("urn", "document_urn"), documents).to_pylist()
        return [DocumentFile.model_validate(r) for r in rows]

    def _roles(self, ctx: Context, files: list[str]) -> dict[str, str]:
        table = facet_table("documents", "document_class")
        rows = self._rows(ctx, DERIVED, table, ("urn",), files)
        return {r["urn"]: r["term"] for r in rows if r["level"] == "file"}

    def _documents_of_site(self, ctx: Context, site: Urn, spec: RequestSpec) -> list[Urn]:
        levels = set(cast("list[str]", spec.params.get("levels") or ["site", "group"]))
        table = facet_table("documents", "document_links")
        links = [
            r
            for r in self._rows(ctx, DERIVED, table, ("site_id",), [from_urn(site).machine_id])
            if r["link_level"] in levels
        ]
        best = sorted(links, key=lambda r: (-r["confidence"], r["document_urn"]))
        limit = int(spec.params.get("max_documents") or 3)
        return [Urn.parse(r["document_urn"]) for r in best[:limit]]

    def _files(self, spec: RequestSpec, ctx: Context) -> list[DocumentFile]:
        roles = cast("list[str] | None", spec.params.get("roles"))
        documents: list[Urn] = []
        for target in spec.targets:
            documents += self._documents_of_site(ctx, target, spec) if target.kind is Kind.SITE else [target]
        by_source: dict[str, list[str]] = {}
        for document in documents:
            by_source.setdefault(source_of_document(document), []).append(str(document))
        catalogued: dict[str, list[DocumentFile]] = {}  # document or file urn -> its files
        for source_id, wanted in by_source.items():
            for f in self._files_of(ctx, source_id, wanted):
                for urn in {f.urn, f.document_urn}:
                    catalogued.setdefault(urn, []).append(f)
        term = self._roles(ctx, sorted({f.urn for fs in catalogued.values() for f in fs})) if roles else {}
        out: list[DocumentFile] = []
        for document in documents:
            found = catalogued.get(str(document))
            if not found:
                raise MinetlError(f"{document} is not in the document catalogue")
            if roles:
                found = [f for f in found if term.get(f.urn) in roles]
            out.extend(found[: self._config.max_files_per_document])
        return out

    def _record(self, ctx: Context, file_urn: str) -> FetchRecord | None:
        data = ctx.objects[OPS].get(fetched_path(Urn.parse(file_urn)))
        return None if data is None else FetchRecord.model_validate_json(data)

    # -- the handler
    # ----------------------------------------------------------------------------------------------------

    def estimate(self, spec: RequestSpec, ctx: Context) -> Estimate:
        files = self._files(spec, ctx)
        pending = [f for f in files if self._record(ctx, f.urn) is None]
        size = sum(f.size_bytes or 0 for f in pending)
        latency = "instant" if not pending else ("minutes" if len(pending) <= 20 and size < 500_000_000 else "long")
        return Estimate(
            usd=0.0,
            latency=latency,
            known=not pending,
            note=f"{len(pending)} of {len(files)} files to fetch, about {size} bytes; no metered service",
        )

    def run(self, spec: RequestSpec, ctx: Context) -> HandlerResult:
        files = self._files(spec, ctx)
        results: list[Result] = []
        hits = 0
        original_cost = "0"
        docs: dict[str, dict[str, Any]] = {}
        for i, file in enumerate(files):
            ctx.check_budget()
            ctx.progress(i / max(1, len(files)), f"{file.name} ({i + 1} of {len(files)})")
            if file.document_urn not in docs:
                wanted = sorted({f.document_urn for f in files if f.source_id == file.source_id})
                table = source_table(file.source_id, "documents")
                docs.update({r["urn"]: r for r in self._rows(ctx, SOURCES, table, ("urn",), wanted)})
            doc = docs.get(file.document_urn, {})
            with span("document.fetch file", **{"minetl.file": file.urn}), self._locks(file.urn):
                result, record, cached = self._fetch(ctx, file, doc.get("licence"), doc.get("licence_url"))
            hits += cached
            original_cost = record.cost_usd
            results.append(result)
        return HandlerResult(
            results=tuple(results),
            cache="hit" if files and hits == len(files) else "miss",
            inputs=tuple((Urn.parse(f.urn), None) for f in files),
            original_cost_usd=original_cost,
            message=f"{len(files)} file(s), {hits} from the store",
        )

    def _fetch(
        self, ctx: Context, file: DocumentFile, licence: str | None, licence_url: str | None
    ) -> tuple[Result, FetchRecord, bool]:
        record = self._record(ctx, file.urn)
        if record is not None and (record.destination is Destination.LINK_ONLY or ctx.artifacts.pointer(record.sha256)):
            pointer = ctx.artifacts.pointer(record.sha256)
            result = Result(
                urn=original_urn(record.sha256),
                sha256=record.sha256,
                media_type=record.media_type,
                bytes=record.bytes,
                destination=record.destination.value,
                store=f"{pointer.bucket}:{pointer.path}" if pointer else None,
            )
            return result, record, True
        item = GateItem(urn=to_urn(Kind.SOURCE, file.source_id), sensitivity=None if file.is_open else "withheld")
        destination = ctx.gate.destination(item)
        if destination is Destination.LINK_ONLY:
            raise MinetlError(f"{file.urn}: the gate allows a link only, so the bytes are not fetched")
        if not file.urls:
            raise MinetlError(f"{file.urn}: the catalogue lists no URL for this file")
        reply = ctx.http.get(file.urls[0], alternates=file.urls[1:], max_bytes=self._config.max_bytes)
        body = reply.body
        media_type, ext = sniff(body, file.name if "." in file.name else file.format)
        if media_type == "text/html" and (file.format or "") not in ("html", "htm", ""):
            raise RefusedError(
                f"{file.urn}: got an HTML page where a {file.format} file was listed (a challenge or error page)"
            )
        result = ctx.artifacts.put(
            body, product=file.source_id, media_type=media_type, ext=ext, destination=destination
        )
        emit("storage.bytes", len(body), "byte", artifact=str(result.urn))
        record = FetchRecord(
            file_urn=file.urn,
            source_url=reply.headers.get("x-minetl-url", file.urls[0]),
            rung=reply.headers.get("x-minetl-rung", "plain"),
            attempts=reply.headers.get("x-minetl-ladder", ""),
            retrieved_at=datetime.now(UTC),
            licence=licence,
            licence_url=licence_url,
            sha256=sha256_hex(body),
            bytes=len(body),
            media_type=media_type,
            ext=ext,
            destination=destination,
        )
        ctx.objects[OPS].put(fetched_path(Urn.parse(file.urn)), canonical_json(record), overwrite=True)
        return result, record, False
