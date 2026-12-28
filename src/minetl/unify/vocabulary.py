"""Today's lists, as the questions show them: kinds, properties and terms, each with its definition. They are an input
to what the model works out, not a result of it."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, cast

import yaml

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
_FOLDED = {"activity": "event", "measure": "event"}
_NOT_STATED = ("record", "view")  # storage of what no publisher states: bookkeeping, and what is computed
_BOOKKEEPING = ("key", "meta", "raw")


@dataclass(frozen=True)
class Vocabulary:
    """`properties` by `<kind>.<name>`; `terms` by list, each a term's code with its definition."""

    kinds: Mapping[str, str] = field(default_factory=lambda: {})
    properties: Mapping[str, Mapping[str, Any]] = field(default_factory=lambda: {})
    terms: Mapping[str, Mapping[str, str]] = field(default_factory=lambda: {})


def present(catalog: Path) -> Vocabulary:
    """The lists of the catalogue. A property has its name, label, type, unit and list, and no definition: the notes
    that the registry keeps instead name the columns of publishers, and would give away what a question asks."""
    terms: dict[str, dict[str, str]] = {}
    for file in sorted((catalog / "ontology").glob("*.yaml")):
        data = cast("dict[str, Any]", yaml.safe_load(file.read_text()))
        if isinstance(data.get("terms"), dict) and data.get("name"):
            terms[str(data["name"])] = {
                str(code): "; ".join(str(t[w]) for w in ("label", "description") if t.get(w))
                for code, t in cast("dict[str, dict[str, Any]]", data["terms"]).items()
            }
    registry = cast("dict[str, Any]", yaml.safe_load((catalog / "model" / "attributes.yaml").read_text()))
    properties: dict[str, dict[str, Any]] = {}
    for row in cast("list[dict[str, Any]]", registry["attributes"]):
        if row.get("storage") in _NOT_STATED or row.get("role") in _BOOKKEEPING:
            continue
        entity = str(row["entity"])
        if (kind := _FOLDED.get(entity, entity)) not in KINDS:
            continue
        said: dict[str, Any] = {
            "label": cast("dict[str, Any]", row.get("gold") or {}).get("label"),
            "type": row.get("value_type"),
            "unit": row.get("unit"),
            "terms": row.get("vocabulary") if row.get("vocabulary") in terms else None,
        }
        properties.setdefault(f"{kind}.{row['id']}", {k: v for k, v in said.items() if v})
    return Vocabulary(KINDS, properties, terms)
