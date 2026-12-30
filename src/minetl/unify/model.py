"""The vocabulary file, `catalog/unify/minetl.yaml`: LinkML's shape read as plain YAML (design section 3 of
`openspec/changes/unify-layer`). A kind is a class, its properties are the class's attributes, a list of terms is an
enum."""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any, cast

import duckdb
import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

from minetl.contracts.states import Named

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
YEAR = "year"  # the vocabulary's type of a calendar year
TIMES = frozenset({"date", "datetime", "date_or_datetime"})  # LinkML's types of a day
INCLUDABLE = frozenset({"id", "name", "prefixes", "default_prefix", "types", "classes", "enums"})
SHARED = ("types", "classes", "enums")  # what an include adds to
TERMS_NAMED_BY = {"group": "commodity_group", "realm": "working_realm"}  # a term's annotation, and the list it is of


class Choose(Named):
    """Which of several values of a property is shown; with none said, the order of statements alone decides."""

    LARGEST = "largest"
    SMALLEST = "smallest"
    EVERY = "every"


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
        range_ = said.range or self.default_range
        base = self._base(range_)
        low, high = said.minimum_value, said.maximum_value
        if (low is not None or high is not None) and base not in NUMBERS:
            yield "a bound, and no number or year"
        if low is not None and high is not None and low > high:
            yield "minimum_value is above maximum_value"
        if said.pattern is None:
            return
        if range_ in self.enums or range_ in self.classes or base != "string":
            yield "a pattern, and no text"
            return
        with duckdb.connect() as parser:
            try:
                parser.execute("SELECT regexp_matches('', ?)", [said.pattern]).fetchall()
            except duckdb.Error:
                yield "its pattern is no regular expression"

    def _base(self, range_: str) -> str:
        seen: set[str] = set()
        while range_ in self.types and range_ not in seen:
            seen.add(range_)
            range_ = self.types[range_].typeof
        return range_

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


def named(predicate: str) -> tuple[set[str], set[str]]:
    """The columns and the text constants of an SQL predicate, by DuckDB's own parser; none if it is not one."""
    with duckdb.connect() as parser:  # its own: a result left unread on the shared one would stop the next user of it
        rows = parser.execute("SELECT json_serialize_sql(?)", [f"SELECT 1 WHERE {predicate}"]).fetchall()
    tree: dict[str, Any] = json.loads(rows[0][0])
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
