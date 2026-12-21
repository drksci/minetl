"""The value model: every materialised value says where it came from and how sure we are (D77, D125)."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, model_validator


class Origin(StrEnum):
    """`source` is what a publisher said; `derived` is computed by rule; `inferred` came from a model.

    They live in separate columns and a computed value never overwrites a `source` one.
    """

    SOURCE = "source"
    DERIVED = "derived"
    INFERRED = "inferred"


class Provenance(BaseModel):
    """Companion fields stamped on every materialised value."""

    model_config = ConfigDict(frozen=True)

    origin: Origin
    source_id: str
    retrieved_at: datetime | None = None
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)
    # Set for derived and inferred values: the facet version and the hash of its inputs.
    facet_version: str | None = None
    inputs_id: str | None = None
    # Set for inferred values only, with the adapter (`batch` or `session`, D161).
    model: str | None = None
    adapter: str | None = None

    @model_validator(mode="after")
    def _origin_fields(self) -> Provenance:
        if self.origin is Origin.SOURCE and self.retrieved_at is None:
            raise ValueError("a source value records when it was retrieved")
        if self.origin is not Origin.SOURCE and (self.facet_version is None or self.inputs_id is None):
            raise ValueError("a derived or inferred value records its facet version and inputs id")
        if (self.origin is Origin.INFERRED) != (self.model is not None):
            raise ValueError("`model` is set exactly when the value is inferred")
        return self


class Value[T](BaseModel):
    """A value with its provenance."""

    model_config = ConfigDict(frozen=True)

    value: T
    provenance: Provenance
