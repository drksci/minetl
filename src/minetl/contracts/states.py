"""Values with a meaning that code compares, matches and writes, each declared once (task 7.16).

They are not in `types`: `docs.json` publishes the enumerations of `types`, and these are not part of it. A member is
its plain string everywhere a value is written or shown, `repr` included, so a name in code changes no byte of a file.
"""

from __future__ import annotations

from enum import StrEnum


class Named(StrEnum):
    """The base of these enumerations: `repr` and `%r` show the plain string, as `str` and JSON do."""

    def __repr__(self) -> str:
        return repr(str(self))


class RunStatus(Named):
    """What an attempt on a source came to (`RunRow.status`)."""

    OK = "ok"
    UNCHANGED = "unchanged"
    HELD = "held"
    FAILED = "failed"


class RowKind(Named):
    """Which attempt a row of the run history records (`RunRow.kind`): a fetch, or a stage after it."""

    RUN = "run"
    CHECK = "check"


class SourceState(Named):
    """The states of `status`, in the order its summary counts them."""

    LIVE = "live"
    STORED = "stored"
    DUE = "due"
    ON_DEMAND = "on demand"
    WAITING = "waiting"
    FAILING = "failing"
    HELD = "held"
    NOT_FILLED = "not filled"
    NO_READER = "no reader"


class NotFilled(Named):
    """Why a catalogue entry is never fetched (`not_filled`). Its note gives the date and what was looked at."""

    BLOCKED = "blocked"  # refused to our client and to an ordinary browser
    TERMS = "terms"  # the publisher's terms forbid passing it on
    LOGIN = "login"  # an account, a key, a form or a CAPTCHA stands before it
    NO_DATASET = "no dataset"  # nothing at the address, or behind it, that is data
    DOWN = "down"  # no answer, or a server error, on two separate occasions
    COVERED = "covered"  # another entry reads it: `covered_by` names that entry
    UNDECIDED = "undecided"  # it could be read, and the owner has to say whether or how


class BuildStage(Named):
    """The stages of building from what is stored, in order; each is also the engine's name and work folder for it."""

    TABLES = "tables"
    BASE = "base"
    DERIVED = "derived"


class AttemptStage(Named):
    """Where an attempt failed: what a run row's message starts with."""

    SOURCE = "source"
    FETCH = "fetch"
    DECODE = "decode"
    PUBLISH = "publish"
    BUILD = "build"
    FACETS = "facets"


class Unclassed(Named):
    """The error of a failure that no `ErrorClass` names: what a run could not finish."""

    ERROR = "error"


class Part(Named):
    """What a unit of a fetch holds of its table: rows, or geometry that completes rows already given."""

    ROWS = "rows"
    GEOMETRY = "geometry"


class OutputKind(Named):
    """What a producer writes: a facet, or a source's table resource."""

    FACET = "facet"
    TABLE = "table"


class KeyFrom(Named):
    """How the key column of a source table is known."""

    STATED = "stated"  # the service or its protocol keeps it unique
    FOUND = "found"  # nobody states one, and this column is distinct on every row
    NONE = "none"


class Cost(Named):
    """What making a producer's rows again costs."""

    FREE = "free"
    CPU = "cpu"
    METERED = "metered"


class PartitionedBy(Named):
    """How a facet's files are cut, as `catalog_facet` says it."""

    SOURCE = "source"
    ALL = "all"


class StatSubject(Named):
    """The subjects of `catalog_stat` that are not a facet's name."""

    RECORD = "record"
    FETCH = "fetch"
