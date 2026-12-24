"""Whether the rows of a table are what a record of ours has to be: each by the record's JSON Schema, and the table as a
whole by the rules a schema cannot say. A source whose entry names the record (`row_schema`) is held to it when it is
decoded, and the commands that read such a list hold it to the same."""

from __future__ import annotations

import json
from collections import Counter
from collections.abc import Callable, Iterator, Mapping, Sequence
from typing import Any, cast

import jsonschema

from minetl.contracts.errors import ContractError
from minetl.contracts.names import check_name, check_source_id
from minetl.contracts.records import ERRATUM, SCHEMA_FOLDER
from minetl.contracts.types import ErratumOp

Rows = Sequence[Mapping[str, Any]]
Names = Mapping[str, Callable[[str], str]]
MALFORMED = "is not in the form it has to have"


def _of_row(row: Mapping[str, Any], schema: jsonschema.Draft202012Validator, names: Names) -> Iterator[tuple[str, str]]:
    """What is wrong with a row: each column and why. The validator's own messages are not used: they hold the
    value. A name is also held to the check that a path is made with, which a schema's pattern can fall short of."""
    wrong: set[str] = set()
    for error in cast("Iterator[Any]", schema.iter_errors(row)):  # pyright: ignore[reportUnknownMemberType]
        if error.validator == "required":
            yield from ((c, "is missing") for c in error.validator_value if c not in row)
            continue
        column = str(error.path[0])
        wrong.add(column)
        if error.validator == "enum":
            yield column, f"is not one of {', '.join(error.validator_value)}"
        elif error.validator == "maxLength" and error.validator_value == 0:
            yield column, "has to be blank here"
        else:
            yield column, MALFORMED
    for column, check in names.items():
        try:
            if column in row and column not in wrong:
                check(row[column])
        except ContractError:
            yield column, MALFORMED


def _pair(e: Mapping[str, Any]) -> tuple[str, frozenset[str]]:
    return e["column"], frozenset((f"{e['source']}:{e['key']}", e["value"]))


def _of_errata(rows: Rows) -> list[str]:
    """No id is repeated, and no pair is both linked and unlinked."""
    out = [f"{i}: id is repeated" for i, n in Counter(e["id"] for e in rows).items() if n > 1]
    unlinked = {_pair(e): e["id"] for e in rows if e["op"] == ErratumOp.UNLINK}
    return out + [
        f"{e['id']}: value is the pair that {unlinked[_pair(e)]} unlinks"
        for e in rows
        if e["op"] == ErratumOp.LINK and _pair(e) in unlinked
    ]


AS_A_WHOLE: Mapping[str, Callable[[Rows], list[str]]] = {ERRATUM: _of_errata}  # record -> what holds over its rows


NAMES: Mapping[str, Names] = {ERRATUM: {"source": check_source_id, "table": check_name}}  # its columns of names


def row_faults(record: str, columns: Sequence[str], rows: Rows) -> list[str]:
    """Every fault of a table that is to hold a record: the row's id, or its place when the id is at fault,
    and the column. An empty cell is a property left out. The rules over all rows are looked at once each row is good."""
    path = SCHEMA_FOLDER / f"{check_name(record, 'record')}.json"
    if not path.is_file():
        raise ContractError(f"no record {record!r} has a schema")
    said = json.loads(path.read_text())
    if set(columns) != set(said["properties"]):
        return [f"the header has to be {','.join(said['properties'])}"]
    schema = jsonschema.Draft202012Validator(said, format_checker=jsonschema.Draft202012Validator.FORMAT_CHECKER)
    given = [{c: v for c, v in row.items() if v is not None} for row in rows]
    out: list[str] = []
    for n, row in enumerate(given, 1):
        wrong = list(_of_row(row, schema, NAMES.get(record, {})))
        name = f"row {n}" if "id" in {column for column, _ in wrong} else row["id"]
        out += [f"{name}: {column} {why}" for column, why in wrong]
    return out or AS_A_WHOLE.get(record, lambda _: [])(given)
