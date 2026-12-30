"""Which records are one thing: the `link` rows of relation `same`, joined in one order into `member` (design
section 6, ADR 0011).

The pairs are taken in the order (the later of the two key spaces' numbers, method, confidence descending, distance
ascending, ids) and joined by union-find, so the result does not depend on the order of work, and a pair of older
sources is settled before any pair with a newer one. A key space's number is its place in `key_spaces`.

- An `unlink` is never out-ordered: nothing, a correction or a publisher's statement included, puts the two records
  it names into one thing, directly or through others.
- A rule's pair (every method but an erratum's and a publisher's) is not used within one key space, nor when it would
  put two records of one key space into one thing, nor as the only tie between two things that each have a record of
  an earlier source. So of the records of one publisher that could join a thing, the first in the order does: the
  nearest, where the confidence is the same.
- A record of a compiling source joins one site: a rule's pair never ties two things that each hold a record of a
  source that does not compile, when one of its records is compiled. Its pairs with the sites it did not join are kept
  as links of relation `compiles`.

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
      `keyless` (its key is its row's hash). A record makes a thing only if its key space's own source holds it.
    - `pairs`: the rows of `said_links` and `near_links` together, each `id` once. Only those of relation `same` are
      judged.
    - `key_spaces`: each key space and its own source, in the order in which they joined (`key_spaces.yaml`).

    Raises `ChangedShapeError` for a record of a key space that `key_spaces` does not list.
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
    _number(con)
    at = con.sql("SELECT space, compiles FROM join_at ORDER BY n").to_arrow_table()
    groups = _Groups(at["space"].to_pylist(), at["compiles"].to_pylist())
    del at
    con.execute("CREATE TEMP TABLE join_rows AS SELECT row_number() OVER () - 1 AS i, * FROM join_pairs")
    for first, second in con.execute(f"""
        SELECT a.n, b.n FROM join_rows p
        JOIN join_at a ON a.record_id = p.from_id
        JOIN join_at b ON b.record_id = p.to_id
        WHERE p.relation = '{LinkRelation.SAME}' AND p.unused_reason = '{UnusedReason.UNLINK}' AND a.n <> b.n
    """).fetchall():
        groups.forbid(first, second)
    judged = _judge(con, groups)
    members = _members(con, groups, judged)
    links = _links(con, groups, judged)
    con.close()
    return Members(members, links)


def _number(con: duckdb.DuckDBPyConnection) -> None:
    """Makes `join_at`: the records that make things, `n` their place in the order of ids."""
    unlisted = con.execute(r"""
        SELECT DISTINCT regexp_extract(record_id, '^urn:minetl:[^:]+:(.*)/[^/]*$', 1) AS space FROM join_records
        EXCEPT SELECT space FROM join_spaces ORDER BY space LIMIT 5
    """).fetchall()
    if unlisted:
        raise ChangedShapeError(f"records of a key space with no line: {', '.join(str(s) for (s,) in unlisted)}")
    con.execute(rf"""
        CREATE TEMP TABLE join_at AS
        WITH held AS (
            SELECT r.record_id, s.number AS space, min(r.source) AS source,
                   max({{'rank': {_RANK}, 'licence': r.licence}}).licence AS licence,
                   coalesce(bool_or(r.compiles), false) AS compiles, coalesce(bool_or(r.keyless), false) AS keyless
            FROM join_records r
            JOIN join_spaces s
              ON s.space = regexp_extract(r.record_id, '^urn:minetl:[^:]+:(.*)/[^/]*$', 1) AND s.own = r.source
            GROUP BY r.record_id, s.number
        )
        SELECT row_number() OVER (
                 ORDER BY keyless, space, regexp_extract(record_id, '[^/]*$'), record_id) - 1 AS n, *
        FROM held
    """)


class _Groups:
    """Union-find over record numbers, with what the rules ask of a group. The root of a group is its first record.
    State is held only for what has been joined, and the smaller set goes into the larger."""

    def __init__(self, space: list[int], compiled: list[bool]) -> None:
        self.space = space
        self.compiled = compiled
        self.parent = list(range(len(space)))
        self.earliest = list(space)  # of a root: the lowest number of a key space in its group
        self.listed = [not c for c in compiled]  # of a root: it holds a record of a source that does not compile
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
            if self.share_a_space(first, second):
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
    """What the order of pairs came to: by row of `join_rows`, and by record the first used pair that names it."""

    reasons: dict[int, UnusedReason | None]
    via: dict[int, tuple[str, str]]  # record -> (method, link id)
    refused: list[tuple[int, int, int]]  # (row, a, b) of rules' pairs that a compiled record may hold as `compiles`


def _judge(con: duckdb.DuckDBPyConnection, groups: _Groups) -> _Judged:
    ranks = " ".join(f"WHEN '{m}' THEN {i}" for i, m in enumerate(LinkMethod))
    ordered = con.sql(f"""
        SELECT p.i, p.id, p.method, a.n AS a, b.n AS b
        FROM join_rows p
        LEFT JOIN join_at a ON a.record_id = p.from_id
        LEFT JOIN join_at b ON b.record_id = p.to_id
        WHERE p.relation = '{LinkRelation.SAME}' AND p.used
        ORDER BY greatest(a.space, b.space), CASE p.method {ranks} END, p.confidence DESC, p.distance_m NULLS FIRST,
                 least(p.from_id, p.to_id), greatest(p.from_id, p.to_id), p.id
    """).to_arrow_reader(_BATCH)
    judged = _Judged({}, {}, [])
    for batch in ordered:
        for row, link_id, method, a, b in zip(*(c.to_pylist() for c in batch.columns), strict=True):
            if a is None or b is None:
                judged.reasons[row] = UnusedReason.NO_THING
                continue
            is_rule = method not in _STATEMENTS
            judged.reasons[row] = reason = groups.refusal(a, b, is_rule)
            if reason is None:
                for n in (a, b):
                    judged.via.setdefault(n, (method, link_id))
            elif is_rule and reason in _COVERS and groups.compiled[a] != groups.compiled[b]:
                judged.refused.append((row, a, b))
    return judged


def _members(con: duckdb.DuckDBPyConnection, groups: _Groups, judged: _Judged) -> pa.Table:
    things = [groups.find(n) for n in range(len(groups.parent))]
    came = [None if thing == n else judged.via[n] for n, thing in enumerate(things)]
    con.register(
        "join_found",
        pa.table(
            {
                "n": pa.array(range(len(things)), pa.int64()),
                "thing": pa.array(things, pa.int64()),
                "method": pa.array([MemberMethod.KEY if c is None else c[0] for c in came], pa.string()),
                "link_id": pa.array([None if c is None else c[1] for c in came], pa.string()),
            }
        ),
    )
    return (
        con.sql("""
            SELECT r.record_id AS id, t.record_id AS thing_id, f.method, f.link_id, r.source, r.licence
            FROM join_found f JOIN join_at r ON r.n = f.n JOIN join_at t ON t.n = f.thing
            ORDER BY id
        """)
        .to_arrow_table()
        .cast(MEMBER_SCHEMA)
    )


def _links(con: duckdb.DuckDBPyConnection, groups: _Groups, judged: _Judged) -> pa.Table:
    compiles: list[int] = []
    for row, a, b in judged.refused:
        compiled, other = (a, b) if groups.compiled[a] else (b, a)
        own, theirs = groups.find(compiled), groups.find(other)
        if own != theirs and groups.listed[own] and not groups.forbidden(own, theirs):
            compiles.append(row)
    keys = UNIFY_KEYS[UnifyTable.LINK]
    con.register("join_compiles", pa.table({"i": pa.array(compiles, pa.int64())}))
    # the relation is a key column: the row's id is another
    renamed = con.sql(f"""
        SELECT * REPLACE ('{LinkRelation.COMPILES}' AS relation)
        FROM join_rows SEMI JOIN join_compiles USING (i) ORDER BY i
    """).to_arrow_table()
    ids = row_hashes(renamed.select(list(keys)))
    new_ids = dict(zip(renamed["i"].to_pylist(), ids, strict=True))
    for row in compiles:
        judged.reasons[row] = None
    con.register(
        "join_reasons",
        pa.table(
            {
                "i": pa.array(list(judged.reasons), pa.int64()),
                "reason": pa.array(list(judged.reasons.values()), pa.string()),
                "new_id": pa.array([new_ids.get(i) for i in judged.reasons], pa.string()),
            }
        ),
    )
    changed = {
        "id": "coalesce(j.new_id, p.id)",
        "relation": f"CASE WHEN j.new_id IS NULL THEN p.relation ELSE '{LinkRelation.COMPILES}' END",
        "used": "CASE WHEN j.i IS NULL THEN p.used ELSE j.reason IS NULL END",
        "unused_reason": "CASE WHEN j.i IS NULL THEN p.unused_reason ELSE j.reason END",
    }
    columns = ", ".join(changed.get(c, f'p."{c}"') + f' AS "{c}"' for c in LINK_SCHEMA.names)
    order = ", ".join(f'"{c}" NULLS FIRST' for c in keys)
    return (
        con.sql(f"SELECT {columns} FROM join_rows p LEFT JOIN join_reasons j USING (i) ORDER BY {order}")
        .to_arrow_table()
        .cast(LINK_SCHEMA)
    )
