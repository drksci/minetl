"""What the gate, the cards and the status manifest know about one source: the descriptive and licence fields
of its catalogue entry. The entry's hash is carried so a changed entry is visible in an edition."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict


class SourceInfo(BaseModel):
    model_config = ConfigDict(frozen=True)

    source_id: str  # machine id, e.g. au_qld_minocc
    title: str
    publisher: str
    country: str  # ISO 3166-1 alpha-2
    country_name: str
    admin1: str | None = None  # ISO 3166-2, None for a national source
    admin1_name: str | None = None
    kind: str  # connector kind
    url: str | None = None
    licence: str | None = None
    licence_url: str | None = None
    # `confirmed` (the publisher's own statement was read) or `inferred`. Shown, never gating (D109).
    licence_evidence: str | None = None
    attribution: str | None = None
    # Only an explicit `true` lets a source out. Anything else, or nothing, withholds it.
    redistribute: bool | None = None
    entry_sha256: str = ""
