"""The request engine's seam to the one facet runner (`facets/runner.py`): `facet.run` and `dossier.build` call
`run_facets` through this, scoped to the request's sites, with the AI port, the object store and the budget wired once.

A facet waiting for model answers holds the request (`awaiting_model`); a failed one fails it. Stored originals are
read by SHA-256 through the artifact pointers, so an executor can attach the pages of a fetched document."""

from __future__ import annotations

from collections.abc import Iterator, Mapping, Sequence
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

from minetl.core.errors import HeldError, MinetlError
from minetl.core.ids import Urn, from_urn
from minetl.core.objects import ObjectStore
from minetl.core.results import Result
from minetl.core.status import FacetState
from minetl.facets.runner import Scope, output_file, run_facets
from minetl.facets.spec import load_facets
from minetl.publish.artifacts import ArtifactStore
from minetl.publish.stores import LocalObjectStore
from minetl.requests.ports import Context, Estimate
from minetl.services.claude import AiPort

ORIGINAL_PREFIX = "originals/sha256/"


class OriginalsReader:
    """An `ObjectStore` view of stored originals for executors: `get("originals/sha256/<sha>")`, read-only."""

    def __init__(self, artifacts: ArtifactStore, files: ObjectStore | None = None) -> None:
        self._artifacts, self._files = artifacts, files

    def get(self, path: str) -> bytes | None:
        if not path.startswith(ORIGINAL_PREFIX):  # a captured product under the root (`imagery/files/...`)
            return None if self._files is None else self._files.get(path)
        pointer = self._artifacts.pointer(path.removeprefix(ORIGINAL_PREFIX))
        return None if pointer is None else self._artifacts.bucket(pointer.bucket).get(pointer.path)

    def put(self, path: str, data: bytes, *, overwrite: bool = False) -> None:
        raise MinetlError("an executor never writes")

    def exists(self, path: str) -> bool:
        return self.get(path) is not None

    def list(self, prefix: str = "") -> Iterator[str]:
        return iter(())


def facet_id(urn: Urn) -> str:
    group, name = urn.id.split("/", 1)
    return f"{group}/{name.replace('-', '_')}"


class LocalFacetRunner:
    """`FacetRunner` over a local root (the Job binds the same class to its working directory)."""

    def __init__(self, root: Path, catalog: Path, ai: AiPort | None, artifacts: ArtifactStore) -> None:
        self._root, self._catalog, self._ai = root, catalog, ai
        self._objects = OriginalsReader(artifacts, LocalObjectStore(root))

    def estimate(self, facets: Sequence[Urn], subjects: Sequence[Urn], level: str | None) -> Estimate:
        return Estimate(latency="minutes", note=f"{len(facets)} facet(s) over {len(subjects)} subject(s)")

    @staticmethod
    def scope(subjects: Sequence[Urn]) -> Scope:
        return Scope(frozenset(from_urn(s).machine_id for s in subjects))

    def run_facets(
        self,
        facets: Sequence[Urn],
        subjects: Sequence[Urn],
        level: str | None,
        ctx: Context,
        params: Mapping[str, object],
    ) -> Sequence[Result]:
        wanted = {facet_id(f) for f in facets}
        record = run_facets(
            root=self._root,
            catalog_dir=self._catalog,
            facet_ids=wanted,
            scope=self.scope(subjects),
            ai=self._ai,
            objects=self._objects,
            full_reprocess=bool(params.get("refresh")),  # a request may ask every facet to run again
            upstream=bool(params.get("upstream", True)),  # False: a caller that ran the earlier facets in order
        )
        mine = [s for s in record.statuses if s.facet in wanted]
        pending = [s for s in mine if s.state is FacetState.PENDING]
        if pending:
            raise HeldError(
                "; ".join(f"{s.facet}: {s.reason}" for s in pending) + " (answer them and release the request)",
                reason="awaiting_model",
            )
        bad = [s for s in mine if s.state in (FacetState.FAILED, FacetState.SKIPPED)]
        if bad:
            raise MinetlError("; ".join(f"{s.facet} {s.state.value}: {s.reason}" for s in bad))
        specs = load_facets(self._catalog / "minetl" / "facets")
        scope = self.scope(subjects)
        return [
            Result(urn=f, role="rows", store=f"root:{output_file(specs[facet_id(f)], scope)}")
            for f in facets
            if facet_id(f) in specs
        ]

    def read_output(self, facet: str, subjects: Sequence[Urn]) -> pa.Table | None:
        specs = load_facets(self._catalog / "minetl" / "facets")
        path = self._root / output_file(specs[facet], self.scope(subjects))
        return pq.read_table(path) if path.exists() else None  # pyright: ignore[reportUnknownMemberType]

    def write_root(self, path: str, data: bytes) -> None:
        """A layer file under the root, such as a request's output that the next edition reads."""
        target = self._root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_suffix(target.suffix + ".tmp")
        tmp.write_bytes(data)
        tmp.replace(target)

    def read_root(self, name: str) -> pa.Table | None:
        """A layer table under the root (`registry/sites`, `imagery/terrain_products`)."""
        path = self._root / f"{name}.parquet"
        return pq.read_table(path) if path.exists() else None  # pyright: ignore[reportUnknownMemberType]
