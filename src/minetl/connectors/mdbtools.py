"""mdbtools (https://github.com/mdbtools/mdbtools) run as separate programs: names, schema, counts, rows.

Ported from AMA's `stage/extract.py` (D162: minetl imports nothing from `ama`) and made to stream, so a
267 MB database never sits in memory as text. The parsing layer takes strings, so it is tested on recorded
output without the tools installed.
"""

from __future__ import annotations

import csv
import io
import os
import pathlib
import re
import subprocess
import tempfile
from collections.abc import Iterator
from dataclasses import dataclass

from minetl.connectors.ports import allow_field_size
from minetl.core.errors import ChangedShapeError, MinetlError, TransientError

# What `mdb-export -0` prints for a NULL, so that "" and NULL stay different.
NULL_SENTINEL = "\x1fNULL\x1f"
DATE_FORMAT = "%Y-%m-%d %H:%M:%S"
TIMEOUT_S = 900


class ToolMissingError(MinetlError):
    """mdbtools is not installed on this machine."""


@dataclass(frozen=True)
class Column:
    name: str
    access_type: str  # as `mdb-schema` writes it: "Text (60)", "Numeric (6, 0)", "Long Integer", ...
    required: bool


def _env() -> dict[str, str]:
    return dict(os.environ, MDB_ICONV="UTF-8")


def run(args: list[str]) -> str:
    """One mdbtools program, whole output as text."""
    try:
        p = subprocess.run(args, capture_output=True, timeout=TIMEOUT_S, env=_env())
    except FileNotFoundError as e:
        raise ToolMissingError(f"{args[0]} is not installed (mdbtools)") from e
    except subprocess.TimeoutExpired as e:
        raise TransientError(f"{args[0]} timed out") from e
    if p.returncode != 0:
        raise ChangedShapeError(f"{args[0]} exited {p.returncode}: {p.stderr.decode('utf-8', 'replace')[:200]}")
    return p.stdout.decode("utf-8")


def version() -> str:
    """The mdbtools version, for the run record."""
    try:
        p = subprocess.run(["mdb-export", "--version"], capture_output=True, timeout=30, env=_env())
    except FileNotFoundError as e:
        raise ToolMissingError("mdb-export is not installed (mdbtools)") from e
    return (p.stdout or p.stderr).decode("utf-8", "replace").strip()


def table_names(path: pathlib.Path) -> list[str]:
    """User tables in the database's own order (names contain spaces); system tables are skipped."""
    out = run(["mdb-tables", "-1", "-t", "table", str(path)])
    return [n for n in out.split("\n") if n.strip() and not n.startswith("MSys")]


def count(path: pathlib.Path, table: str) -> int:
    return int(run(["mdb-count", str(path), table]).strip())


def schema_text(path: pathlib.Path) -> str:
    return run(["mdb-schema", "--no-indexes", "--no-comments", "--no-drop-table", "--relations", str(path), "access"])


_IDENT = r'(?:\[([^\]]+)\]|"([^"]+)"|`([^`]+)`)'


def parse_schema(text: str) -> dict[str, list[Column]]:
    """Columns, in order, of every table in `mdb-schema ... access` output (identifiers may hold spaces)."""
    tables: dict[str, list[Column]] = {}
    for m in re.finditer(r"CREATE TABLE\s+" + _IDENT + r"\s*\((.*?)\n\s*\)\s*;", text, re.S | re.I):
        name = next(g for g in m.groups()[:3] if g)
        cols: list[Column] = []
        for line in m.group(4).split("\n"):
            lm = re.match(r"\s*" + _IDENT + r"\s+(.*?)\s*,?\s*$", line)
            if not lm:
                continue
            rest = lm.group(4)
            required = bool(re.search(r"\bNOT NULL\b", rest, re.I))
            rest = re.sub(r"\s*(NOT NULL|NULL)\b.*$", "", rest, flags=re.I).strip()
            cols.append(Column(next(g for g in lm.groups()[:3] if g), rest, required))
        tables[name] = cols
    return tables


def parse_header(header: list[str], declared: list[str] | None) -> list[str]:
    """`mdb-export` does not quote its header line, so a name with a comma ("Map Name (100,000)") is split in two
    and every value would land one column to the left. When the header is the declared names joined by commas,
    the declared names are the header."""
    if declared and len(header) > len(declared) and ",".join(header) == ",".join(declared):
        return list(declared)
    return header


def rows(
    path: pathlib.Path, table: str, declared: list[str] | None = None
) -> Iterator[tuple[list[str], list[str | None]]]:
    """Stream `mdb-export`: yields (columns, values) per row; NULL is None and "" stays "". The tool's exit status is
    checked at the end, so a failure part-way raises instead of yielding a short table."""
    allow_field_size(2 * path.stat().st_size)  # no field is longer than the database; `-b hex` writes two per byte
    args = ["mdb-export", "-D", DATE_FORMAT, "-T", DATE_FORMAT, "-0", NULL_SENTINEL, "-b", "hex", str(path), table]
    with tempfile.TemporaryFile() as err:
        try:
            proc = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=err, env=_env())
        except FileNotFoundError as e:
            raise ToolMissingError("mdb-export is not installed (mdbtools)") from e
        assert proc.stdout is not None
        try:
            yield from _read(io.TextIOWrapper(proc.stdout, encoding="utf-8", newline=""), declared)
        finally:
            proc.stdout.close()
            code = proc.wait(timeout=TIMEOUT_S)
        if code != 0:
            err.seek(0)
            raise ChangedShapeError(f"mdb-export exited {code}: {err.read().decode('utf-8', 'replace')[:200]}")


def _read(stream: io.TextIOBase, declared: list[str] | None) -> Iterator[tuple[list[str], list[str | None]]]:
    reader = csv.reader(stream)
    try:
        header = next(reader)
    except StopIteration:
        return
    cols = parse_header(header, declared)
    for rec in reader:
        if not rec:
            continue
        if len(rec) != len(cols):
            raise ChangedShapeError(f"a row has {len(rec)} fields for {len(cols)} columns")
        yield cols, [None if v == NULL_SENTINEL else v for v in rec]


def parse_csv(text: str, declared: list[str] | None = None) -> tuple[list[str], list[list[str | None]]]:
    """The whole of `mdb-export` output, for tests on recorded text."""
    allow_field_size(len(text))
    cols: list[str] = []
    out: list[list[str | None]] = []
    for cols, values in _read(io.StringIO(text, newline=""), declared):  # noqa: B007
        out.append(values)
    if not cols:
        reader = csv.reader(io.StringIO(text, newline=""))
        header: list[str] = next(reader, list[str]())
        cols = parse_header(header, declared)
    return cols, out
