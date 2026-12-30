"""`docs.json`: the documentation of the facets dataset as one file, which a page can be drawn from alone.

Nothing in it is written for it. The words are those of the catalogue (the `catalog_*` tables of the commit it is
part of) and of the code (first lines of docstrings and of help). It holds no time, commit or code version, so it
changes only when something it describes does.
"""

from __future__ import annotations

import ast
import inspect
import json
import re
import sys
from collections.abc import Mapping
from enum import StrEnum
from pathlib import Path
from types import ModuleType
from typing import Any, cast

import jsonschema
import pyarrow as pa
import typer

from minetl.contracts import docs_path, facet_card_path, facet_prefix, schema_path, source_card_path, types
from minetl.contracts.columns import NOT_STATED_LICENCE
from minetl.contracts.paths import MANIFEST
from minetl.contracts.records import SCHEMA_FOLDER
from minetl.contracts.states import StatSubject
from minetl.contracts.types import UnifyTable
from minetl.landing.raw import SOURCE_REPO
from minetl.producers.site import SITE
from minetl.producers.spec import ProducerSpec
from minetl.producers.statement import STATEMENT
from minetl.runner import card, card_page, derived, facet_card
from minetl.runner.catalog_tables import CATALOG, CatalogueError
from minetl.runner.catalogue import licence_label

Row = dict[str, Any]


def _first_line(doc: str | None, what: str) -> str:
    lines = inspect.cleandoc(doc or "").splitlines()
    if not lines or not lines[0].strip():
        raise CatalogueError(f"{what} has no first docstring line")
    return lines[0].strip()


def _first_sentence(text: str) -> str:
    return " ".join(text.split("\n\n")[0].split()).split(". ")[0].rstrip(".") + "."


def _assigns(module: ModuleType, name: str) -> bool:
    """Whether the module's own source binds `name`, rather than importing it."""
    return any(
        isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == name for t in node.targets)
        for node in ast.parse(inspect.getsource(module)).body
    )


def _module_of(spec: ProducerSpec, default: str) -> ModuleType:
    """The module that declares a producer; `default` for one that is not a module's own name."""
    for full, module in sorted(sys.modules.items()):
        if full.startswith("minetl."):
            for name, value in list(vars(module).items()):
                if value is spec and _assigns(module, name):
                    return module
    return sys.modules[default]


def producers() -> list[Row]:
    """Every producer whose rows are published, with the producers it comes after."""
    declared = [
        (STATEMENT, (), __name__),
        (SITE, (STATEMENT.id,), __name__),
        (CATALOG, (), __name__),
        *((e.spec, e.after, e.steps.__module__) for e in derived.REGISTRY),
    ]
    return [
        {
            "id": spec.id,
            "version": spec.version,
            "cost": spec.cost,
            "summary": _first_line(_module_of(spec, default).__doc__, f"producer {spec.id}"),
            "reads": list(after),
            "writes": [o.name for o in spec.outputs],
        }
        for spec, after, default in sorted(declared, key=lambda d: d[0].id)
    ]


def commands(app: typer.Typer) -> list[Row]:
    """Every command of `--help`, with its options."""
    out: list[Row] = []
    found: Any = typer.main.get_command(app)
    for name, command in sorted(cast("Mapping[str, Any]", found.commands).items()):
        options = [
            {
                "name": max(cast("list[str]", p.opts), key=len),
                "summary": _first_line(p.help, f"option {p.name} of command {name}"),
            }
            for p in command.params
            if p.param_type_name == "option"
        ]
        summary = _first_line(command.help, f"command {name}")
        out.append({"name": name, "summary": summary, "options": sorted(options, key=lambda o: o["name"])})
    return out


def enums() -> list[Row]:
    """The enumerations of `minetl.contracts`."""
    found = [v for v in vars(types).values() if isinstance(v, type) and issubclass(v, StrEnum) and v is not StrEnum]
    out = [
        {
            "name": re.sub(r"(?<!^)(?=[A-Z])", "_", kind.__name__).lower(),
            # its own `__doc__`: `inspect.getdoc` would hand a bare class that of `StrEnum`
            "summary": _first_line(kind.__doc__, f"enumeration {kind.__name__}"),
            "values": [m.value for m in kind],
        }
        for kind in found
    ]
    return sorted(out, key=lambda e: cast("str", e["name"]))


# the unify tables that a build writes: the schema of any other is not published, so that no table is announced before
# it is there. Today's facet `statement` is not the unify table of that name, so a facet's name says nothing here
BUILT: frozenset[UnifyTable] = frozenset()


def _schemas() -> list[Path]:
    """The schemas that are published."""
    unbuilt = {t.value for t in UnifyTable} - {t.value for t in BUILT}
    return [p for p in sorted(SCHEMA_FOLDER.glob("*.json")) if p.stem not in unbuilt]


def records() -> list[Row]:
    """The records published with a JSON Schema."""
    return [
        {
            "name": path.stem,
            "summary": _first_line(json.loads(path.read_text()).get("description"), f"record {path.stem}"),
            "schema": schema_path(path.stem),
        }
        for path in _schemas()
    ]


def _dataset(repo_id: str, summary: str) -> Row:
    return {"id": repo_id, "url": f"https://huggingface.co/datasets/{repo_id}", "summary": summary}


def _datasets(repo_id: str) -> list[Row]:
    warning = " ".join(card_page.WARNING.replace("**", "").split())
    found = [
        _dataset(repo_id, _first_sentence(facet_card.INTRO)) | {"caveats": warning, "manifest": MANIFEST},
        _dataset(SOURCE_REPO, _first_sentence(card.INTRO)),
    ]
    return sorted(found, key=lambda d: cast("str", d["id"]))


def _facets(tables: Mapping[str, pa.Table]) -> list[Row]:
    """Every facet of the commit, the `catalog_*` tables among them. The catalogue does not describe those: they have
    the card's words, and none for their columns."""
    outputs = {
        o.name: (spec, o)
        for spec in (STATEMENT, SITE, CATALOG, *(e.spec for e in derived.REGISTRY))
        for o in spec.outputs
    }
    stats = tables["catalog_stat"].to_pylist()
    counts = {(s["subject"], s["property"]): s for s in stats if s["source_id"] is None and s["value"] is None}
    properties = tables["catalog_property"].to_pylist()
    rows: list[Row] = []

    def facet(name: str, about: Mapping[str, Any], row_count: int, found: list[Row]) -> Row:
        spec, output = outputs[name]
        published = {p["name"] for p in found}
        return {
            "name": name,
            "title": about["title"],
            "summary": about["summary"],
            "caveats": about["caveats"],
            "producer": spec.id,
            "producer_version": spec.version,
            "origin": output.origin.value,
            "partitioned_by": about["partitioned_by"],
            # a single column that makes the identity is published as `id`
            "identity": list(output.id) if set(output.id) <= published else ["id"],
            "row_count": row_count,
            "path": facet_prefix(name).rstrip("/"),
            "card": facet_card_path(name),
            "properties": sorted(found, key=lambda p: p["name"]),
        }

    keys = ("name", "type", "summary", "unit", "values", "content_type")
    for about in tables["catalog_facet"].to_pylist():
        name = about["id"]
        found = [
            {**{k: p[k] for k in keys}, "filled_count": counts[name, p["name"]]["filled_count"]}
            for p in properties
            if p["facet"] == name
        ]
        rows.append(facet(name, about, counts[name, None]["total_count"], found))
    for name, table in tables.items():
        found = [
            {
                **dict.fromkeys(keys),
                "name": column,
                "type": str(table.schema.field(column).type),
                "filled_count": table.num_rows - table[column].null_count,
            }
            for column in table.column_names
        ]
        about = {
            "title": name,
            "summary": facet_card.CATALOG_ABOUT[name],
            "caveats": None,
            "partitioned_by": "all",
        }
        rows.append(facet(name, about, table.num_rows, found))
    return sorted(rows, key=lambda f: f["name"])


def _sources(tables: Mapping[str, pa.Table]) -> list[Row]:
    stats = tables["catalog_stat"].to_pylist()
    keys = ("title", "publisher", "country", "region", "summary", "caveats", "kind", "url", "cadence",
            "licence_url", "attribution", "state", "state_reason", "last_error_class", "last_error",
            "success_rate_30d")  # fmt: skip
    times = ("last_checked_at", "last_ok_at", "failing_since")  # measured: when a source was asked, not this file
    return [
        {
            "id": s["id"],
            **{k: s[k] for k in keys},
            **{k: s[k].isoformat() if s[k] else None for k in times},
            "licence": licence_label(None if s["licence"] == NOT_STATED_LICENCE else s["licence"]),
            "card": source_card_path(s["id"]),
            # not the fetch history: its counts are dated, and the file holds no time
            "row_counts": {
                r["subject"]: r["total_count"]
                for r in stats
                if r["source_id"] == s["id"] and r["property"] is None and r["subject"] != StatSubject.FETCH
            },
        }
        for s in sorted(tables["catalog_source"].to_pylist(), key=lambda s: s["id"])
    ]


def _connectors(tables: Mapping[str, pa.Table]) -> list[Row]:
    return [
        {
            "kind": c["id"],
            **{k: c[k] for k in ("summary", "storage_modes")},
            "options_schema": json.loads(c["options_schema"]),
        }
        for c in sorted(tables["catalog_connector"].to_pylist(), key=lambda c: c["id"])
    ]


def check(data: bytes) -> Row:
    """The file, read and held to its schema."""
    found: Row = json.loads(data)
    jsonschema.validate(found, json.loads((SCHEMA_FOLDER / "docs.json").read_text()))
    return found


def documents(repo_id: str, tables: Mapping[str, pa.Table]) -> dict[str, str]:
    """`docs.json` and the schema of every record, by dataset path. `tables` are the commit's `catalog_*` tables."""
    from minetl.runner.__main__ import app  # here: `__main__` imports the cycle, which imports this

    docs = {
        "datasets": _datasets(repo_id),
        "facets": _facets(tables),
        "producers": producers(),
        "sources": _sources(tables),
        "connectors": _connectors(tables),
        "commands": commands(app),
        "enums": enums(),
        "records": records(),
    }
    text = json.dumps(docs, indent=1, sort_keys=True, ensure_ascii=False) + "\n"
    check(text.encode())
    return {docs_path(): text} | {schema_path(p.stem): p.read_text() for p in _schemas()}
