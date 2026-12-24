"""Reading back the files a run only adds to, a JSON object a line."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from pathlib import Path


def zoned(said: str) -> str:
    """The same text, when it is a time with its zone; else a `ValueError`. Two such times can always be compared."""
    if datetime.fromisoformat(said).tzinfo is None:
        raise ValueError("a time without a zone")
    return said


def read_lines[T](path: Path, parse: Callable[[bytes], T]) -> tuple[list[T], int]:
    """What `parse` makes of each line, and how many it refused with a `ValueError`. A killed run cuts a line short and
    a disk spoils one: neither ends the run that reads the file. A file that is not there has no lines."""
    found: list[T] = []
    bad = 0
    for line in path.read_bytes().split(b"\n") if path.is_file() else ():
        if not line.strip():
            continue
        try:
            found.append(parse(line))
        except ValueError:
            bad += 1
    return found, bad
