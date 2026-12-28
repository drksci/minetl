"""The `table` question, whole: its schema, its instructions and its check. The form of a table's mapping is being
settled (design sections 4 and 16), so everything that depends on it is in this file, and the question is held
(`opening.HELD`) until it is."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import cast

import duckdb

from minetl.unify.names import Aside, ColumnPart, FoundBy
from minetl.unify.parts import (
    MAYBE,
    RESTS_ON,
    SURE,
    TEXT,
    Json,
    Question,
    each_once,
    list_of,
    object_of,
    one_of,
    or_null,
    repeated,
    rests,
)

_TERM_OF, _COLUMN_OF = "term:", "column:"

SCHEMA: Json = object_of(
    table=object_of(
        record=TEXT,
        key=list_of(TEXT),
        key_space=MAYBE,
        lang=MAYBE,
        country=MAYBE,
        point_is=MAYBE,
        constants=list_of(object_of(property=TEXT, value=TEXT)),
        shape=MAYBE,
        why=TEXT,
        confidence=SURE,
    ),
    columns=list_of(
        object_of(
            column=TEXT,
            **{"is": list_of(TEXT)},
            of=MAYBE,
            part=or_null(one_of(ColumnPart)),
            **{"with": MAYBE},
            names=MAYBE,
            to=or_null(object_of(kind=TEXT, key_space=TEXT)),
            by=or_null(one_of(FoundBy)),
            unit=MAYBE,
            nothing=list_of(TEXT),
            split=MAYBE,
            aside=or_null(one_of(Aside)),
            why=TEXT,
            rests_on=RESTS_ON,
            confidence=SURE,
        )
    ),
)

INSTRUCTIONS = """Say how one table is read. The evidence has its columns, and the property that each was found
to mean.

`table`: `record` is the kind of thing a row speaks of. `key` holds the columns that identify it, and `key_space` names
the publisher's numbering, so that two tables of one register share it. `lang` is the language of the text (ISO 639-1),
`country` where its points lie (ISO 3166-1), `point_is` what a position stands for. `constants` are properties with one
value for the whole table. Use null where the evidence does not say.

`shape` is null when the rows are already one fact each. Only if one cell holds several facts, or several rows hold one,
write one DuckDB SELECT over the table, by its name in the evidence, whose rows are one fact each. It may unpivot,
split,
join and cast. It names no property. With a shape, `columns` describes the columns that the query gives, and the stored
columns that it does not read.

`columns`: one entry a column, by its name. `is` holds the properties it means, the usual one last where several can
apply to different records; it is empty when another fact says what the column is:
- `of`: what the value is about: `term:<list>.<CODE>` or `column:<name>` (a count of shafts).
- `part` and `with`: it is a part of the value of the column in `with`, or of the property in `is`.
- `names`: its value names the property that the column named here holds.
- `to`: its value is a key of another record: the kind and the key space.
- `by`: a term is written as the publisher's `code` or as its `label`.
- `unit`: the UCUM unit of its numbers. `nothing`: the values that mean that there is none. `split`: the mark between
  the items of a list in one cell.
- `aside`: why it says nothing, in one of the words of the schema.
A column of the key needs no `is`."""


def _outputs(shape: str, table: str, columns: Iterable[str]) -> list[str]:
    """The columns that a shape query gives. DuckDB binds it to the table with no rows and nothing else in reach; it is
    not run."""
    if len(duckdb.extract_statements(shape)) != 1:
        raise ValueError("not one statement")
    with duckdb.connect(config={"enable_external_access": "false", "lock_configuration": "true"}) as con:
        names = ", ".join('"' + c.replace('"', '""') + '" VARCHAR' for c in columns)
        con.execute(f'CREATE TABLE "{table}" ({names})')  # the names are the table's own, quoted
        if duckdb.extract_statements(shape)[0].type != duckdb.StatementType.SELECT:
            raise ValueError("not a SELECT")
        return [str(row[0]) for row in con.execute(f"DESCRIBE {shape}").fetchall()]


def check(question: Question, answer: Json) -> list[str]:
    lists, evidence = question.shown["lists"], question.shown["evidence"]
    stored, table, rows = cast("Json", evidence["columns"]), answer["table"], answer["columns"]
    out: list[str] = []
    names, said = set(stored), [str(r["column"]) for r in rows]
    if shape := table["shape"]:
        try:
            given = _outputs(shape, evidence["table"], stored)
        except (duckdb.Error, ValueError) as exc:
            return [f"the shape query does not run: {str(exc).splitlines()[0][:200]}"]
        unread = {c for c in stored if c not in given and c.lower() not in shape.lower()}
        out += [f"{c}: neither read by the query nor answered" for c in sorted(unread - set(said))]
        out += [f"{c}: given by the query and not answered" for c in given if c not in said]
        names |= set(given)
    else:
        out += each_once(said, stored)
    out += [f"{r}: answered twice" for r in repeated(said) if shape]
    out += [f"{c}: is no column of the table" for c in {*said, *table["key"]} - names]
    if table["record"] not in lists["kinds"]:
        out.append(f"{table['record']}: is not a kind")
    properties = cast("Json", lists["properties"])
    out += [f"{c['property']}: is not listed" for c in table["constants"] if c["property"] not in properties]
    for row in rows:
        at = row["column"]
        out += [f"{at}: {p} is not listed" for p in row["is"] if p not in properties]
        facts = (row["is"], row["part"], row["names"], row["to"], row["aside"])
        if not any(facts) and at not in table["key"]:
            out.append(f"{at}: nothing says what it is")
        if row["aside"] and any(facts[:-1]):
            out.append(f"{at}: set aside, and yet it means something")
        for other in (row["with"], row["names"]):
            if other is not None and other not in names:
                out.append(f"{at}: {other} is no column of the table")
        out += _of(at, row["of"], names, lists["terms"])
        if row["to"] and row["to"]["kind"] not in lists["kinds"]:
            out.append(f"{at}: {row['to']['kind']} is not a kind")
        if at in stored:
            out += rests(row, stored[at])
    return out


def _of(at: str, of: str | None, columns: Iterable[str], terms: Mapping[str, Mapping[str, str]]) -> list[str]:
    if of is None or (of.startswith(_COLUMN_OF) and of.removeprefix(_COLUMN_OF) in columns):
        return []
    listed, _, code = of.removeprefix(_TERM_OF).rpartition(".")
    if of.startswith(_TERM_OF) and code in terms.get(listed, {}):
        return []
    return [f"{at}: `of` is neither a column of the table nor a listed term"]
