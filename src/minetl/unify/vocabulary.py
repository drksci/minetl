"""Today's lists, as the questions show them: kinds, properties and terms, each with its definition. They are an input
to what the model works out, not a result of it."""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from itertools import islice
from pathlib import Path
from typing import Any, cast

import yaml
from pydantic import BaseModel, ConfigDict

from minetl.unify.names import ValueType

# The kinds to start from (design section 2), and what the registry of attributes still calls them.
KINDS = {
    "site": "A mine, prospect or mineral occurrence; a group of mines is a site of kind group.",
    "working": "One physical feature of mining: a shaft, adit, pit, dump or opening.",
    "document": "A report, plan, map, article or image set, with its files.",
    "place": "A named area or point that is not a mine: town, region, country, mining field, map sheet, basin.",
    "party": "A person or body with a role.",
    "tenure": "A title to mine or explore.",
    "event": "Something dated that happened or was measured at a site: production, a resource estimate, exploration.",
}
FOLDED = {"activity": "event", "measure": "event"}
DEFINITIONS = "unify_definitions.yaml"
FIRST_TERMS = 12  # terms shown of a list, with the number of them all
_ORIGIN = re.compile(r"\s*\([^)]*\)")  # a note of where a term came from: it can name a publisher's column


class _Own(BaseModel):
    """A property that the registry does not have."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    label: str
    definition: str
    type: ValueType


@dataclass(frozen=True)
class Vocabulary:
    """`properties` by `<kind>.<name>`; `terms` by list, each a term's code with its definition."""

    kinds: Mapping[str, str] = field(default_factory=lambda: {})
    properties: Mapping[str, Mapping[str, Any]] = field(default_factory=lambda: {})
    terms: Mapping[str, Mapping[str, str]] = field(default_factory=lambda: {})

    def first_terms(self) -> dict[str, Any]:
        return {
            name: {"count": len(terms), "first": dict(islice(terms.items(), FIRST_TERMS))}
            for name, terms in self.terms.items()
        }


def present(catalog: Path) -> Vocabulary:
    """The lists of the catalogue. A property is listed when `unify_definitions.yaml` defines it; its label, type, unit
    and list are the registry's, or said there of one that the registry does not have. The registry's notes are left
    out: they name the columns of publishers, and would give away what a question asks."""
    terms: dict[str, dict[str, str]] = {}
    for file in sorted((catalog / "ontology").glob("*.yaml")):
        data = cast("dict[str, Any]", yaml.safe_load(file.read_text()))
        if isinstance(data.get("terms"), dict) and data.get("name"):
            terms[str(data["name"])] = {
                str(code): "; ".join(_ORIGIN.sub("", str(t[w])) for w in ("label", "description") if t.get(w))
                for code, t in cast("dict[str, dict[str, Any]]", data["terms"]).items()
            }
    registry = cast("dict[str, Any]", yaml.safe_load((catalog / "model" / "attributes.yaml").read_text()))
    rows: dict[str, dict[str, Any]] = {}
    for row in cast("list[dict[str, Any]]", registry["attributes"]):
        entity = str(row["entity"])
        rows.setdefault(f"{FOLDED.get(entity, entity)}.{row['id']}", row)
    defined = cast("dict[str, str | dict[str, Any]]", yaml.safe_load((catalog / DEFINITIONS).read_text()))
    ours = {name: said for name, said in defined.items() if not isinstance(said, str)}
    if wrong := (defined.keys() - ours.keys() - rows.keys()) | (ours.keys() & rows.keys()):
        raise ValueError(f"{DEFINITIONS}: in the registry, or with a type of its own: {', '.join(sorted(wrong))}")
    properties: dict[str, dict[str, Any]] = {
        name: _Own.model_validate(said).model_dump() for name, said in ours.items()
    }
    for name, definition in defined.items():
        if name in ours:
            continue
        row = rows[name]
        said: dict[str, Any] = {
            "label": cast("dict[str, Any]", row.get("gold") or {}).get("label"),
            "definition": definition,
            "type": row.get("value_type"),
            "unit": row.get("unit"),
            "terms": row.get("vocabulary") if row.get("vocabulary") in terms else None,
        }
        properties[name] = {k: v for k, v in said.items() if v}
    return Vocabulary(KINDS, {name: properties[name] for name in defined}, terms)
