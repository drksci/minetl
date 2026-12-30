"""Which records are one thing: the `link` rows of relation `same`, joined in one order into `member` (design
section 6, ADR 0011).

The errata's pairs are taken first, then the rest in the order (the later of the two key spaces' numbers, method,
confidence descending, distance ascending, ids), and joined by union-find, so the result does not depend on the order
of work, and a pair of older sources is settled before any pair with a newer one. A key space's number is its place in
`key_spaces`.

- A thing is of one kind: a `same` between records of two kinds is not used.
- An `unlink` is never out-ordered: nothing, a correction or a publisher's statement included, puts the two records
  it names into one thing, directly or through others. An `unlink` of `compiles` keeps that link from being made.
- A rule's pair (every method but an erratum's and a publisher's) is not used within one key space, nor when it would
  put two records of one key space into one thing, nor as the only tie between two things that each have a record of
  an earlier source. So of the records of one publisher that could join a thing, the first in the order does: the
  nearest, where the confidence is the same.
- A compiling source's record is another matter: it may number as two what a register numbers as one (a deposit and
  its zones), so each of its records may join the register's site. It joins one site only: a rule's pair never ties
  two things that each hold a record of a source that does not compile, when one of its records is compiled. Its pairs
  with the sites it did not join are kept as links of relation `compiles`, from the compiled record.

Every pair is kept: `used`, or `unused_reason`.

**A thing's id is the id of its first record**, by (keyless last, the number of the key space, key). So:

- A source that is added ends no id: its key spaces come last, and none of its rules' pairs ties two things that were
  apart. Only its publisher's own statement that one record is the same as records of two things does.
- An erratum `link` that joins two things keeps the id of the earlier first record; the other id ends.
- An `unlink` that splits a thing leaves the id with the part that holds the first record; each other part takes its
  own first record's.
- Either erratum changes what the rules' pairs after it find, so it can move further records than the two it names.
- A thing of keyless records alone takes the id of the first keyed record that joins it, as the design orders them:
  the one case where an added source changes an id.
"""

from __future__ import annotations

from array import array
from collections.abc import Mapping
from dataclasses import dataclass

import duckdb
import pyarrow as pa

from minetl.contracts.keys import UNIFY_KEYS
from minetl.contracts.states import Named
from minetl.contracts.types import UnifyTable
from minetl.core.errors import ChangedShapeError
from minetl.engine.stamp import row_hashes
from minetl.unify.link import (
    _RANK,  # pyright: ignore[reportPrivateUsage]
    LINK_SCHEMA,
    LinkRelation,
    Rows,
    UnusedReason,
)
from minetl.unify.names import LinkMethod

_STATEMENTS = (LinkMethod.ERRATUM, LinkMethod.STATED)  # what a person or a publisher said; every other is a rule's
_BATCH = 100_000
# the refusals of a rule's pair that a compiled record holds as `compiles`, once it has joined its site
_COVERS = (UnusedReason.SAME_KEY_SPACE, UnusedReason.TWO_THINGS)
# what `_Judged.outcomes` holds for a row of `join_rows`: not judged, used, or why not
_NOT_JUDGED, _USED = 0, 1
_REASONS: tuple[UnusedReason, ...] = tuple(UnusedReason)
_CODE = {reason: code for code, reason in enumerate(_REASONS, _USED + 1)}


class MemberMethod(Named):
    """How a record came to its thing, where no link brought it: it is the thing's first record."""

    KEY = "key"  # one key space, one key, one record


MEMBER_SCHEMA = pa.schema([(c, pa.string()) for c in ("id", "thing_id", "method", "link_id", "source", "licence")])


@dataclass(frozen=True)
class Members:
    """`members`: one row for each record that makes a thing (the columns of `MEMBER_SCHEMA`, by `id`). `links`: every
    row of `pairs`, judged (the columns of `LINK_SCHEMA`, in the order of their key columns)."""

    members: pa.Table
    links: pa.Table


def join(con: duckdb.DuckDBPyConnection, *, records: Rows, pairs: Rows, key_spaces: Mapping[str, str]) -> Members:
    """The things that `pairs` make of `records`.

    - `records`: as `said_links` (`record_id`, `source`, `licence`, `conditions`), and `compiles` (its block says so),
      `keyless` (its key is its row's hash), `lists` (its table lists the key space's things as the own source does).
      A record makes a thing only if its key space's own source holds it, or a table that `lists`.
    - `pairs`: the rows of `said_links` and `near_links` together, each `id` once. Only those of relation `same` are
      judged.
    - `key_spaces`: each key space and its own source, in the order in which they joined (`key_spaces.yaml`).

    Raises `ChangedShapeError` for a record of a key space that `key_spaces` does not list, and for a pair given
    twice. Only the records that a `same` pair names are held in Python: every other is a thing of its own.
    """
    con = con.cursor()
    con.register("join_records", records)
    con.register("join_pairs", pairs)
    con.register(
        "join_spaces",
        pa.table(
            {
                "space": pa.array(list(key_spaces), pa.string()),
                "own": pa.array(list(key_spaces.values()), pa.string()),
                "number": pa.array(range(len(key_spaces)), pa.int32()),
            }
        ),
    )
    con.execute("CREATE TEMP TABLE join_rows AS SELECT row_number() OVER () - 1 AS i, * FROM join_pairs")
    [(twice,)] = con.execute("SELECT count(id) - count(DISTINCT id) FROM join_rows").fetchall()
    if twice:
        raise ChangedShapeError(f"{twice} pairs are given twice")
    _number(con)
    at = con.sql("SELECT space, compiles FROM join_named ORDER BY m").to_arrow_table()
    groups = _Groups(array("i", at["space"].to_pylist()), bytearray(at["compiles"].to_pylist()))
    del at
    covered: set[frozenset[int]] = set()  # the records that an `unlink` of `compiles` names
    for first, second, relation in con.execute(f"""
        SELECT a.m, b.m, p.relation FROM join_rows p
        JOIN join_named a ON a.record_id = p.from_id
        JOIN join_named b ON b.record_id = p.to_id
        WHERE p.unused_reason = '{UnusedReason.UNLINK}' AND a.m <> b.m
    """).fetchall():
        if relation == LinkRelation.SAME:
            groups.forbid(first, second)
        elif relation == LinkRelation.COMPILES:
            covered.add(frozenset((first, second)))
    [(rows,)] = con.execute("SELECT count(*) FROM join_rows").fetchall()
    judged = _judge(con, groups, rows)
    members = _members(con, groups, judged)
    links = _links(con, groups, judged, covered)
    con.close()
    return Members(members, links)


def _number(con: duckdb.DuckDBPyConnection) -> None:
    """Makes `join_at`, the records that make things, `n` their place in the order of ids; and `join_named`, those
    of them that a used `same` pair names, `m` their place among themselves."""
    unlisted = con.execute(r"""
        SELECT DISTINCT regexp_extract(record_id, '^urn:minetl:[^:]+:(.*)/[^/]*$', 1) AS space FROM join_records
        EXCEPT SELECT space FROM join_spaces ORDER BY space LIMIT 5
    """).fetchall()
    if unlisted:
        raise ChangedShapeError(f"records of a key space with no line: {', '.join(str(s) for (s,) in unlisted)}")
    con.execute(rf"""
        CREATE TEMP TABLE join_at AS
        WITH held AS (
            SELECT r.record_id, s.number AS space, split_part(r.record_id, ':', 3) AS kind,
                   coalesce(min(r.source) FILTER (WHERE r.source = s.own), min(r.source)) AS source,
                   max({{'rank': {_RANK}, 'licence': r.licence}}).licence AS licence,
                   coalesce(bool_or(r.compiles), false) AS compiles, coalesce(bool_or(r.keyless), false) AS keyless
            FROM join_records r
            JOIN join_spaces s
              ON s.space = regexp_extract(r.record_id, '^urn:minetl:[^:]+:(.*)/[^/]*$', 1)
             AND (s.own = r.source OR coalesce(r.lists, false))
            GROUP BY ALL
        )
        SELECT row_number() OVER (
                 ORDER BY keyless, space, regexp_extract(record_id, '[^/]*$'), record_id) - 1 AS n, *
        FROM held
    """)
    con.execute(f"""
        CREATE TEMP TABLE join_named AS
        WITH named AS (
            SELECT unnest([from_id, to_id]) AS record_id FROM join_rows
            WHERE relation = '{LinkRelation.SAME}' AND used
        )
        SELECT row_number() OVER (ORDER BY n) - 1 AS m, n, record_id, space, kind, compiles
        FROM join_at SEMI JOIN named USING (record_id)
    """)


class _Groups:
    """Union-find over record numbers, with what the rules ask of a group. The root of a group is its first record.
    State is held only for what has been joined, and the smaller set goes into the larger."""

    def __init__(self, space: array[int], compiled: bytearray) -> None:
        self.space = space
        self.compiled = compiled
        self.parent = array("i", range(len(space)))
        self.earliest = array("i", space)  # of a root: the lowest number of a key space in its group
        # of a root: it holds a record of a source that does not compile
        self.listed = bytearray(not c for c in compiled)
        self.spaces: dict[int, set[int]] = {}  # of a root of two records or more
        self.never: dict[int, set[int]] = {}  # of a root: the records its group may not meet

    def find(self, n: int) -> int:
        parent = self.parent
        while parent[n] != n:
            parent[n] = n = parent[parent[n]]
        return n

    def forbid(self, a: int, b: int) -> None:
        self.never.setdefault(a, set()).add(b)
        self.never.setdefault(b, set()).add(a)

    def forbidden(self, a: int, b: int) -> bool:
        """Whether an `unlink` names a record of each of the two roots' groups."""
        of_a, of_b = self.never.get(a), self.never.get(b)
        if not of_a or not of_b:
            return False
        others, group = (of_a, b) if len(of_a) <= len(of_b) else (of_b, a)
        return any(self.find(n) == group for n in others)

    def share_a_space(self, a: int, b: int) -> bool:
        of_a, of_b = self.spaces.get(a), self.spaces.get(b)
        if of_a is None:
            return self.space[a] in of_b if of_b is not None else self.space[a] == self.space[b]
        return self.space[b] in of_a if of_b is None else not of_a.isdisjoint(of_b)

    def refusal(self, a: int, b: int, is_rule: bool) -> UnusedReason | None:
        """Joins the groups of records `a` and `b`, or says why this pair may not."""
        if a == b:
            return UnusedReason.SELF
        if is_rule and self.space[a] == self.space[b]:
            return UnusedReason.SAME_KEY_SPACE
        first, second = self.find(a), self.find(b)
        if first == second:
            return None
        if self.forbidden(first, second):
            return UnusedReason.UNLINKED
        if is_rule:
            if self.compiled[a] == self.compiled[b] and self.share_a_space(first, second):
                return UnusedReason.SAME_KEY_SPACE
            later = max(self.space[a], self.space[b])
            if self.earliest[first] < later and self.earliest[second] < later:
                return UnusedReason.TWO_THINGS
            if (self.compiled[a] or self.compiled[b]) and self.listed[first] and self.listed[second]:
                return UnusedReason.TWO_THINGS
        self._union(*sorted((first, second)))
        return None

    def _union(self, root: int, other: int) -> None:
        self.parent[other] = root
        self.earliest[root] = min(self.earliest[root], self.earliest[other])
        self.listed[root] = self.listed[root] or self.listed[other]
        ours = self.spaces.pop(root, None) or {self.space[root]}
        self.spaces[root] = _merged(ours, self.spaces.pop(other, None) or {self.space[other]})
        if never := _merged(self.never.pop(root, set()), self.never.pop(other, set())):
            self.never[root] = never


def _merged(a: set[int], b: set[int]) -> set[int]:
    """Both, in the larger of the two."""
    if len(a) < len(b):
        a, b = b, a
    a |= b
    return a


@dataclass
class _Judged:
    """What the order of pairs came to: by row of `join_rows`, and by record the first used row that names it."""

    outcomes: bytearray  # `_NOT_JUDGED`, `_USED` or a reason's `_CODE`
    via: array[int]  # by `m`: a row, or -1
    refused: list[tuple[int, int, int]]  # (row, a, b) of rules' pairs that a compiled record may hold as `compiles`


def _judge(con: duckdb.DuckDBPyConnection, groups: _Groups, rows: int) -> _Judged:
    ranks = " ".join(f"WHEN '{m}' THEN {i}" for i, m in enumerate(LinkMethod))
    ordered = con.sql(f"""
        SELECT p.i, p.method, a.m AS a, b.m AS b, x.kind IS DISTINCT FROM y.kind AS is_two_kinds
        FROM join_rows p
        LEFT JOIN join_at x ON x.record_id = p.from_id
        LEFT JOIN join_at y ON y.record_id = p.to_id
        LEFT JOIN join_named a ON a.record_id = p.from_id
        LEFT JOIN join_named b ON b.record_id = p.to_id
        WHERE p.relation = '{LinkRelation.SAME}' AND p.used
        ORDER BY p.method <> '{LinkMethod.ERRATUM}', greatest(x.space, y.space), CASE p.method {ranks} END,
                 p.confidence DESC, p.distance_m NULLS FIRST,
                 least(p.from_id, p.to_id), greatest(p.from_id, p.to_id), p.id
    """).to_arrow_reader(_BATCH)
    judged = _Judged(bytearray(rows), array("q", [-1]) * len(groups.parent), [])
    for batch in ordered:
        for row, method, a, b, is_two_kinds in zip(*(c.to_pylist() for c in batch.columns), strict=True):
            if a is None or b is None:
                judged.outcomes[row] = _CODE[UnusedReason.NO_THING]
                continue
            is_rule = method not in _STATEMENTS
            reason = UnusedReason.TWO_KINDS if is_two_kinds else groups.refusal(a, b, is_rule)
            judged.outcomes[row] = _USED if reason is None else _CODE[reason]
            if reason is None:
                for m in (a, b):
                    if judged.via[m] < 0:
                        judged.via[m] = row
            elif is_rule and reason in _COVERS and groups.compiled[a] != groups.compiled[b]:
                judged.refused.append((row, a, b))
    return judged


def _column(values: array[int] | bytearray, kind: pa.DataType) -> pa.Array:
    """A column over the buffer that holds `values`."""
    return pa.Array.from_buffers(kind, len(values), [None, pa.py_buffer(values)])


def _members(con: duckdb.DuckDBPyConnection, groups: _Groups, judged: _Judged) -> pa.Table:
    """A record that no pair names is a thing of its own, made here in SQL alone."""
    count = len(groups.parent)
    things = array("q", (groups.find(m) for m in range(count)))
    con.register(
        "join_found",
        pa.table(
            {
                "m": pa.array(range(count), pa.int64()),
                "thing": _column(things, pa.int64()),
                "via": _column(judged.via, pa.int64()),
            }
        ),
    )
    return (
        con.sql(f"""
            WITH joined AS (
                SELECT a.n, t.record_id AS thing_id, p.method, p.id AS link_id
                FROM join_found f
                JOIN join_named a ON a.m = f.m
                JOIN join_named t ON t.m = f.thing
                JOIN join_rows p ON p.i = f.via
                WHERE f.thing <> f.m
            )
            SELECT r.record_id AS id, coalesce(j.thing_id, r.record_id) AS thing_id,
                   coalesce(j.method, '{MemberMethod.KEY}') AS method, j.link_id, r.source, r.licence
            FROM join_at r LEFT JOIN joined j USING (n)
            ORDER BY id
        """)
        .to_arrow_table()
        .cast(MEMBER_SCHEMA)
    )


def _links(con: duckdb.DuckDBPyConnection, groups: _Groups, judged: _Judged, covered: set[frozenset[int]]) -> pa.Table:
    compiles: list[int] = []
    turned: list[bool] = []  # whether the compiled record is the row's `to_id`
    for row, a, b in judged.refused:
        compiled, other = (a, b) if groups.compiled[a] else (b, a)
        own, theirs = groups.find(compiled), groups.find(other)
        if own == theirs or not groups.listed[own] or groups.forbidden(own, theirs):
            continue
        if frozenset((a, b)) in covered:
            judged.outcomes[row] = _CODE[UnusedReason.UNLINKED]
            continue
        judged.outcomes[row] = _USED
        compiles.append(row)
        turned.append(compiled == b)  # `a` is the row's `from_id`
    keys = UNIFY_KEYS[UnifyTable.LINK]
    con.register(
        "join_compiles", pa.table({"i": pa.array(compiles, pa.int64()), "turned": pa.array(turned, pa.bool_())})
    )
    # the relation and the two ids are key columns: the row's id is another
    renamed = con.sql(f"""
        SELECT i, p.* EXCLUDE (i, id) REPLACE (
                 '{LinkRelation.COMPILES}' AS relation,
                 CASE WHEN turned THEN p.to_id ELSE p.from_id END AS from_id,
                 CASE WHEN turned THEN p.from_id ELSE p.to_id END AS to_id)
        FROM join_rows p JOIN join_compiles USING (i) ORDER BY i
    """).to_arrow_table()
    ids = pa.array(row_hashes(renamed.select(list(keys))), pa.string())
    con.register("join_renamed", renamed.select(["i", "from_id", "to_id"]).append_column("id", ids))
    con.register(
        "join_outcomes",
        pa.table(
            {
                "i": pa.array(range(len(judged.outcomes)), pa.int64()),
                "outcome": _column(judged.outcomes, pa.uint8()),
            }
        ),
    )
    con.register(
        "join_reasons",
        pa.table({"outcome": pa.array(list(_CODE.values()), pa.uint8()), "reason": pa.array(list(_CODE), pa.string())}),
    )
    is_judged = f"o.outcome <> {_NOT_JUDGED}"
    changed = {
        "id": "coalesce(n.id, p.id)",
        "from_id": "coalesce(n.from_id, p.from_id)",
        "to_id": "coalesce(n.to_id, p.to_id)",
        "relation": f"CASE WHEN n.i IS NULL THEN p.relation ELSE '{LinkRelation.COMPILES}' END",
        "used": f"CASE WHEN {is_judged} THEN o.outcome = {_USED} ELSE p.used END",
        "unused_reason": f"CASE WHEN {is_judged} THEN w.reason ELSE p.unused_reason END",
    }
    columns = ", ".join(changed.get(c, f'p."{c}"') + f' AS "{c}"' for c in LINK_SCHEMA.names)
    order = ", ".join(f'"{c}" NULLS FIRST' for c in keys)
    return (
        con.sql(f"""
            SELECT {columns} FROM join_rows p
            JOIN join_outcomes o USING (i)
            LEFT JOIN join_reasons w ON w.outcome = o.outcome
            LEFT JOIN join_renamed n ON n.i = p.i
            ORDER BY {order}
        """)
        .to_arrow_table()
        .cast(LINK_SCHEMA)
    )
