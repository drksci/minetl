"""The enumerations of NAMING.md section 6. Values are the strings written to files; they never change meaning."""

from __future__ import annotations

from enum import StrEnum


class Origin(StrEnum):
    """Who said a value: a publisher, a rule that derives it, a model that inferred it, or a named person."""

    SOURCE = "source"
    DERIVED = "derived"
    INFERRED = "inferred"
    CURATED = "curated"


class MappingOrigin(StrEnum):
    """Who gave a column its meaning."""

    CURATED = "curated"
    DERIVED = "derived"
    INFERRED = "inferred"


class Missing(StrEnum):
    """Why a cell has no value."""

    UNKNOWN = "unknown"  # the publisher says that it is not known
    NOT_APPLICABLE = "not_applicable"  # the property does not apply to this record
    NOT_ASKED = "not_asked"
    PENDING = "pending"
    ERROR = "error"
    INVALID = "invalid"
    NOT_FILLABLE = "not_fillable"


class UnitStatus(StrEnum):
    """What a fetch found for one unit of a source: stored, the same as before, set aside or no longer there."""

    LANDED = "landed"
    UNCHANGED = "unchanged"
    QUARANTINED = "quarantined"
    GONE = "gone"


class ResourceKind(StrEnum):
    """What a resource of a source is: a table, a set of files, a raster or a live service."""

    TABLE = "table"
    FILES = "files"
    RASTER = "raster"
    SERVICE = "service"


class Storage(StrEnum):
    """Whether a resource's bytes are kept, only pointed to, or never stored."""

    KEEP = "keep"
    REFERENCE = "reference"
    NEVER = "never"


class Completion(StrEnum):
    """How much of a resource is to be fetched: all of it, its listing only, or a sample."""

    ALL = "all"
    METADATA = "metadata"
    SAMPLE = "sample"


class ErrorClass(StrEnum):
    """Why an attempt on a source failed, which decides whether and how it is tried again."""

    TRANSIENT = "transient"
    REFUSED = "refused"
    RESOURCE = "resource"
    INVALID = "invalid"
    CHANGED_SHAPE = "changed_shape"


class ErratumOp(StrEnum):
    """What an erratum does to the record it names."""

    REPLACE = "replace"
    CLEAR = "clear"
    EXCLUDE = "exclude"
    LINK = "link"
    UNLINK = "unlink"
    NOTE = "note"


class ErratumRelation(StrEnum):
    """The relations an erratum can say a record has (`link`) or does not have (`unlink`)."""

    SAME_AS = "same_as"
    PART_OF = "part_of"
    SITE_DOCUMENT = "site_document"


class ErratumState(StrEnum):
    """What became of an erratum when it was compared with the publisher's stored tables."""

    APPLIED = "applied"
    RECORDED = "recorded"
    ADOPTED = "adopted"
    STALE = "stale"
    UNMATCHED = "unmatched"
    CONFLICT = "conflict"


class UnifyTable(StrEnum):
    """The tables of the unify layer that are not a kind's: a kind's table is named for its kind."""

    STATEMENT = "statement"
    LINK = "link"
    MEMBER = "member"
    CELL = "cell"
    CHANGE = "change"
    CHECK = "check"
    MAPPING = "mapping"
    PROPERTY = "property"
    TERM = "term"


class ChangeOperation(StrEnum):
    """What a change does to the vocabulary or to a mapping."""

    MAP = "map"
    ADD = "add"
    RENAME = "rename"
    MERGE = "merge"
    SPLIT = "split"
    RESTRUCTURE = "restructure"
    CHOOSE = "choose"
    UNDO = "undo"


class ChangeState(StrEnum):
    """What became of a change."""

    APPLIED = "applied"
    WAITING = "waiting"
    REFUSED = "refused"
    UNDONE = "undone"
    ADOPTED = "adopted"
