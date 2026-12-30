"""What each stored column holds, measured: the evidence of every question.

The `profile` producer: one row a column, and one row for each value of it that may be shown. No row of data leaves a
table, and a column that a reader added has none: what it holds is known. A value has a row when the column holds codes,
when the publisher declares it, or when it is common in its column. Of a column that names people no value is kept,
whatever it holds. The rest is described by its shapes (`9a9`, `Aa-999`), its range, and the commonest words of long
text.
"""

from __future__ import annotations

import json
import re
import unicodedata
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import astuple, dataclass, field
from pathlib import Path
from typing import Any, cast

import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

from minetl.connectors.ports import FIELD_ALIAS, FIELD_CODES, FIELD_DESCRIPTION
from minetl.contracts import Origin, input_hash
from minetl.contracts.keys import params_hash
from minetl.contracts.metadata import META_CONTENT
from minetl.core.arrow import is_added
from minetl.engine.app import Step
from minetl.producers.spec import Output, ProducerSpec
from minetl.unify.settings import Settings

FACET = "profile"
PROFILE = ProducerSpec(
    id="profile", version=3, outputs=(Output(FACET, id=("profile_id",), origin=Origin.DERIVED),)
)  # fmt: skip
SCHEMA = pa.schema(
    [
        ("profile_id", pa.string()),  # `<source>:<table>.<column>`, and `=<value>` for a value's row
        ("table", pa.string()),
        ("column", pa.string()),
        ("value", pa.string()),  # null on the column's own row
        ("label", pa.string()),  # what the publisher declares that the value means
        ("count", pa.int64()),  # the rows that hold the value; on the column's row, the rows that are filled
        ("position", pa.int32()),  # of the column in its table
        ("rows", pa.int64()),
        ("distinct", pa.int64()),  # null: more than were counted
        ("type", pa.string()),
        ("alias", pa.string()),
        ("description", pa.string()),
        ("unit", pa.string()),
        ("low", pa.string()),
        ("high", pa.string()),
        ("shapes", pa.list_(pa.string())),
        ("words", pa.list_(pa.string())),
        ("separator", pa.string()),  # the cell is a list, and the values are its items
        ("is_coded", pa.bool_()),
        ("names_people", pa.bool_()),
    ]
)
COUNTED = 50_000  # distinct values counted of a column; the memory of a profile is held by it
FEW = 30  # a number with no more distinct values than this, which repeat, may be a code
LONG = 40  # characters: text longer than this on average is described by its words
SEPARATORS = (";", "|", ",", "/")
SHAPES, WORDS, WORD_ROWS = 5, 30, 5  # how many are kept; the rows that a word has to be in
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
_PHONE = re.compile(r"(?<![\w.])\+?\(?\d[\d ()-]{7,}\d(?![\w.])")
_NUMBER = re.compile(r"[+-]?\d+(?:[.,]\d+)?")
_WORD = re.compile(r"\b[^\W\d_]{3,}\b")


@dataclass(frozen=True)
class Stated:
    """What a publisher says about one of its columns."""

    alias: str | None = None
    description: str | None = None
    unit: str | None = None
    codes: Mapping[str, str] = field(default_factory=lambda: {})  # value -> label


def fold(text: str) -> str:
    """Lower case, without accents."""
    return "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c)).lower()


def _tokens(text: str) -> set[str]:
    return set(re.findall(r"[^\W\d_]+", fold(re.sub(r"([a-z])([A-Z])", r"\1 \2", text)).replace("_", " ")))


def names_people(column: str, stated: Stated, people: Iterable[str]) -> bool:
    """Whether a word of the column's name or alias is one that says whose name it holds."""
    words = _tokens(column) | _tokens(stated.alias or "")
    words |= {
        w.removesuffix(end) + one
        for w in words
        for end, one in (("s", ""), ("es", ""), ("ies", "y"))
        if w.endswith(end)
    }
    return bool({fold(p) for p in people} & words)


def stated(field: pa.Field) -> Stated:
    """What a stored table carries of what its publisher says of a column."""
    said = {k.decode(): v.decode() for k, v in (field.metadata or {}).items()}
    codes = cast("list[dict[str, Any]]", json.loads(said.get(FIELD_CODES) or "[]"))
    return Stated(
        alias=said.get(FIELD_ALIAS) or None,
        description=said.get(FIELD_DESCRIPTION) or None,
        codes={str(c["code"]): str(c["name"]) for c in codes},
    )


def shape(value: str) -> str:
    """`Shaft No 12` as `Aa Aa 99`: letters by case, their runs cut to one, digits as they stand."""
    text = "".join("9" if c.isdigit() else "A" if c.isupper() else "a" if c.isalpha() else c for c in value[:40])
    return re.sub(r"9{9,}", "9…", re.sub(r"A+", "A", re.sub(r"a+", "a", text)))


@dataclass
class _Counts:
    filled: int = 0
    held: Counter[str] = field(default_factory=lambda: Counter[str]())
    is_whole: bool = True  # whether every distinct value is in `held`

    def add(self, values: pa.Array | pa.ChunkedArray) -> None:
        for item in cast("list[dict[str, Any]]", pc.value_counts(values).to_pylist()):
            value, n = item["values"], int(item["counts"])
            text = value if isinstance(value, str) else str(value)
            if value is None or not text.strip():
                continue
            self.filled += n
            if text in self.held or len(self.held) < COUNTED:
                self.held[text] += n
            else:
                self.is_whole = False


def _counted(paths: Sequence[Path], column: str, kind: pa.DataType) -> _Counts:
    """The values of one column, a row group at a time."""
    counts = _Counts()
    for path in paths:
        with pq.ParquetFile(path) as file:
            if column not in file.schema_arrow.names:
                continue
            for batch in file.iter_batches(columns=[column], batch_size=65_536):
                array = batch.column(batch.schema.get_field_index(column))
                if pa.types.is_nested(kind) or pa.types.is_binary(kind) or pa.types.is_large_binary(kind):
                    counts.filled += len(array) - array.null_count
                    counts.is_whole = False
                else:
                    counts.add(array)
    return counts


def _separator(held: Counter[str], most: int) -> tuple[str, Counter[str]] | None:
    """The mark that cuts the cells of a column into a much shorter list of items."""
    rows = sum(held.values())
    for mark in SEPARATORS:
        if sum(n for v, n in held.items() if mark in v) * 5 < rows:
            continue
        items: Counter[str] = Counter()
        for value, n in held.items():
            for item in {i.strip() for i in value.split(mark)} - {""}:
                items[item] += n
        if len(items) <= most and len(items) * 2 <= len(held):
            return mark, items
    return None


def _range(held: Counter[str], kind: pa.DataType) -> tuple[str | None, str | None]:
    """The least and greatest value of numbers and times, and of text when nearly all of it is numbers."""
    if not held:
        return None, None
    if pa.types.is_temporal(kind):
        return min(held), max(held)
    if pa.types.is_boolean(kind):
        return None, None
    numbers = {v: float(v.replace(",", ".")) for v in held if _NUMBER.fullmatch(v.strip())}
    if pa.types.is_floating(kind):
        numbers = {v: float(v) for v in held if v not in ("nan", "inf", "-inf")}
    if not numbers or sum(held[v] for v in numbers) < 0.95 * sum(held.values()):
        return None, None
    return min(numbers, key=lambda v: numbers[v]), max(numbers, key=lambda v: numbers[v])


def _words(held: Counter[str]) -> list[str]:
    """The commonest words of long text. A word with a capital is left out: it may be a name."""
    if sum(len(v) * n for v, n in held.items()) < LONG * sum(held.values()):
        return []
    found: Counter[str] = Counter()
    for value, n in held.items():
        for word in {w for w in _WORD.findall(_EMAIL.sub(" ", value)) if w.islower()}:
            found[word] += n
    return [w for w, n in found.most_common(WORDS) if n >= WORD_ROWS]


def _column(
    source: str,
    table: str,
    at: int,
    column: pa.Field,
    paths: Sequence[Path],
    rows: int,
    asked: Settings,
) -> list[dict[str, Any]]:
    limits, name, said = asked.profile, column.name, stated(column)
    counts = _counted(paths, name, column.type)
    held, private = counts.held, names_people(name, said, asked.people)
    is_text = pa.types.is_string(column.type) or pa.types.is_large_string(column.type)
    low, high = _range(held, column.type)
    separator, items = None, held
    if is_text and not private and not low and (cut := _separator(held, limits.coded_at_most)):
        separator, items = cut
    is_number = low is not None or pa.types.is_integer(column.type)
    most = FEW if is_number else limits.coded_at_most
    is_coded = bool(
        not private
        and counts.is_whole
        and not (pa.types.is_floating(column.type) or pa.types.is_temporal(column.type))
        and 0 < len(items) <= most
        and (len(items) <= FEW or sum(items.values()) >= 2 * len(items))
        and max(map(len, items)) <= limits.value_length
        and sum(items.values()) > len(items)
    )
    may_show = {
        v: n
        for v, n in items.items()
        if len(v) <= limits.value_length and not _EMAIL.search(v) and not (is_text and _PHONE.search(v))
    }
    if is_coded:
        shown = may_show
    else:
        shown = {v: n for v, n in Counter(may_show).most_common(limits.commonest) if n >= limits.repeats}
    shown = {} if private else {**dict.fromkeys(said.codes, 0), **shown}
    shapes: Counter[str] = Counter()
    if is_text and not private and not is_coded:
        for value, n in held.items():
            if len(value) <= LONG:
                shapes[shape(value)] += n
    own = {
        "profile_id": f"{source}:{table}.{name}",
        "table": table,
        "column": name,
        "count": counts.filled,
        "position": at,
        "rows": rows,
        "distinct": len(held) if counts.is_whole else None,
        "type": str(column.type),
        "alias": said.alias,
        "description": said.description,
        "unit": said.unit,
        "low": None if private else low,
        "high": None if private else high,
        "shapes": [s for s, _ in shapes.most_common(SHAPES)],
        "words": _words(held) if is_text and not private else [],
        "separator": separator,
        "is_coded": is_coded,
        "names_people": private,
    }
    values = [
        {
            "profile_id": f"{source}:{table}.{name}={v}",
            "table": table,
            "column": name,
            "position": at,
            "value": v,
            "label": said.codes.get(v),
            "count": n,
        }
        for v, n in sorted(shown.items(), key=lambda i: (-i[1], i[0]))
    ]
    return [own, *values]


def profile_table(source: str, table: str, paths: Sequence[Path], asked: Settings) -> pa.Table:
    """The profile of one stored table, a column at a time."""
    schema = pa.unify_schemas([pq.read_schema(p) for p in paths], promote_options="permissive")
    rows = sum(pq.read_metadata(p).num_rows for p in paths)
    out: list[dict[str, Any]] = []
    for at, column in enumerate(schema):
        if not is_added(column):
            out += _column(source, table, at, column, paths, rows, asked)
    return pa.Table.from_pylist(out, schema=SCHEMA)


def profile_step(
    source: str, table: str, part: int, paths: Sequence[Path], asked: Settings, licence: str | None
) -> Step:
    """The step of one stored table. Its input is the table's content and what the publisher says of its columns, which
    is no part of the hash of the content."""
    footers = [pq.read_schema(p) for p in paths]
    said = [[f.name, is_added(f), *map(str, astuple(stated(f)))] for schema in footers for f in schema]
    contents = {f"{n:05d}": (f.metadata or {})[META_CONTENT.encode()].decode() for n, f in enumerate(footers)}

    async def load() -> None:
        return None

    return Step(
        PROFILE,
        source,
        input_hash(
            {**contents, "stated": params_hash(said)},
            {"table": table, "profile": asked.profile.model_dump(), "people": sorted(asked.people)},
        ),
        load,
        lambda _: {FACET: profile_table(source, table, paths, asked)},
        source=source,
        licence=licence,
        part=part,
    )
