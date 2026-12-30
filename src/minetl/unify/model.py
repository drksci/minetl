"""The vocabulary file, `catalog/unify/minetl.yaml`: LinkML's shape read as plain YAML (design section 3 of
`openspec/changes/unify-layer`). A kind is a class, its properties are the class's attributes, a list of terms is an
enum."""

from __future__ import annotations

import json
from collections.abc import Collection, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Any, cast

import duckdb
import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

from minetl.contracts import BASE_COLUMNS
from minetl.contracts.states import Named
from minetl.unify.held import worked_out
from minetl.unify.names import ValueType

# LinkML's own types (`linkml:types`), which a file imports rather than declares.
LINKML_TYPES = frozenset(
    {
        "boolean",
        "curie",
        "date",
        "date_or_datetime",
        "datetime",
        "decimal",
        "double",
        "float",
        "integer",
        "jsonpath",
        "jsonpointer",
        "ncname",
        "nodeidentifier",
        "objectidentifier",
        "sparqlpath",
        "string",
        "time",
        "uri",
        "uriorcurie",
    }
)
BUILTIN = "linkml:"
NUMBERS = frozenset({"decimal", "double", "float", "integer"})
WHOLE = "integer"
FLAGS = "boolean"
TIMES = frozenset({"date", "date_or_datetime", "datetime", "time"})
# types that the vocabulary file declares, and that the layer treats by name
GEOMETRY_TYPE = "geometry"
NAME_TYPE = "name"
YEAR_TYPE = "year"
POSITION = "position"  # the property whose stated accuracy a kind's table holds beside it
# the DuckDB type of a value in a kind's table; every other type of value is text
_DUCK = {ValueType.QUANTITY: "DOUBLE", ValueType.COUNT: "BIGINT", ValueType.FLAG: "BOOLEAN", ValueType.GEOMETRY: "BLOB"}
# What the expression of a computed property may be made of, as DuckDB's parser names it. The file may be written by a
# model, so what is not listed is refused: no query, no star, no parameter, and no function that reads anything.
_EXPRESSION_CLASSES = frozenset(
    "BETWEEN CASE CAST COLUMN_REF COMPARISON CONJUNCTION CONSTANT FUNCTION LAMBDA OPERATOR TYPE".split()  # noqa: SIM905
)
_ARROW_LAMBDA = "SINGLE_ARROW"
# read as words: a list of them would be a hundred lines
_FUNCTION_WORDS = """
+ - * / // % ^ ** || ~~ !~~ ~~* !~~*
abs round floor ceil trunc sign sqrt pow power exp ln log log10 log2 pi radians degrees sin cos tan asin acos atan atan2
greatest least nullif lower upper trim length len strlen concat concat_ws contains starts_with ends_with substr
substring replace regexp_matches regexp_extract array_to_string list_value list_pack struct_pack struct_extract
list_extract list_transform list_apply list_filter list_reduce list_contains list_has_any list_has_all list_position
list_concat list_distinct list_unique list_sort list_reverse_sort list_sum list_avg list_min list_max list_count
list_aggregate flatten
"""
EXPRESSION_FUNCTIONS = frozenset(_FUNCTION_WORDS.split())
INCLUDABLE = frozenset({"id", "name", "prefixes", "default_prefix", "types", "classes", "enums"})
SHARED = ("types", "classes", "enums")  # what an include adds to
TERMS_NAMED_BY = {"group": "commodity_group", "realm": "working_realm"}  # a term's annotation, and the list it is of


# what an area's files add to a kind's table; DuckDB names columns without case
AREA_COLUMNS = ("bbox", "h3", "sources")


class Choose(Named):
    """Which of several values of a property is shown; with none said, the order of statements alone decides."""

    LARGEST = "largest"
    SMALLEST = "smallest"
    EVERY = "every"


class ColumnRole(Named):
    """What a column of a kind's table says of its property."""

    VALUE = "value"
    QUALIFIER = "qualifier"
    UNIT = "unit"
    ACCURACY = "accuracy"
    MISSING = "missing"


@dataclass(frozen=True)
class KindColumn:
    name: str
    property: str
    role: ColumnRole


class _Part(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Annotations(_Part):
    """Our additions to LinkML, on a property."""

    choose: Choose | None = None
    tolerance: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    applies: str | None = None
    of: str | None = None  # the list of terms that each value is about one of
    required: bool = False
    from_: tuple[str, ...] = Field(default=(), alias="from")  # the properties a computed one is worked out from
    expression: str | None = None
    pinned: bool = False
    past: bool = False  # it records what has happened: a date or a year of it is not after that of the fetch


class TermAnnotations(_Part):
    """Our additions to LinkML, on a term."""

    judgement: bool = False
    pinned: bool = False
    group: str | None = None  # of a commodity, a term of `commodity_group`
    realm: str | None = None  # of a type of working, a term of `working_realm`
    from_year: int | None = None  # of an era: the first year in it
    to_year: int | None = None  # and the first after it
    summable: bool | None = None  # of a type of period: whether amounts over it may be added


class _Element(_Part):
    title: str | None = None
    description: str | None = None
    aliases: tuple[str, ...] = ()
    exact_mappings: tuple[str, ...] = ()
    close_mappings: tuple[str, ...] = ()
    broad_mappings: tuple[str, ...] = ()
    in_subset: tuple[str, ...] = ()


class Term(_Element):
    annotations: TermAnnotations = TermAnnotations()


TermCode = Annotated[str, Field(pattern=r"^[A-Z0-9_]+$", max_length=64)]


class Enum(_Element):
    permissible_values: dict[TermCode, Term]


class Unit(_Part):
    ucum_code: str = Field(pattern=r"\S")


class Property(_Element):
    range: str | None = None
    multivalued: bool = False
    unit: Unit | None = None
    minimum_value: float | None = None  # LinkML's own words, each said of every value; both bounds are a value
    maximum_value: float | None = None
    pattern: str | None = None  # searched for, as JSON Schema does: anchored where it has to be the whole text
    annotations: Annotations = Annotations()


class Kind(_Element):
    attributes: dict[str, Property] = Field(default_factory=lambda: {})


class Type(_Element):
    typeof: str
    uri: str | None = None


class Subset(_Element):
    pass


class Ontology(_Part):
    """The file with what it includes, as one."""

    id: str
    name: str
    prefixes: dict[str, str] = Field(default_factory=lambda: {})
    default_prefix: str | None = None
    default_range: str = "string"
    imports: tuple[str, ...] = ()
    subsets: dict[str, Subset] = Field(default_factory=lambda: {})
    types: dict[str, Type] = Field(default_factory=lambda: {})
    classes: dict[str, Kind] = Field(default_factory=lambda: {})
    enums: dict[str, Enum] = Field(default_factory=lambda: {})

    def judgements(self, listed: str) -> frozenset[str]:
        """The terms of a list that judge access or safety: a person writes them, and nothing of ours proposes one."""
        terms = self.enums[listed].permissible_values
        return frozenset(code for code, term in terms.items() if term.annotations.judgement)

    @model_validator(mode="after")
    def _ranges(self) -> Ontology:
        names = [*LINKML_TYPES, *self.types, *self.classes, *self.enums]
        if shared := sorted({name for name in names if names.count(name) > 1}):
            raise ValueError(f"one name for two of the types, kinds and lists: {', '.join(f'`{n}`' for n in shared)}")
        known = set(names)
        unknown = [
            f"{kind}.{name}: range `{said.range}`"
            for kind, holder in self.classes.items()
            for name, said in holder.attributes.items()
            if said.range is not None and said.range not in known
        ]
        if self.default_range not in known:
            unknown.append(f"default_range `{self.default_range}`")
        if unknown:
            raise ValueError(f"no enum, kind or type of that name: {'; '.join(unknown)}")
        return self

    @model_validator(mode="after")
    def _units_and_applies(self) -> Ontology:
        faults: list[str] = []
        for kind, holder in self.classes.items():
            for name, said in holder.attributes.items():
                if said.unit and self._base(said.range or self.default_range) not in NUMBERS:
                    faults.append(f"{kind}.{name}: a unit, and no number")
                ours = said.annotations
                faults += [f"{kind}.{name}: {why}" for why in self._unbounded(said)]
                if ours.applies is not None and (why := self._unread(holder, ours.applies)):
                    faults.append(f"{kind}.{name}: applies {why}")
                if ours.of is not None and ours.of not in self.enums:
                    faults.append(f"{kind}.{name}: of `{ours.of}`, which is no list")
                if unknown := set(ours.from_) - holder.attributes.keys():
                    faults.append(f"{kind}.{name}: from names no property: {', '.join(sorted(unknown))}")
        for listed, enum in self.enums.items():
            for code, term in enum.permissible_values.items():
                for key, of in TERMS_NAMED_BY.items():
                    value = getattr(term.annotations, key)
                    if value is not None and (of not in self.enums or value not in self.enums[of].permissible_values):
                        faults.append(f"{listed}.{code}: {key} `{value}` is no term of {of}")
        if faults:
            raise ValueError("; ".join(faults))
        return self

    def _unbounded(self, said: Property) -> Iterator[str]:
        """Why a bound of a property is not one on its values."""
        held = self.value_type(said)
        low, high = said.minimum_value, said.maximum_value
        if (low is not None or high is not None) and held not in (ValueType.QUANTITY, ValueType.COUNT):
            yield "a bound, and no number or year"
        if low is not None and high is not None and low > high:
            yield "minimum_value is above maximum_value"
        if said.pattern is None:
            return
        if held not in (ValueType.TEXT, ValueType.NAME):
            yield "a pattern, and no text"
            return
        with duckdb.connect() as parser:
            try:
                parser.execute("SELECT regexp_matches('', ?)", [said.pattern]).fetchall()
            except duckdb.Error:
                yield "its pattern is no regular expression"

    @model_validator(mode="after")
    def _computed_and_columns(self) -> Ontology:
        faults: list[str] = []
        for kind, holder in self.classes.items():
            for name, said in holder.attributes.items():
                ours = said.annotations
                if bool(ours.from_) != (ours.expression is not None):
                    faults.append(f"{kind}.{name}: a computed property has both from and expression")
                elif ours.expression is not None and (why := self._unbound(holder, said)):
                    faults.append(f"{kind}.{name}: expression {why}")
            # and those of an area's files: the box, the H3 cell, and the sources of a thing of several
            taken = {c.casefold(): "a common column" for c in (*BASE_COLUMNS, *AREA_COLUMNS)}
            for column in self.columns(kind):
                of = f"of `{column.property}`"
                if (other := taken.setdefault(column.name.casefold(), of)) != of:
                    faults.append(f"{kind}: two columns named `{column.name}`, {other} and {of}")
            try:
                self.computed(kind)
            except ValueError as error:
                faults.append(str(error))
        if faults:
            raise ValueError("; ".join(faults))
        return self

    def _chain(self, range_: str) -> list[str]:
        """A range and the types it is a type of, the last its base."""
        chain = [range_]
        while chain[-1] in self.types and self.types[chain[-1]].typeof not in chain:
            chain.append(self.types[chain[-1]].typeof)
        return chain

    def _base(self, range_: str) -> str:
        return self._chain(range_)[-1]

    def value_type(self, said: Property) -> ValueType:
        range_ = said.range or self.default_range
        if range_ in self.enums:
            return ValueType.TERM
        if range_ in self.classes:
            return ValueType.RELATION
        chain = self._chain(range_)
        if GEOMETRY_TYPE in chain:
            return ValueType.GEOMETRY
        if NAME_TYPE in chain:
            return ValueType.NAME
        base = chain[-1]
        if base == FLAGS:
            return ValueType.FLAG
        if base == WHOLE:
            return ValueType.COUNT
        if base in NUMBERS:
            return ValueType.QUANTITY
        return ValueType.TIME if base in TIMES else ValueType.TEXT

    def _unbound(self, holder: Kind, said: Property) -> str | None:
        """Why the expression of a computed property cannot be worked out over its inputs."""
        ours = said.annotations
        assert ours.expression is not None
        if why := _refused(ours.expression, ours.from_):
            return why
        inputs = {name: holder.attributes[name] for name in ours.from_ if name in holder.attributes}
        unitless = [n for n, s in inputs.items() if self.value_type(s) is ValueType.QUANTITY and s.unit is None]
        if unitless:  # their units differ from value to value
            return f"reads a quantity with no one unit: {', '.join(unitless)}"
        row = ", ".join(
            f'CAST(NULL AS {self.duck_type(s)}) AS "{n.replace(chr(34), chr(34) * 2)}"' for n, s in inputs.items()
        )
        of = self.enums[ours.of].permissible_values if ours.of is not None else None
        listed = self.enums.get(said.range or self.default_range)
        result = worked_out(
            self.value_type(said),
            self.duck_type(said),
            self.is_list(said),
            listed.permissible_values if listed else (),
            of,
            "raw",
        )
        with duckdb.connect() as empty:
            try:
                bound = empty.sql(f"SELECT TRY(({ours.expression}\n)) AS raw FROM (SELECT {row}) LIMIT 0")
                if str(bound.types[0]).endswith("[]") != self.is_list(said):
                    return "gives a list where one value is held, or one value where a list is"
                empty.execute(f"SELECT {result} FROM ({bound.sql_query()})").fetchall()
            except duckdb.Error as error:
                return f"does not bind: {str(error).splitlines()[0]}"
        return None

    def duck_type(self, said: Property) -> str:
        """The DuckDB type of the property's column in its kind's table."""
        duck = _DUCK.get(self.value_type(said), "VARCHAR")
        if said.annotations.of is not None:
            duck = f'STRUCT("of" VARCHAR, "value" {duck})'
        return f"{duck}[]" if self.is_list(said) else duck

    def is_year(self, said: Property) -> bool:
        return YEAR_TYPE in self._chain(said.range or self.default_range)

    def is_list(self, said: Property) -> bool:
        """Whether a thing has several values of it: every value, or one for each term it is `of`."""
        return said.annotations.choose is Choose.EVERY or said.annotations.of is not None

    def columns(self, kind: str) -> tuple[KindColumn, ...]:
        """The columns of a kind's table after its `id`: the values in the order of the vocabulary, then what is said
        beside each."""
        values: list[KindColumn] = []
        beside: list[KindColumn] = []
        for name, said in self.classes[kind].attributes.items():
            held = self.value_type(said)
            values.append(KindColumn(name, name, ColumnRole.VALUE))
            if held in (ValueType.QUANTITY, ValueType.COUNT, ValueType.TIME):  # what can be "at least" or "about"
                beside.append(KindColumn(f"{name}_{ColumnRole.QUALIFIER}", name, ColumnRole.QUALIFIER))
            if held is ValueType.QUANTITY and said.unit is None:  # the unit differs from value to value
                beside.append(KindColumn(f"{name}_{ColumnRole.UNIT}", name, ColumnRole.UNIT))
            if name == POSITION and held is ValueType.GEOMETRY:
                beside.append(KindColumn(f"{name}_{ColumnRole.ACCURACY}_m", name, ColumnRole.ACCURACY))
            beside.append(KindColumn(f"{name}_{ColumnRole.MISSING}", name, ColumnRole.MISSING))
        return (*values, *beside)

    def computed(self, kind: str) -> tuple[tuple[str, ...], ...]:
        """The computed properties of a kind, in rounds: each is worked out after those that it reads."""
        inputs = {
            name: set(said.annotations.from_) - {name}
            for name, said in self.classes[kind].attributes.items()
            if said.annotations.expression is not None
        }
        rounds: list[tuple[str, ...]] = []
        while inputs:
            ready = tuple(name for name, read in inputs.items() if not read & inputs.keys())
            if not ready:
                raise ValueError(f"{kind}: computed from one another: {', '.join(sorted(inputs))}")
            rounds.append(ready)
            for name in ready:
                del inputs[name]
        return tuple(rounds)

    def _unread(self, holder: Kind, predicate: str) -> str | None:
        """Why `predicate` is not one over the record's own terms: it names properties of the kind, and every word it
        compares them with is a term of one of their lists."""
        columns, words = named(predicate)
        if not columns:
            return f"names no property: `{predicate}`"
        if unknown := columns - holder.attributes.keys():
            return f"names no property: {', '.join(sorted(unknown))}"
        if why := _refused(predicate, columns):  # it goes into the choice's SQL, and the file may be a model's
            return why
        if unlisted := {c for c in columns if (holder.attributes[c].range or "") not in self.enums}:
            return f"compares a property that has no list of terms: {', '.join(sorted(unlisted))}"
        lists = [self.enums[holder.attributes[c].range or ""] for c in columns]
        terms = {code for listed in lists for code in listed.permissible_values}
        if unknown := words - terms:
            return f"names no term: {', '.join(sorted(unknown))}"
        return _no_condition(predicate, columns)


def _no_condition(predicate: str, columns: Collection[str]) -> str | None:
    """Why `predicate` does not say true or false of a row of terms, which the choice hands it as text."""
    row = ", ".join(f'CAST(NULL AS VARCHAR) AS "{c.replace(chr(34), chr(34) * 2)}"' for c in columns)
    with duckdb.connect() as empty:
        try:
            said = str(empty.sql(f"SELECT TRY(({predicate}\n)) FROM (SELECT {row}) LIMIT 0").types[0])
        except duckdb.Error as error:
            return f"does not bind: {str(error).splitlines()[0]}"
    return None if said == "BOOLEAN" else f"is {said}, not true or false"


def _parsed(sql: str) -> dict[str, Any]:
    """`sql` as DuckDB's own parser reads it."""
    with duckdb.connect() as parser:  # its own: a result left unread on the shared one would stop the next user of it
        rows = parser.execute("SELECT json_serialize_sql(?)", [sql]).fetchall()
    return cast("dict[str, Any]", json.loads(rows[0][0]))


def _bare(tree: dict[str, Any]) -> dict[str, Any] | None:
    """The one selected expression of a query that has nothing else, or None."""
    if tree["error"] or len(tree["statements"]) != 1:
        return None
    node = dict(tree["statements"][0]["node"])
    selected = node.pop("select_list", [])
    empty = dict(_parsed("SELECT 1")["statements"][0]["node"])
    del empty["select_list"]
    return selected[0] if node == empty and len(selected) == 1 else None


def _nodes(tree: object) -> Iterator[tuple[dict[str, Any], frozenset[str]]]:
    """Every node of a parsed expression, each with the names that the lambdas around it give."""
    held: list[tuple[object, frozenset[str]]] = [(tree, frozenset())]
    while held:
        node, own = held.pop()
        if isinstance(node, list):
            held += [(each, own) for each in cast("list[object]", node)]
        if not isinstance(node, dict):
            continue
        said = cast("dict[str, Any]", node)
        yield said, own
        if said.get("class") == "LAMBDA":
            names = {n for part, _ in _nodes(said["lhs"]) for n in part.get("column_names", ())}
            held.append((said["expr"], own | names))
        else:
            held += [(each, own) for each in said.values()]


def _refused(expression: str, inputs: Collection[str]) -> str | None:
    """Why `expression` is not one expression over `inputs` that reads nothing else."""
    if (root := _bare(_parsed(f"SELECT {expression}"))) is None:
        return f"is not one expression: `{expression}`"
    for node, own in _nodes(root):
        of = node.get("class")
        if of is not None and of not in _EXPRESSION_CLASSES:
            return f"may not hold a {str(of).lower()}"
        if of == "COLUMN_REF" and node["column_names"][0] not in own.union(inputs):
            return f"reads `{'.'.join(node['column_names'])}`, which from does not name"
        if of == "FUNCTION":
            function = node["function_name"]
            if function.lower() not in EXPRESSION_FUNCTIONS or len(node["qualified_name"]["path"]) != 1:
                return f"may not call `{function}`"
        if of == "LAMBDA" and node.get("syntax_type") == _ARROW_LAMBDA:  # DuckDB no longer binds it
            return "holds `->`: a lambda is written `lambda x: ...`"
    return None


def named(predicate: str) -> tuple[set[str], set[str]]:
    """The columns and the text constants of an SQL predicate, by DuckDB's own parser; none if it is not one."""
    tree = _parsed(f"SELECT 1 WHERE {predicate}")
    columns: set[str] = set()
    words: set[str] = set()
    for node, own in _nodes([] if tree["error"] or len(tree["statements"]) != 1 else tree):
        if node.get("class") == "COLUMN_REF" and node["column_names"][-1] not in own:
            columns.add(node["column_names"][-1])
        elif node.get("class") == "CONSTANT" and node["literal"]["kind"] == "STRING":
            words.add(node["literal"]["text"])
    return columns, words


class _OneOfEach(yaml.CSafeLoader):
    """YAML that says a key once: a second one would silently replace the first."""

    def construct_mapping(self, node: yaml.MappingNode, deep: bool = False) -> dict[Any, Any]:
        keys = [str(cast("object", self.construct_object(key, deep=True))) for key, _ in node.value]
        if twice := {key for key in keys if keys.count(key) > 1}:
            raise ValueError(f"given twice in one file: {', '.join(sorted(twice))}, line {node.start_mark.line + 1}")
        return super().construct_mapping(node, deep)


def read_yaml(file: Path) -> dict[str, Any]:
    """A file a person wrote, refused with a `ValueError` where a key is given twice."""
    return cast("dict[str, Any]", yaml.load(file.read_text(encoding="utf-8"), Loader=_OneOfEach))


def load(file: Path) -> Ontology:
    """The vocabulary of `file`."""
    return Ontology.model_validate(read_whole(file))


def read_whole(file: Path) -> dict[str, Any]:
    """`file` with what it includes, as one and not yet checked. An import is a file beside it, named without `.yaml`,
    whose types, classes and enums are added; a name that two of them give is refused."""
    whole = read_yaml(file)
    for name in whole.get("imports", ()):
        if name.startswith(BUILTIN):
            continue
        included = read_yaml(file.parent / f"{name}.yaml")
        if unread := included.keys() - INCLUDABLE:
            raise ValueError(f"{name}.yaml: an include has no section {', '.join(sorted(unread))}")
        for section in SHARED:
            have = whole.setdefault(section, {})
            added = included.get(section, {})
            if twice := have.keys() & added.keys():
                raise ValueError(f"{name}.yaml: {section} given twice: {', '.join(sorted(twice))}")
            have.update(added)
    return whole
