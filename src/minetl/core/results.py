"""What a request produced: an artifact (content-addressed, with a URN) or rows written back."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict

from minetl.core.ids import Urn


class Result(BaseModel):
    model_config = ConfigDict(frozen=True)

    urn: Urn
    role: str = "artifact"  # artifact, rendition, rows
    sha256: str | None = None
    media_type: str | None = None
    bytes: int | None = None
    store: str | None = None  # `<bucket>:<path>`, or the table written
    destination: str | None = None  # public, withheld, link_only
