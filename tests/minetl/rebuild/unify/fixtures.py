"""Two small tables of invented publishers, their profiles, and answers to the questions they open."""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from decimal import Decimal
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq

from minetl.contracts.metadata import META_CONTENT
from minetl.engine.stamp import table_hash
from minetl.unify.calls import Call
from minetl.unify.columns import Column, read_columns
from minetl.unify.names import Basis, CallState, ChangeOp, CodeMeaning, Look, Match, Meaning, QuestionKind, ValueType
from minetl.unify.opening import About
from minetl.unify.profile import Stated, profile_table
from minetl.unify.questions import Question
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
    pq.write_table(table.replace_schema_metadata({META_CONTENT: table_hash(table)}), path)
    return path


def profiled(root: Path, stated: Mapping[str, Stated] | None = None) -> list[Column]:
    """The columns of both tables, by way of profile files."""
    files: list[Path] = []
    for source, table in ((SHAFTS, shafts()), (PITS, pits())):
        rows = profile_table(source, "data", [write(table, root / f"{source}.parquet")], stated or {}, SETTINGS)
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
        said: dict[str, Any] = {"meaning": Meaning.NOT_UNDERSTOOD, "property": None}
        if name in ("ID", "numero"):
            said = {"meaning": Meaning.KEY, "property": None}
        elif name == "KIND":
            said = {"meaning": Meaning.PROPERTY, "property": "working.working_type"}
        elif name in ("DEPTH", "profondeur"):
            said = {"meaning": Meaning.NEW_PROPERTY, "property": depth}
            new[depth] = property_(depth, f"How deep it is ({depth})", ValueType.QUANTITY, "m")
        rows.append({"column": at, **said, "aside": None, "why": "w", "rests_on": [Basis.NAME], "confidence": 0.9})
    return {"columns": rows, "new_properties": list(new.values()), "new_kinds": []}


def _change(question: Question) -> dict[str, Any]:
    evidence = question.shown["evidence"]
    candidates = evidence["candidates"]
    into = [min(c["property"] for c in candidates.values())] if candidates else []
    merge = {"op": ChangeOp.MERGE, "candidates": list(candidates), "into": into, "condition": None}
    return {
        "operations": [{**merge, "why": "w", "confidence": 0.9}] if candidates else [],
        "choices": [
            {"dispute": d, "candidate": next(iter(candidates), None), "why": "w", "confidence": 0.9}
            for d in evidence["disputes"]
        ],
        "new_properties": [],
    }


def table_row(name: str, **said: Any) -> dict[str, Any]:
    empty = dict.fromkeys(("of", "part", "with", "names", "to", "by", "unit", "split", "aside"))
    row = {"column": name, "is": [], **empty, "nothing": [], "why": "w", "rests_on": [Basis.NAME], "confidence": 0.9}
    return {**row, **said}


def _table(question: Question) -> dict[str, Any]:
    columns = question.shown["evidence"]["columns"]
    key = next(n for n in columns if n in ("ID", "numero"))
    facts = dict.fromkeys(("key_space", "lang", "country", "point_is", "shape"))
    return {
        "table": {"record": "working", "key": [key], **facts, "constants": [], "why": "w", "confidence": 0.9},
        "columns": [
            table_row(n, **({"is": found} if (found := c["found"]["properties"]) else {"aside": "not_understood"}))
            if n != key
            else table_row(n)
            for n, c in columns.items()
        ],
    }


def _code(question: Question) -> dict[str, Any]:
    terms = {"Shaft": "SHAFT", "Adit": "ADIT"}
    rows = [
        {"value": at, "meaning": CodeMeaning.TERM, "term": terms[v["value"]], "match": Match.EXACT}
        for at, v in question.shown["evidence"]["values"].items()
    ]
    return {"values": [{**r, "gloss": "g", "confidence": 0.9} for r in rows], "new_terms": []}


def answer(question: Question, depth: str = "working.depth_a") -> dict[str, Any]:
    """An answer that passes, to any question that the two tables open."""
    match question.kind:
        case QuestionKind.VOCABULARY:
            said = _vocabulary(question, depth)
        case QuestionKind.CHANGE:
            said = _change(question)
        case QuestionKind.TABLE:
            said = _table(question)
        case _:
            said = _code(question)
    return json.loads(json.dumps(said))


class Answering:
    """A provider that answers at once, each look with a name of its own for a depth."""

    name = SETTINGS.provider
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
