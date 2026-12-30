"""The vocabulary file, `catalog/unify/minetl.yaml`: LinkML's shape read as plain YAML (design section 3 of
`openspec/changes/unify-layer`). A kind is a class, its properties are the class's attributes, a list of terms is an
enum."""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

import duckdb
import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

from minetl.contracts import BASE_COLUMNS
from minetl.contracts.states import Named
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
    tolerance: float | None = Field(default=None, ge=0)
    applies: str | None = None
    of: str | None = None  # the list of terms that each value is about one of
    required: bool = False
    from_: tuple[str, ...] = Field(default=(), alias="from")  # the properties a computed one is worked out from
    expression: str | None = None
    pinned: bool = False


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


class Enum(_Element):
    permissible_values: dict[str, Term]


class Unit(_Part):
    ucum_code: str = Field(pattern=r"\S")


class Property(_Element):
    range: str | None = None
    multivalued: bool = False
    unit: Unit | None = None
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

    @model_validator(mode="after")
    def _ranges(self) -> Ontology:
        known = LINKML_TYPES | self.types.keys() | self.classes.keys() | self.enums.keys()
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

    @model_validator(mode="after")
    def _computed_and_columns(self) -> Ontology:
        faults: list[str] = []
        for kind, holder in self.classes.items():
            for name, said in holder.attributes.items():
                ours = said.annotations
                if bool(ours.from_) != (ours.expression is not None):
                    faults.append(f"{kind}.{name}: a computed property has both from and expression")
                elif ours.expression is not None and (why := _refused(ours.expression, ours.from_)):
                    faults.append(f"{kind}.{name}: expression {why}")
            taken = {c.casefold(): "a common column" for c in BASE_COLUMNS}  # DuckDB names columns without case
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

    def is_year(self, said: Property) -> bool:
        return YEAR_TYPE in self._chain(said.range or self.default_range)

    def is_list(self, said: Property) -> bool:
        """Whether a thing has several values of it: every value, or one for each term it is `of`."""
        return said.annotations.choose is Choose.EVERY or said.annotations.of is not None

    def columns(self, kind: str) -> tuple[KindColumn, ...]:
        """The columns of a kind's table after its `id`, in the order of the vocabulary."""
        out: list[KindColumn] = []
        for name, said in self.classes[kind].attributes.items():
            held = self.value_type(said)
            out.append(KindColumn(name, name, ColumnRole.VALUE))
            if held in (ValueType.QUANTITY, ValueType.COUNT, ValueType.TIME):  # what can be "at least" or "about"
                out.append(KindColumn(f"{name}_{ColumnRole.QUALIFIER}", name, ColumnRole.QUALIFIER))
            if held is ValueType.QUANTITY and said.unit is None:  # the unit differs from value to value
                out.append(KindColumn(f"{name}_{ColumnRole.UNIT}", name, ColumnRole.UNIT))
            if name == POSITION and held is ValueType.GEOMETRY:
                out.append(KindColumn(f"{name}_{ColumnRole.ACCURACY}_m", name, ColumnRole.ACCURACY))
            out.append(KindColumn(f"{name}_{ColumnRole.MISSING}", name, ColumnRole.MISSING))
        return tuple(out)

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
        if unlisted := {c for c in columns if (holder.attributes[c].range or "") not in self.enums}:
            return f"compares a property that has no list of terms: {', '.join(sorted(unlisted))}"
        lists = [self.enums[holder.attributes[c].range or ""] for c in columns]
        terms = {code for listed in lists for code in listed.permissible_values}
        if unknown := words - terms:
            return f"names no term: {', '.join(sorted(unknown))}"
        return None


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


def _refused(expression: str, inputs: Sequence[str]) -> str | None:
    """Why `expression` is not one expression over `inputs` that reads nothing else."""
    if (root := _bare(_parsed(f"SELECT {expression}"))) is None:
        return f"is not one expression: `{expression}`"
    nodes: list[tuple[object, frozenset[str]]] = [(root, frozenset(inputs))]
    while nodes:
        node, names = nodes.pop()
        if isinstance(node, list):
            nodes += [(each, names) for each in cast("list[object]", node)]
        if not isinstance(node, dict):
            continue
        said = cast("dict[str, Any]", node)
        of = said.get("class")
        if of is not None and of not in _EXPRESSION_CLASSES:
            return f"may not hold a {str(of).lower()}"
        if of == "COLUMN_REF" and said["column_names"][0] not in names:
            return f"reads `{'.'.join(said['column_names'])}`, which from does not name"
        if of == "FUNCTION":
            function = said["function_name"]
            if function.lower() not in EXPRESSION_FUNCTIONS or len(said["qualified_name"]["path"]) != 1:
                return f"may not call `{function}`"
        if of == "LAMBDA":
            if said.get("syntax_type") == _ARROW_LAMBDA:  # DuckDB no longer binds it
                return "holds `->`: a lambda is written `lambda x: ...`"
            held: list[object] = [said["lhs"]]
            own: set[str] = set()
            while held:  # one name, or a row of them
                part = held.pop()
                if isinstance(part, list):
                    held += cast("list[object]", part)
                elif isinstance(part, dict):
                    one = cast("dict[str, Any]", part)
                    own.update(one.get("column_names", ()))
                    held += one.values()
            nodes.append((said["expr"], names | own))
            continue
        nodes += [(each, names) for each in said.values()]
    return None


def named(predicate: str) -> tuple[set[str], set[str]]:
    """The columns and the text constants of an SQL predicate, by DuckDB's own parser; none if it is not one."""
    tree = _parsed(f"SELECT 1 WHERE {predicate}")
    columns: set[str] = set()
    words: set[str] = set()
    nodes: list[object] = [] if tree["error"] or len(tree["statements"]) != 1 else [tree]
    while nodes:
        node = nodes.pop()
        if isinstance(node, list):
            nodes += cast("list[object]", node)
        elif isinstance(node, dict):
            said = cast("dict[str, Any]", node)
            if said.get("class") == "COLUMN_REF":
                columns.add(said["column_names"][-1])
            elif said.get("class") == "CONSTANT" and said["literal"]["kind"] == "STRING":
                words.add(said["literal"]["text"])
            nodes += said.values()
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
    """The vocabulary of `file`. An import is a file beside it, named without `.yaml`, whose types, classes and enums
    are added; a name that two of them give is refused."""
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
    return Ontology.model_validate(whole)
