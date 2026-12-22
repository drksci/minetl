"""Local files that another process may be reading."""

from __future__ import annotations

from pathlib import Path


def write_atomic(path: Path, text: str) -> None:
    """Replace `path` whole: a reader sees the old text or the new, never part of either. One writer at a time."""
    part = path.with_name(path.name + ".part")
    part.write_text(text)
    part.replace(path)
