"""The rows of `change`, and the vocabulary that the file and the applied rows give (design sections 3 and 5).

A row that adds says what it adds in LinkML's own shape. `subject` is the path to the element in the vocabulary file and
`after` is its definition there, as JSON:

| `subject` | `after` is |
|---|---|
| `classes.<kind>.attributes.<name>` | a property |
| `enums.<list>.permissible_values.<code>` | a term of a list that is there |
| `enums.<list>` | a list with its terms |

An addition is laid over the file as an include is: it adds, and a name that is already there is refused. The rows of
one run go live in one commit, so they are laid together and may name one another in any order. A `map` row is a mapping
and no part of the vocabulary. A change that an applied `undo` reverses is left out.
"""

from __future__ import annotations

import json
from collections import Counter
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from itertools import groupby
from pathlib import Path
from typing import Annotated, Any, cast

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq
from pydantic import AfterValidator, BaseModel, ConfigDict, Field, ValidationError

from minetl.contracts.errors import ContractError
from minetl.contracts.names import check_name
from minetl.contracts.types import ChangeOperation, ChangeState, MappingOrigin
from minetl.core.arrow import parquet_bytes
from minetl.unify.model import Ontology, read_whole

# LinkML's names of the parts of a schema
_CLASSES = "classes"
_ATTRIBUTES = "attributes"
_ENUMS = "enums"
_VALUES = "permissible_values"


def _timed(text: str) -> str:
    if datetime.fromisoformat(text).tzinfo is None:
        raise ValueError("a time without its zone")
    return text


_Text = Annotated[str, Field(min_length=1)]


class Change(BaseModel):
    """A row of `change`, without the common columns, which are the engine's to stamp."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    id: _Text
    at: Annotated[str, AfterValidator(_timed)]  # ISO 8601
    run: _Text
    commit: _Text | None = None
    operation: ChangeOperation
    subject: _Text
    before: _Text | None = None
    after: _Text | None = None
    reason: _Text
    evidence: _Text
    trial: _Text | None = None
    origin: MappingOrigin
    author: _Text
    profile: _Text | None = None
    state: ChangeState
    reverses: _Text | None = None


CHANGE_SCHEMA = pa.schema([(name, pa.string()) for name in Change.model_fields])


@dataclass(frozen=True)
class Refused:
    """An applied row that the vocabulary cannot hold, and why."""

    id: str
    reason: str


@dataclass(frozen=True)
class Laid:
    ontology: Ontology
    refused: tuple[Refused, ...]  # in the order of the rows


def property_subject(kind: str, name: str) -> str:
    return f"{_CLASSES}.{kind}.{_ATTRIBUTES}.{name}"


def term_subject(listed: str, code: str) -> str:
    return f"{_ENUMS}.{listed}.{_VALUES}.{code}"


def list_subject(listed: str) -> str:
    return f"{_ENUMS}.{listed}"


def in_order(changes: Iterable[Change]) -> list[Change]:
    """The rows run by run, a run by the time of its first row, and within a run by time and id. An id given twice is
    refused."""
    rows = list(changes)
    if twice := sorted(i for i, n in Counter(c.id for c in rows).items() if n > 1):
        raise ContractError(f"changes given twice: {', '.join(twice)}")
    began: dict[str, datetime] = {}
    for row in rows:
        at = datetime.fromisoformat(row.at)
        began[row.run] = min(at, began.get(row.run, at))
    return sorted(rows, key=lambda c: (began[c.run], c.run, datetime.fromisoformat(c.at), c.id))


def table_of(changes: Iterable[Change]) -> pa.Table:
    """The rows as a table, in their order."""
    return pa.Table.from_pylist([c.model_dump(mode="json") for c in in_order(changes)], schema=CHANGE_SCHEMA)


def write(changes: Iterable[Change], path: Path) -> None:
    """All the rows, in one file: the same rows give the same bytes."""
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(f"{path.name}.part")
    part.write_bytes(parquet_bytes(table_of(changes), {}))
    part.replace(path)


def read(path: Path) -> tuple[Change, ...]:
    """The rows of a file that `write` or the engine wrote, in their order; the common columns are not read."""
    rows = pq.ParquetFile(path).read(columns=CHANGE_SCHEMA.names).to_pylist()
    return tuple(in_order(Change.model_validate(row) for row in rows))


def lay(file: Path, changes: Iterable[Change]) -> Laid:
    """The vocabulary of `file` with the applied rows laid over it in their order. It passes the load checks of the
    file: a row that would make it fail is refused, and the vocabulary stands as it was before that row. A file that
    fails them by itself raises, as `model.load` does."""
    # ordered again without the other rows, so that none of them moves a run
    applied = in_order(c for c in in_order(changes) if c.state is ChangeState.APPLIED)
    undone = {c.reverses for c in applied if c.operation is ChangeOperation.UNDO}
    vocabulary = [c for c in applied if c.operation not in _NO_PART and c.id not in undone]
    whole: Mapping[str, Any] = read_whole(file)
    ontology = Ontology.model_validate(whole)
    refused: list[Refused] = []
    for _, of_run in groupby(vocabulary, key=lambda c: c.run):
        run = list(of_run)
        try:  # all at once, which is one check for a run
            whole, ontology = _checked(whole, run)
        except _FAULTS:
            held, faults = _landing(whole, run)
            refused += (Refused(c.id, faults[c.id]) for c in run if c.id in faults)
            if held:  # in the order of the rows, so that a column's place does not hang on when its row landed
                whole, ontology = _checked(whole, [c for c in run if c.id in held])
    return Laid(ontology, tuple(refused))


def _checked(whole: Mapping[str, Any], rows: Iterable[Change]) -> tuple[Mapping[str, Any], Ontology]:
    """`whole` with `rows` over it, and the vocabulary that is, if it passes the load checks."""
    for row in rows:
        whole = _over(whole, row)
    return whole, Ontology.model_validate(whole)


def _landing(whole: Mapping[str, Any], run: Sequence[Change]) -> tuple[set[str], dict[str, str]]:
    """The rows of a run that can be laid, and why each other cannot. They are laid one by one until none of the rest
    lands, for a row may name one that comes after it."""
    held: set[str] = set()
    faults: dict[str, str] = {}
    landed = True
    while landed:
        landed = False
        for row in run:
            if row.id in held:
                continue
            try:
                whole, _ = _checked(whole, [row])
            except _FAULTS as error:
                faults[row.id] = _why(error)
            else:
                faults.pop(row.id, None)
                held.add(row.id)
                landed = True
    return held, faults


def _one_of_each(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    if twice := sorted(k for k, n in Counter(k for k, _ in pairs).items() if n > 1):
        raise ValueError(f"given twice: {', '.join(twice)}")
    return dict(pairs)


def _definition(row: Change) -> dict[str, Any]:
    said = json.loads(row.after or "null", object_pairs_hook=_one_of_each)
    if not isinstance(said, dict):
        raise ValueError("`after` is no definition")
    return cast("dict[str, Any]", said)


def _with(holder: Mapping[str, Any], name: str, said: Any, subject: str) -> dict[str, Any]:
    """`holder` with `name` added; what was handed in is not touched."""
    if name in holder:
        raise ValueError(f"{subject}: is there already")
    return {**holder, name: said}


def _added(whole: Mapping[str, Any], row: Change) -> dict[str, Any]:
    match row.subject.split(".", 3):  # a term's code may hold a point
        case [section, kind, part, name] if (section, part) == (_CLASSES, _ATTRIBUTES):
            if kind not in whole.get(_CLASSES, {}):
                raise ValueError(f"{row.subject}: no kind `{kind}`")
            holder = whole[_CLASSES][kind]
            attributes = _with(holder.get(_ATTRIBUTES, {}), check_name(name, "property"), _definition(row), row.subject)
            return {**whole, _CLASSES: {**whole[_CLASSES], kind: {**holder, _ATTRIBUTES: attributes}}}
        case [section, listed, part, code] if (section, part) == (_ENUMS, _VALUES) and code:
            if listed not in whole.get(_ENUMS, {}):
                raise ValueError(f"{row.subject}: no list `{listed}`")
            holder = whole[_ENUMS][listed]
            terms = _with(holder.get(_VALUES, {}), code, _definition(row), row.subject)
            return {**whole, _ENUMS: {**whole[_ENUMS], listed: {**holder, _VALUES: terms}}}
        case [section, listed] if section == _ENUMS:
            lists = _with(whole.get(_ENUMS, {}), check_name(listed, "list"), _definition(row), row.subject)
            return {**whole, _ENUMS: lists}
        case _:
            raise ValueError(f"{row.subject}: names no property, term or list")


# How each operation is laid over the vocabulary. One that is not here is refused: it takes its own task.
_LAID: Mapping[ChangeOperation, Callable[[Mapping[str, Any], Change], dict[str, Any]]] = {ChangeOperation.ADD: _added}
# a mapping is read by the mapping's loader, and an undo is the absence of what it reverses
_NO_PART = frozenset({ChangeOperation.MAP, ChangeOperation.UNDO})
_FAULTS = (ValueError, duckdb.Error, RecursionError)


def _over(whole: Mapping[str, Any], row: Change) -> dict[str, Any]:
    if (how := _LAID.get(row.operation)) is None:
        raise ValueError(f"`{row.operation}` cannot be laid over the vocabulary yet")
    return how(whole, row)


def _why(error: BaseException) -> str:
    if not isinstance(error, ValidationError):
        return str(error)
    found: Sequence[Any] = error.errors(include_url=False, include_input=False)
    return "; ".join(f"{'.'.join(map(str, e['loc']))}: {e['msg']}" if e["loc"] else str(e["msg"]) for e in found)
