"""An edition: the unit of publication, a manifest naming immutable files (D94, D117)."""

from __future__ import annotations

import re
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

from minetl.core.ids import EDITION_RE, Urn

_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


class FileEntry(BaseModel):
    model_config = ConfigDict(frozen=True)

    table: Urn
    path: str
    sha256: str
    schema_version: str

    @field_validator("sha256")
    @classmethod
    def _hex(cls, value: str) -> str:
        if not _SHA256_RE.match(value):
            raise ValueError("sha256 must be 64 lower-case hex digits")
        return value


class EditionManifest(BaseModel):
    """Everything a reader needs to rebuild what was published, pinned by hash and version."""

    model_config = ConfigDict(frozen=True)

    edition: str
    created_at: datetime
    catalogue_version: str
    code_version: str
    files: tuple[FileEntry, ...] = Field(default=())

    @field_validator("edition")
    @classmethod
    def _edition_id(cls, value: str) -> str:
        if not EDITION_RE.match(value):
            raise ValueError("edition id must be <yyyy-mm-dd>.<n>")
        return value
