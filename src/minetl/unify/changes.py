"""The rows of `change`, and the vocabulary that the file and the applied rows give (design sections 3 and 5).

A row that adds says what it adds in LinkML's own shape. `subject` is the path to the element in the vocabulary file and
`after` is its definition there, as JSON:

| `subject` | `after` is |
|---|---|
| `classes.<kind>.attributes.<name>` | a property |
| `enums.<list>.permissible_values.<code>` | a term of a list that is there |
| `enums.<list>` | a list with its terms |

An addition is laid over the file as an include is: it adds, and a name that is already there is refused. The rows of
one run go live in one commit, so they are laid together, lists first, and may name one another in any order. A `map`
row is a mapping and no part of the vocabulary. A change that an applied `undo` reverses is left out; an undo is never
undone.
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

import pyarrow as pa
import pyarrow.parquet as pq
from pydantic import AfterValidator, BaseModel, ConfigDict, Field, ValidationError

from minetl.contracts.errors import ContractError
from minetl.contracts.names import check_name
from minetl.contracts.types import ChangeOperation, ChangeState, MappingOrigin
from minetl.core.arrow import parquet_bytes
from minetl.unify.model import ColumnRole, Ontology, read_whole

# LinkML's names of the parts of a schema
_CLASSES = "classes"
_ATTRIBUTES = "attributes"
_ENUMS = "enums"
_VALUES = "permissible_values"
# what a property's further columns add to its name
_BESIDE = (
    f"_{ColumnRole.QUALIFIER}",
    f"_{ColumnRole.UNIT}",
    f"_{ColumnRole.ACCURACY}_m",
    f"_{ColumnRole.MISSING}",
)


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
    file: a row that would make it fail is refused, whatever it holds, and the vocabulary stands as it was without that
    row. A file that fails them by itself raises, as `model.load` does, and so does an id given twice."""
    rows = in_order(changes)
    # ordered again without the other rows, so that none of them moves a run
    applied = in_order(c for c in rows if c.state is ChangeState.APPLIED)
    by_id = {c.id: c for c in rows}
    faults = {c.id: why for c in applied if (why := _wrong_reverse(c, by_id))}
    sound = [c for c in applied if c.id not in faults]
    undone = {c.reverses for c in sound if c.operation is ChangeOperation.UNDO}
    vocabulary = [c for c in sound if c.operation not in _NO_PART and c.id not in undone]
    whole: Mapping[str, Any] = read_whole(file)
    ontology = Ontology.model_validate(whole)
    for _, of_run in groupby(vocabulary, key=lambda c: c.run):
        run = sorted(of_run, key=lambda c: not _is_list(c))  # a term needs its list; the order is otherwise kept
        try:  # all at once, which is one check for a run
            whole, ontology = _checked(whole, run)
        except Exception:  # whatever a row holds, it is refused and the build goes on
            held, found = _landing(whole, run)
            faults |= found
            if held:  # in the order of the rows, so that a column's place does not hang on when its row landed
                whole, ontology = _checked(whole, [c for c in run if c.id in held])
    return Laid(ontology, tuple(Refused(c.id, faults[c.id]) for c in applied if c.id in faults))


def _wrong_reverse(row: Change, by_id: Mapping[str, Change]) -> str | None:
    """Why a row may not say what it says of `reverses`."""
    if row.operation is not ChangeOperation.UNDO:
        return None if row.reverses is None else "only an undo reverses a change"
    if row.reverses is None:
        return "an undo that reverses nothing"
    if (target := by_id.get(row.reverses)) is None:
        return f"reverses no change `{row.reverses}`"
    if target.operation is ChangeOperation.UNDO:
        return f"`{row.reverses}` is itself an undo, which is never undone"
    return None


def _is_list(row: Change) -> bool:
    parts = row.subject.split(".", 3)
    return len(parts) == 2 and parts[0] == _ENUMS


def _checked(whole: Mapping[str, Any], rows: Iterable[Change]) -> tuple[Mapping[str, Any], Ontology]:
    """`whole` with `rows` over it, and the vocabulary that is, if it passes the load checks."""
    for row in rows:
        whole = _over(whole, row)
    return whole, Ontology.model_validate(whole)


def _rivals(run: Sequence[Change]) -> set[str]:
    """The rows of a run of which only one of two can stand: those that name one element, or one column."""
    said = Counter(c.subject for c in run)
    names = {s for s, n in said.items() if n > 1}
    for subject in said:
        for suffix in _BESIDE:
            if subject.endswith(suffix) and (stem := subject.removesuffix(suffix)) in said:
                names |= {subject, stem}
    return {c.id for c in run if c.subject in names}


def _landing(whole: Mapping[str, Any], run: Sequence[Change]) -> tuple[set[str], dict[str, str]]:
    """The rows of a run that can be laid, and why each other cannot: what laying them one by one, until none of the
    rest lands, would give. A part of the run that fails is halved until its bad rows stand alone; rivals are laid
    one by one, so that the first of them wins."""
    held: set[str] = set()
    faults: dict[str, str] = {}
    again = False  # a row landed after one failed, which may have named it
    alone = _rivals(run)

    def place(rows: Sequence[Change]) -> None:
        nonlocal whole, again
        try:
            whole, _ = _checked(whole, rows)
        except Exception as error:
            if len(rows) == 1:
                faults[rows[0].id] = _why(error)
            else:
                place(rows[: len(rows) // 2])
                place(rows[len(rows) // 2 :])
        else:
            held.update(c.id for c in rows)
            again = again or bool(faults)

    todo: list[Change] = list(run)
    while todo:
        faults.clear()
        again = False
        for _, part in groupby(todo, key=lambda c: c.id if c.id in alone else None):
            place(list(part))
        todo = [c for c in todo if c.id in faults]
        if not again:
            break
    return held, faults


def _one_of_each(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    if twice := sorted(k for k, n in Counter(k for k, _ in pairs).items() if n > 1):
        raise ValueError(f"given twice: {', '.join(twice)}")
    return dict(pairs)


def _definition(row: Change) -> dict[str, Any]:
    said = json.loads(row.after or "null", object_pairs_hook=_one_of_each)
    if not isinstance(said, dict):
        raise ValueError("`after` is no definition")
    json.dumps(said, ensure_ascii=False).encode()  # half of a surrogate pair is no text, and no table holds it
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


def _over(whole: Mapping[str, Any], row: Change) -> dict[str, Any]:
    if (how := _LAID.get(row.operation)) is None:
        raise ValueError(f"`{row.operation}` cannot be laid over the vocabulary yet")
    return how(whole, row)


def _why(error: BaseException) -> str:
    if not isinstance(error, ValidationError):
        return str(error)
    found: Sequence[Any] = error.errors(include_url=False, include_input=False)
    return "; ".join(f"{'.'.join(map(str, e['loc']))}: {e['msg']}" if e["loc"] else str(e["msg"]) for e in found)
