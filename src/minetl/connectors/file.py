"""The `file` connector: a source served as one downloadable document or one query (PLATFORM 3.2).

`options.format` says how to read the body: `csv` (`encoding`), `xml` (`record_tag`) or `sparql_json`
(`query_params` are sent with the request). Each is one table, `data`, exactly as served (`file_tables.py`).
A single document is probed by a conditional request: a 304 costs no body, and a fresh body is kept so the fetch that
follows does not ask twice. Read-only, through the shared polite client.
"""

from __future__ import annotations

import hashlib
from collections.abc import Iterable, Iterator, Mapping
from typing import Any, Literal

import pyarrow as pa
from pydantic import BaseModel, ConfigDict

from minetl.connectors.file_tables import csv_table, sparql_json_table, xml_table
from minetl.connectors.ports import ConnectorContext, ConnectorSpec, Page, PageCache, Probe
from minetl.connectors.registry import connector
from minetl.core.errors import ChangedShapeError
from minetl.core.http import Validators

_MEDIA = {"csv": "text/csv", "xml": "application/xml", "sparql_json": "application/sparql-results+json"}


class FileOptions(BaseModel):
    """The keys of `options:` this kind reads. Any other key is refused."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    format: Literal["csv", "xml", "sparql_json"]
    encoding: str = "utf-8-sig"  # csv
    record_tag: str | None = None  # xml: the element that is one record
    query_params: Mapping[str, str | int] = {}  # sent with the request (a SPARQL query, an export format)


@connector("file")
class FileConnector:
    """Implements `connectors.ports.Connector` for one document."""

    Options = FileOptions

    def __init__(self, spec: ConnectorSpec, options: FileOptions, context: ConnectorContext) -> None:
        if options.format == "xml" and not options.record_tag:
            raise ChangedShapeError(f"{spec.source_id}: options.format xml needs options.record_tag")
        self._spec, self._options, self._http = spec, options, context.http
        self._known_etag = context.known.get("etag")
        self.cache: PageCache | None = None
        self._body: bytes | None = None
        self._etag: str | None = self._known_etag
        self._digest: str | None = context.known.get("digest")

    @property
    def state(self) -> Mapping[str, Any]:
        return {"etag": self._etag, "digest": self._digest}

    def row_key(self, table: str) -> str | None:
        return None  # a document has no key the service guarantees unique

    def _params(self) -> Mapping[str, str | int] | None:
        return self._options.query_params or None

    def _take(self, body: bytes, etag: str | None) -> None:
        self._body, self._etag, self._digest = body, etag, hashlib.sha256(body).hexdigest()

    def probe(self) -> Probe:
        validators = Validators(etag=self._known_etag) if self._known_etag else None
        reply = self._http.get(self._spec.url, self._params(), validators=validators)
        if reply.status != 304:
            self._take(reply.body, reply.headers.get("etag"))
        return Probe(fingerprint=f"sha256={self._digest}", strong=True)

    def count(self) -> int | None:
        return None

    def pages(self) -> Iterator[Page]:
        if self._body is None:
            self._take(self._http.get(self._spec.url, self._params()).body, None)
        assert self._body is not None
        yield Page(index=0, body=self._body, media_type=_MEDIA[self._options.format])

    def decode(self, pages: Iterable[Page]) -> Mapping[str, pa.Table]:
        body = b"".join(p.body for p in pages)
        o = self._options
        if o.format == "csv":
            return {"data": csv_table(body, encoding=o.encoding)}
        if o.format == "xml":
            return {"data": xml_table(body, record_tag=str(o.record_tag))}
        return {"data": sparql_json_table(body)}
