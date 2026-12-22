"""The enumerations of NAMING.md section 6. Values are the strings written to files; they never change meaning."""

from __future__ import annotations

from enum import StrEnum


class Origin(StrEnum):
    """Where a value came from. The existing column and its three values (PLATFORM invariant 2)."""

    SOURCE = "source"
    DERIVED = "derived"
    INFERRED = "inferred"


class Missing(StrEnum):
    """Why a cell has no value."""

    NOT_ASKED = "not_asked"
    PENDING = "pending"
    ERROR = "error"
    INVALID = "invalid"
    NOT_FILLABLE = "not_fillable"


class RowStatus(StrEnum):
    CURRENT = "current"
    SUPERSEDED = "superseded"
    WITHDRAWN = "withdrawn"


class UnitStatus(StrEnum):
    LANDED = "landed"
    UNCHANGED = "unchanged"
    QUARANTINED = "quarantined"
    GONE = "gone"


class ResourceKind(StrEnum):
    TABLE = "table"
    FILES = "files"
    RASTER = "raster"
    SERVICE = "service"


class Storage(StrEnum):
    KEEP = "keep"
    EXTRACT = "extract"
    REFERENCE = "reference"
    NEVER = "never"


class Backfill(StrEnum):
    SYNC = "sync"
    TRICKLE = "trickle"


class ErrorClass(StrEnum):
    TRANSIENT = "transient"
    REFUSED = "refused"
    RESOURCE = "resource"
    INVALID = "invalid"
    CHANGED_SHAPE = "changed_shape"
