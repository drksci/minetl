"""A table file staged for an edition, with the gate's verdict attached."""

from __future__ import annotations

import io
from collections.abc import Sequence

import pyarrow.parquet as pq
from pydantic import BaseModel, ConfigDict

from minetl.core.canon import sha256_hex
from minetl.core.editions import ColumnEntry, FileEntry
from minetl.core.errors import EditionError
from minetl.core.ids import Urn
from minetl.core.status import Destination
from minetl.publish.layout import table_location


class StagedFile(BaseModel):
    """`destination` has no default: a file cannot be staged without a verdict from the gate."""

    model_config = ConfigDict(frozen=True, arbitrary_types_allowed=True)

    table: Urn
    path: str
    data: bytes
    destination: Destination
    schema_version: str
    rows: int | None = None
    columns: tuple[ColumnEntry, ...] = ()
    home: str | None = None  # the share-alike dataset that holds it, instead of the one its URN names (publish.yaml)

    @property
    def dataset(self) -> str:
        return self.home or table_location(self.table).dataset

    @property
    def sha256(self) -> str:
        return sha256_hex(self.data)

    def check_path(self) -> None:
        folder = table_location(self.table).folder
        if not self.path.startswith(f"{folder}/") or "/../" in self.path or self.path.endswith("/"):
            raise EditionError(f"{self.path} is outside the folder {folder}/ of {self.table}")

    def entry(self, repo_id: str) -> FileEntry:
        return FileEntry(
            table=self.table,
            repo=repo_id,
            path=self.path,
            sha256=self.sha256,
            schema_version=self.schema_version,
            size=len(self.data),
            rows=self.rows,
            columns=self.columns,
        )


def from_parquet(
    table: Urn, path: str, data: bytes, *, destination: Destination, schema_version: str, home: str | None = None
) -> StagedFile:
    """Stage Parquet bytes, reading the row count and the schema from the file's own footer."""
    meta = pq.ParquetFile(io.BytesIO(data))
    columns: Sequence[ColumnEntry] = [ColumnEntry(name=f.name, type=str(f.type)) for f in meta.schema_arrow]
    return StagedFile(
        table=table,
        path=path,
        data=data,
        destination=destination,
        schema_version=schema_version,
        rows=meta.metadata.num_rows,
        columns=tuple(columns),
        home=home,
    )
