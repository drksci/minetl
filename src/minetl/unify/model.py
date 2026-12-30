"""The vocabulary file, `catalog/unify/minetl.yaml`: LinkML's shape read as plain YAML (design section 3 of
`openspec/changes/unify-layer`). A kind is a class, its properties are the class's attributes, a list of terms is an
enum."""

from __future__ import annotations

from pathlib import Path
from typing import Any, cast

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


class Choose(Named):
    """Which of several values of a property is shown; with none said, the order of statements alone decides."""

    LARGEST = "largest"
    SMALLEST = "smallest"
    EVERY = "every"


class _Part(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Annotations(_Part):
    """Our additions to LinkML, and the only ones."""

    choose: Choose | None = None
    tolerance: float | None = Field(default=None, ge=0)
    applies: str | None = None
    judgement: bool = False
    pinned: bool = False


class _Element(_Part):
    title: str | None = None
    description: str | None = None
    aliases: tuple[str, ...] = ()
    exact_mappings: tuple[str, ...] = ()
    close_mappings: tuple[str, ...] = ()
    broad_mappings: tuple[str, ...] = ()
    in_subset: tuple[str, ...] = ()
    annotations: Annotations = Annotations()


class Term(_Element):
    pass


class Enum(_Element):
    permissible_values: dict[str, Term]


class Unit(_Part):
    ucum_code: str


class Property(_Element):
    range: str | None = None
    multivalued: bool = False
    unit: Unit | None = None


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


def _read(file: Path) -> dict[str, Any]:
    return cast("dict[str, Any]", yaml.load(file.read_text(encoding="utf-8"), Loader=yaml.CSafeLoader))


def load(file: Path) -> Ontology:
    """The vocabulary of `file`. An import is a file beside it, named without `.yaml`, whose types, classes and enums
    are added; a name that two of them give is refused."""
    whole = _read(file)
    for name in whole.get("imports", ()):
        if name.startswith(BUILTIN):
            continue
        included = _read(file.parent / f"{name}.yaml")
        for section in ("types", "classes", "enums"):
            have = whole.setdefault(section, {})
            added = included.get(section, {})
            if twice := have.keys() & added.keys():
                raise ValueError(f"{name}.yaml: {section} given twice: {', '.join(sorted(twice))}")
            have.update(added)
    return Ontology.model_validate(whole)
