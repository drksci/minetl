"""The run history: one row for each attempt on a source (`contracts.RunRow`), appended to a file in the store's root.
`fill` and the cycle write it; `status`, the `run` facet and the next run read it."""

from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path

from pydantic import TypeAdapter

from minetl.contracts.records import RunRow
from minetl.contracts.states import RowKind, RunStatus
from minetl.core.lines import read_lines, zoned
from minetl.store.files import Files

HISTORY = "runs.jsonl"
_ROW = TypeAdapter(RunRow)


def store_root(store: Files) -> Path:
    """The folder of a store on this machine: where its run history and its lock are."""
    found = store.local_path("")
    if found is None:
        raise ValueError(
            "the run history and the lock are files in the store's root: the store must be a folder or a file:// URL"
        )
    return Path(found)


def _row(line: bytes) -> RunRow:
    row = _ROW.validate_json(line)
    for check, said in ((RowKind, row.kind), (RunStatus, row.status), (zoned, row.started_at), (zoned, row.ended_at)):
        check(said)
    return row


def read_history(root: Path) -> tuple[list[RunRow], int]:
    """The rows, and how many lines are none and were left out."""
    return read_lines(root / HISTORY, _row)


def history(root: Path) -> list[RunRow]:
    return read_history(root)[0]


def record(root: Path, row: RunRow) -> None:
    root.mkdir(parents=True, exist_ok=True)
    with (root / HISTORY).open("a+b") as f:
        if f.tell():
            f.seek(-1, 2)
            if f.read(1) != b"\n":  # end a line cut short, so this row is not lost with it
                f.write(b"\n")
        f.write((json.dumps(asdict(row), sort_keys=True) + "\n").encode())
