"""A bootstrap `FacetRunner` for the two document facets, until `facets/runner.py` lands and is bound in `wiring.py`
instead.

It reads a source's `documents` and `document_files` tables, runs `classify_documents` and `link_documents`, and
writes each
output with `core.paths.facet_table`. It exists so the document stream can run end to end now; it is deleted, not
extended,
when the facet runner can run these two declarations."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any, cast

import pyarrow as pa

from minetl.core.arrow import parquet_bytes, read_parquet_bytes
from minetl.core.ids import Urn
from minetl.core.objects import ObjectStore
from minetl.core.paths import DERIVED, SOURCES, facet_table, source_table
from minetl.core.results import Result
from minetl.facets.documents_classify import ClassifyDocuments
from minetl.facets.documents_link import LinkDocuments
from minetl.requests.ports import Context, Estimate

CLASSIFY = "urn:minetl:facet:documents/classify-documents"
LINK = "urn:minetl:facet:documents/link-documents"


class DocumentFacetRunner:
    def __init__(self, catalog: Path) -> None:
        self._dir = catalog / "minetl" / "facets" / "documents"

    def estimate(self, facets: Sequence[Urn], subjects: Sequence[Urn], level: str | None) -> Estimate:
        return Estimate(note="rule executors only: no metered service")

    def run_facets(
        self,
        facets: Sequence[Urn],
        subjects: Sequence[Urn],
        level: str | None,
        ctx: Context,
        params: Mapping[str, object],
    ) -> Sequence[Result]:
        sources = cast("list[str]", params.get("sources") or [])
        out: list[Result] = []
        for facet in facets:
            ctx.check_budget()
            if str(facet) == CLASSIFY:
                out.append(self._classify(ctx.objects[SOURCES], ctx.objects[DERIVED], sources))
            elif str(facet) == LINK:
                out.append(
                    self._link(
                        ctx.objects[SOURCES],
                        ctx.objects[DERIVED],
                        sources,
                        [
                            {**r, "site_id": r.get("site_id") or r["ama_id"]}
                            for r in cast("list[dict[str, Any]]", params["sites"])
                        ],
                    )
                )
            else:
                raise ValueError(f"the bootstrap runner knows only the document facets, not {facet}")
        return out

    @staticmethod
    def _rows(store: ObjectStore, sources: list[str], name: str) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        for source in sources:
            data = store.get(source_table(source, name))
            if data is not None:
                rows += read_parquet_bytes(data).to_pylist()
        return rows

    def _write(self, derived: ObjectStore, facet: str, rows: list[dict[str, Any]]) -> Result:
        path = facet_table("documents", facet)
        derived.put(path, parquet_bytes(pa.Table.from_pylist(rows), {}), overwrite=True)
        return Result(
            urn=Urn.parse(f"urn:minetl:facet:documents/{facet.replace('_', '-')}"),
            role="rows",
            store=f"{DERIVED}:{path}",
            bytes=len(rows),
        )

    def _classify(self, sources_store: ObjectStore, derived: ObjectStore, sources: list[str]) -> Result:
        docs, files = (
            Urn.parse("urn:minetl:table:sources/x/documents"),
            Urn.parse("urn:minetl:table:sources/x/document-files"),
        )
        facet = ClassifyDocuments(self._dir / "classify_documents.yaml", docs, files)
        rows = facet.run(
            {
                docs: self._rows(sources_store, sources, "documents"),
                files: self._rows(sources_store, sources, "document_files"),
            }
        )
        return self._write(derived, "document_class", [{**r, "version": facet.version} for r in rows])

    def _link(
        self, sources_store: ObjectStore, derived: ObjectStore, sources: list[str], sites: list[dict[str, Any]]
    ) -> Result:
        docs, site_table = (
            Urn.parse("urn:minetl:table:sources/x/documents"),
            Urn.parse("urn:minetl:table:registry/sites"),
        )
        facet = LinkDocuments(self._dir / "link_documents.yaml", docs, site_table)
        rows = facet.run({docs: self._rows(sources_store, sources, "documents"), site_table: sites})
        return self._write(derived, "document_links", list(map(dict, rows)))
