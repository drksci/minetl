"""The names of the unify layer: every value with a meaning that its settings, questions, answers and records hold."""

from __future__ import annotations

from minetl.contracts.states import Named


class ProviderName(Named):
    """Who answers questions."""

    SESSION = "session"
    ANTHROPIC = "anthropic"
    OPENAI = "openai"  # any address that offers the OpenAI-compatible chat protocol


class Enforced(Named):
    """What an endpoint of the compatible protocol can be asked to enforce on an answer."""

    SCHEMA = "schema"
    NONE = "none"


class QuestionKind(Named):
    """The closed set of questions, in the order in which they open."""

    VOCABULARY = "vocabulary"
    CHANGE = "change"
    TABLE = "table"  # the draft of one table's mapping
    CODE = "code"  # which term each of a publisher's words means
    WORDING = "wording"  # whether our own words say what we may not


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
    BROKEN = "broken"  # the provider gave no reply, or not one to read; or it refused every question of a run
    REFUSED = "refused"  # the provider would not take the question itself: free, and a try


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
    EQUALS = "equals"  # the columns whose values its values nearly equal, or go one to one with
    TABLE = "table"  # what the table is, and the columns beside it
    LISTS = "lists"  # the definitions already there


class Meaning(Named):
    """What a `vocabulary` answer says of a column."""

    PROPERTY = "property"  # one that is listed
    NEW_PROPERTY = "new_property"  # one that the answer defines
    DEPENDS_ON = "depends_on"  # another column of the row decides it
    SEVERAL = "several"  # one cell states several properties
    KEY = "key"  # it identifies a record, of this table or another
    ASIDE = "aside"
    NOT_UNDERSTOOD = "not_understood"


class Relation(Named):
    """What a join says of two columns of one source."""

    REPEATED = "repeated"  # it says what a column of another table says, on every row
    CODE_OF = "code_of"  # it is the code of a label beside it, as the publisher declares or names it
    NEAR = "near"  # most of it is the same, or it goes one to one with it: evidence, and no more


class LinkMethod(Named):
    """How a pair of records was found, in the order in which `join` takes them."""

    ERRATUM = "erratum"
    STATED = "stated"
    PLACE_NAME = "place_name"
    PLACE = "place"


class Aside(Named):
    """Why a column is set aside."""

    SYSTEM = "system"
    REPEATED = "repeated"
    CONSTANT = "constant"
    PROJECTION = "projection"
    CODE_OF = "code_of"
    EMPTY = "empty"
    NOT_UNDERSTOOD = "not_understood"
    OUT_OF_SCOPE = "out_of_scope"  # said of a whole table, never of a column


class ColumnPart(Named):
    """What a column is of another column's value."""

    LAT = "lat"
    LON = "lon"
    ZONE = "zone"
    FROM = "from"
    TO = "to"
    UNIT = "unit"
    QUALIFIER = "qualifier"
    ACCURACY = "accuracy"
    NOTE = "note"
    LABEL = "label"  # the publisher's own name for the term, or for the record, that the other column holds


class FoundBy(Named):
    """How a column's terms are found."""

    CODE = "code"
    LABEL = "label"


class RefKind(Named):
    """The kind of thing that a reader's finding refers to: a class of the vocabulary."""

    PLACE = "place"
    TENURE = "tenure"


class ReaderName(Named):
    """A reader of free text (`unify/readers.py`), as a mapping names it."""

    DIMENSIONS = "dimensions_v1"
    DEPTH_PHRASE = "depth_phrase_v1"
    LOCATION_NOTE = "location_note_v1"
    MINING_FIELD = "mining_field_v1"
    OLD_TENURE = "old_tenure_v1"
    URL = "url_v1"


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


class CodeMeaning(Named):
    """What a `code` answer says of a word."""

    TERM = "term"  # a listed one
    NEW_TERM = "new_term"  # one that the answer defines
    NO_TERM = "no_term"  # it names nothing of the list
    NOT_UNDERSTOOD = "not_understood"


class ChangeOp(Named):
    """What a `change` answer does with the properties it was shown."""

    KEEP = "keep"
    MERGE = "merge"
    RENAME = "rename"
    SPLIT = "split"
    RESTRUCTURE = "restructure"
    NOT_UNDERSTOOD = "not_understood"


MAY_REST_ON = "may_rest_on"  # in a column's evidence: the names that an answer's `rests_on` may take for it


class Verdict(Named):
    """What a drafted column is, by the statements of a person's mapping of its source."""

    RIGHT = "correct"  # not "right", which is a name in a parsed query
    CONTRADICTS = "contradicts"  # the person's mapping says another value of the property for the record
    UNSAID = "unsaid"  # it says nothing of it
    MISSED = "missed"  # set aside, and a statement that no other column makes is lost
    UNSCORED = "unscored"  # neither the draft nor the person's mapping states anything of it: no verdict
