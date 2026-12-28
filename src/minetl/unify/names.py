"""The names of the unify layer: every value with a meaning that its settings, questions, answers and records hold."""

from __future__ import annotations

from minetl.contracts.states import Named


class ProviderName(Named):
    """Who answers questions."""

    SESSION = "session"
    ANTHROPIC = "anthropic"


class QuestionKind(Named):
    """The closed set of questions, in the order in which they open."""

    VOCABULARY = "vocabulary"
    CHANGE = "change"
    STANDARD = "standard"
    TABLE = "table"
    CODE = "code"


class Look(Named):
    """The first answer, or the blind second that is compared with it."""

    FIRST = "first"
    SECOND = "second"


class Effort(Named):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    XHIGH = "xhigh"
    MAX = "max"


class CallState(Named):
    """What a call came to."""

    ASKED = "asked"  # handed to the provider; no answer yet
    ANSWERED = "answered"  # the answer passed its schema and its checks
    INVALID = "invalid_answer"  # it did not
    DECLINED = "declined"  # the model refused
    CUT_SHORT = "cut_short"  # it reached its token limit
    BROKEN = "broken"  # the provider gave no reply, or not one to read


class Basis(Named):
    """What an answer can rest on: the parts of the evidence."""

    NAME = "name"
    ALIAS = "alias"
    DESCRIPTION = "description"
    TYPE = "type"
    UNIT = "unit"
    FILL = "fill"
    VALUES = "values"
    SHAPES = "shapes"
    WORDS = "words"
    RANGE = "range"
    CODES = "codes"
    TABLE = "table"  # what the table is, and the columns beside it
    LISTS = "lists"  # the definitions already there


class Meaning(Named):
    """What a `vocabulary` answer says of a column."""

    PROPERTY = "property"  # one that is listed
    NEW_PROPERTY = "new_property"  # one that the answer defines
    KEY = "key"  # it identifies a record, of this table or another; the `table` question says which
    ASIDE = "aside"
    NOT_UNDERSTOOD = "not_understood"


class Aside(Named):
    """Why a column is set aside."""

    SYSTEM = "system"
    REPEATED = "repeated"
    PROJECTION = "projection"
    CODE_OF = "code_of"
    EMPTY = "empty"
    NOT_UNDERSTOOD = "not_understood"


class ValueType(Named):
    """The type of a property's values."""

    NAME = "name"
    TEXT = "text"
    TERM = "term"
    QUANTITY = "quantity"
    COUNT = "count"
    FLAG = "flag"
    TIME = "time"
    GEOMETRY = "geometry"
    RELATION = "relation"


class ColumnPart(Named):
    """The part of another column's value that a column holds."""

    LAT = "lat"
    LON = "lon"
    ZONE = "zone"
    FROM = "from"
    TO = "to"
    UNIT = "unit"
    QUALIFIER = "qualifier"
    ACCURACY = "accuracy"
    NOTE = "note"


class FoundBy(Named):
    """How the publisher writes a term."""

    CODE = "code"
    LABEL = "label"


class CodeMeaning(Named):
    """What a `code` answer says of a value."""

    TERM = "term"
    NEW_TERM = "new_term"
    NOTHING = "nothing"  # the publisher's way to write that there is no value
    NOT_UNDERSTOOD = "not_understood"
    FOR_A_PERSON = "for_a_person"


class Match(Named):
    """How near two meanings are."""

    EXACT = "exact"
    CLOSE = "close"
    BROAD = "broad"
    NONE = "none"


class ChangeOp(Named):
    """What a `change` answer does with the properties it was shown."""

    KEEP = "keep"
    MERGE = "merge"
    RENAME = "rename"
    SPLIT = "split"
    RESTRUCTURE = "restructure"
    NOT_UNDERSTOOD = "not_understood"
