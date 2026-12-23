"""The run history: one row for each attempt on a source (`contracts.RunRow`), appended to a file in the store's root.
`fill` and the cycle write it; `status`, the `run` facet and the next run read it."""

from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path

from minetl.contracts.records import RunRow
from minetl.store.files import Files

HISTORY = "runs.jsonl"


def store_root(store: Files) -> Path:
    """The folder of a store on this machine: where its run history and its lock are."""
    found = store.local_path("")
    if found is None:
        raise ValueError(
            "the run history and the lock are files in the store's root: the store must be a folder or a file:// URL"
        )
    return Path(found)


def history(root: Path) -> list[RunRow]:
    path = root / HISTORY
    if not path.is_file():
        return []
    rows: list[RunRow] = []
    for line in path.read_text().splitlines():
        try:
            rows.append(RunRow(**json.loads(line)))
        except (ValueError, TypeError):  # a line cut short by a run that was killed, or a blank one
            continue
    return rows


def record(root: Path, row: RunRow) -> None:
    root.mkdir(parents=True, exist_ok=True)
    with (root / HISTORY).open("a+b") as f:
        if f.tell():
            f.seek(-1, 2)
            if f.read(1) != b"\n":  # end a line cut short, so this row is not lost with it
                f.write(b"\n")
        f.write((json.dumps(asdict(row), sort_keys=True) + "\n").encode())
