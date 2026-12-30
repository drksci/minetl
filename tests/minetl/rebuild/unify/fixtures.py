"""Two small tables of invented publishers, their profiles, and answers to the questions they open."""

from __future__ import annotations

import json
from collections.abc import Sequence
from decimal import Decimal
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq

from minetl.contracts.metadata import META_CONTENT
from minetl.engine.stamp import hashed
from minetl.unify.calls import Call
from minetl.unify.columns import Column, read_columns
from minetl.unify.names import (
    Aside,
    Basis,
    CallState,
    ChangeOp,
    CodeMeaning,
    Look,
    Meaning,
    ProviderName,
    QuestionKind,
    ValueType,
)
from minetl.unify.opening import About
from minetl.unify.parts import Question
from minetl.unify.profile import profile_table
from minetl.unify.providers.port import Provider
from minetl.unify.settings import Settings

CATALOG = Path(__file__).resolve().parents[4] / "catalog"
SETTINGS = Settings.load(CATALOG)
SHAFTS, PITS = "xx_example_shafts", "xx_example_pits"
PERSON = "Alex Example"
ABOUT = {
    SHAFTS: About("Shafts", "A survey", "XX", "en"),
    PITS: About("Fosses", "Une agence", "XX", "fr"),
}


def shafts() -> pa.Table:
    n = 40
    return pa.table(
        {
            "ID": [f"S-{i}" for i in range(n)],
            "KIND": ["Shaft", "Adit"] * (n // 2),
            "DEPTH": [float(i) for i in range(n)],
            "OWNER": [PERSON] * n,
            "SIZE": [f"{i % 9 + 1}x{i % 7 + 1}.{i}" for i in range(n)],
            "METALS": [["Au;Cu", "Au", "Cu;Pb", "Pb;Au;Cu", "Sn;Au", "Sn;Cu", "Sn", "Pb"][i % 8] for i in range(n)],
            "REMARKS": [
                f"see {PERSON} at a.b{i}@example.org about the timbered shaft near the creek" for i in range(n)
            ],
            "BLANK": pa.nulls(n, pa.string()),
        }
    )


def pits() -> pa.Table:
    return pa.table({"numero": list(range(100, 130)), "profondeur": [i / 2 for i in range(30)]})


def write(table: pa.Table, path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(table.replace_schema_metadata({META_CONTENT: hashed(table)[1]}), path)
    return path


def profiled(root: Path) -> list[Column]:
    """The columns of both tables, by way of profile files."""
    files: list[Path] = []
    for source, table in ((SHAFTS, shafts()), (PITS, pits())):
        rows = profile_table(source, "data", [write(table, root / f"{source}.parquet")], SETTINGS)
        files.append(root / f"{source}-profile.parquet")
        pq.write_table(rows.append_column("source", pa.array([source] * rows.num_rows)), files[-1])
    return read_columns(files)


# ---- answers


def property_(name: str, definition: str, kind: ValueType = ValueType.TEXT, unit: str | None = None) -> dict[str, Any]:
    said = {"id": name, "label": name, "definition": definition, "type": kind, "unit": unit, "terms": None}
    return {**said, "why": "w", "confidence": 0.8}


def _vocabulary(question: Question, depth: str) -> dict[str, Any]:
    rows: list[dict[str, Any]] = []
    new: dict[str, Any] = {}
    for at, column in question.shown["evidence"]["columns"].items():
        name = column["name"]
        said: dict[str, Any] = {"meaning": Meaning.NOT_UNDERSTOOD, "properties": []}
        if name in ("ID", "numero"):
            said = {"meaning": Meaning.KEY, "properties": []}
        elif name == "KIND":
            said = {"meaning": Meaning.PROPERTY, "properties": ["working.working_type"]}
        elif name in ("DEPTH", "profondeur"):
            said = {"meaning": Meaning.NEW_PROPERTY, "properties": [depth]}
            new[depth] = property_(depth, f"How deep it is ({depth})", ValueType.QUANTITY, "m")
        rest = {"decided_by": None, "about": None, "aside": None, "why": "w", "rests_on": [Basis.NAME]}
        rows.append({"column": at, **said, **rest, "confidence": 0.9})
    return {"columns": rows, "new_properties": list(new.values()), "new_kinds": []}


def _change(question: Question) -> dict[str, Any]:
    evidence = question.shown["evidence"]
    candidates = evidence["candidates"]
    into = [min(c["property"] for c in candidates.values())] if candidates else []
    merge = {"op": ChangeOp.MERGE, "candidates": list(candidates), "into": into, "condition": None}
    return {
        "operations": [{**merge, "why": "w", "confidence": 0.9}] if candidates else [],
        "choices": [{"dispute": d, "side": "s1", "why": "w", "confidence": 0.9} for d in evidence["disputes"]],
        "new_properties": [],
    }


_SURE = {"why": "w", "rests_on": [Basis.NAME], "confidence": 0.9}


def row(column: str, *properties: str, **said: Any) -> dict[str, Any]:
    """One row of a block of a `table` answer."""
    none = dict.fromkeys(("of", "part", "with", "names", "to", "by", "unit", "split"))
    return {"column": column, **none, "is": list(properties), "nothing": [], **_SURE, **said}


def block(kind: str, key_space: str, key: list[str], *rows: dict[str, Any], query: str | None = None) -> dict[str, Any]:
    record = {"kind": kind, "key_space": key_space, "key": key, "compiles": False, "lists": False}
    return {"query": query, "record": record, "point_is": None, "constant": [], "columns": list(rows)}


def mapping(*blocks: dict[str, Any], **aside: str) -> dict[str, Any]:
    """A `table` answer: its blocks, and the columns set aside with the reason."""
    out = {"out_of_scope": False, "lang": "en", "country": None, "distance_m": None, "copied_m": None}
    rows = [{"column": c, "reason": why, **_SURE} for c, why in aside.items()]
    return {**out, "aside": rows, "blocks": list(blocks), "why": "w", "confidence": 0.9}


def _table(question: Question) -> dict[str, Any]:
    """A working for each row, by its first column: a column with a proposed property has a row for it, and nothing
    else is understood."""
    evidence = question.shown["evidence"]
    key, *rest = [c["name"] for c in evidence["columns"]]
    listed = question.shown["lists"]["properties"]["working"]
    proposed = {c["name"]: c.get("proposed", {}).get("properties", []) for c in evidence["columns"]}
    rows: list[dict[str, Any]] = []
    for name in rest:
        for kind, _, short in (p.partition(".") for p in proposed[name][:1]):
            assert kind == "working"
            said = {
                "by": "label" if "list" in listed[short] else None,
                "unit": "m" if short.startswith("depth") else None,
            }
            rows.append(row(name, short, **said))
    aside = {c: Aside.NOT_UNDERSTOOD for c in rest if not proposed[c]}
    return mapping(block("working", evidence["table"]["source"], [key], *rows), **aside)


def _code(question: Question) -> dict[str, Any]:
    said = {"meaning": CodeMeaning.NO_TERM, "term": None, **_SURE}
    return {"values": [{"value": v, **said} for v in question.shown["evidence"]["values"]], "new_terms": []}


def _wording(question: Question) -> dict[str, Any]:
    texts = question.shown["evidence"]["texts"]
    return {"texts": [{"text": t, "claims": False, "why": "w"} for t in texts]}


def answer(question: Question, depth: str = "working.depth_a") -> dict[str, Any]:
    """An answer that passes, to any question that the two tables open."""
    match question.kind:
        case QuestionKind.VOCABULARY:
            said = _vocabulary(question, depth)
        case QuestionKind.CHANGE:
            said = _change(question)
        case QuestionKind.TABLE:
            said = _table(question)
        case QuestionKind.CODE:
            said = _code(question)
        case QuestionKind.WORDING:
            said = _wording(question)
    return json.loads(json.dumps(said))


class Answering:
    """A provider that answers at once, each look with a name of its own for a depth."""

    name = ProviderName.SESSION
    is_paid = False

    def __init__(self) -> None:
        self.sent: list[Call] = []

    def ready(self) -> None: ...

    def goes_together(self, call: Call) -> bool:
        return False

    def most(self, call: Call) -> Decimal:
        return Decimal(0)

    def send(self, calls: Sequence[Call]) -> list[Call]:
        self.sent += calls
        depth = {Look.FIRST: "working.depth_b", Look.SECOND: "working.depth_a"}
        return [c.ended(CallState.ANSWERED, model="m", answer=answer(c.question, depth[c.look])) for c in calls]

    def collect(self, waiting: Sequence[Call], log: Any) -> list[Call]:
        return []


def at_every(settings: Settings, provider: Provider) -> dict[str, Provider]:
    """The one provider for every endpoint of the settings."""
    return dict.fromkeys(settings.endpoints, provider)
