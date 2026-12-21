"""Outcomes and verdicts that cross abstraction boundaries."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field

from minetl.core.ids import Urn


class Outcome(StrEnum):
    """How a Job run ended. `held` means an edition was built but never became current."""

    OK = "ok"
    DEGRADED = "degraded"
    HELD = "held"
    FAILED = "failed"


class Level(StrEnum):
    PASS = "pass"
    WARN = "warn"
    FAIL = "fail"


class Destination(StrEnum):
    PUBLIC = "public"
    WITHHELD = "withheld"
    LINK_ONLY = "link_only"


class Finding(BaseModel):
    """One result of a Check about one subject."""

    model_config = ConfigDict(frozen=True)

    check: Urn
    subject: Urn
    level: Level
    message: str = ""


class RunRecord(BaseModel):
    """One per Job run: the outcome and, per source, how it went."""

    model_config = ConfigDict(frozen=True)

    job: Urn
    started_at: datetime
    finished_at: datetime
    outcome: Outcome
    edition: Urn | None = None
    sources: dict[str, Outcome] = Field(default_factory=dict)
