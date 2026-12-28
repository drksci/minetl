"""Which questions are open: worked out on every run from the profiles, the lists and the calls on record. Nothing is
queued.

The kinds open one after another. `vocabulary` asks of every column. Once each is answered, by both looks, `change`
makes one vocabulary of the properties that different answers proposed. `standard` needs the standards as sources, and
opens when they are. `table` then shows each column with its settled property, and `code` asks of the values of the
columns that hold terms.
"""

from __future__ import annotations

from collections.abc import Collection, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from functools import cached_property
from itertools import batched
from typing import Any

from minetl.contracts.keys import params_hash
from minetl.unify.calls import Call
from minetl.unify.columns import Column, Value
from minetl.unify.names import Basis, CallState, ChangeOp, Look, Meaning, ProviderName, QuestionKind, ValueType
from minetl.unify.parts import Question
from minetl.unify.questions import VERSIONS
from minetl.unify.settings import Settings
from minetl.unify.vocabulary import Vocabulary

type Json = dict[str, Any]

# Kinds that are not asked yet: the form of a table's mapping is being settled, and `code` reads the table's answer.
HELD = frozenset({QuestionKind.TABLE})
_WORDS = ("label", "definition")  # what is said of a property in words


@dataclass(frozen=True)
class About:
    """What a question tells of a source and a table, beside its columns."""

    title: str
    publisher: str | None
    country: str
    language: str | None


@dataclass(frozen=True)
class Proposed:
    """A property that an answer defined. Two with one name and one definition are the same."""

    name: str
    said: Mapping[str, Any]

    @property
    def key(self) -> str:
        return params_hash([self.name, self.said["definition"]])


type Dispute = tuple[str, Column, list[Proposed | str]]  # its key, the column, and what each look said


class Record:
    """What the calls on record say, by what they cover."""

    def __init__(self, calls: Sequence[Call], settings: Settings) -> None:
        self._settings = settings
        self.calls = [c for c in calls if c.version == VERSIONS[c.kind]]
        self.answered: dict[tuple[QuestionKind, Look], dict[str, tuple[Call, int]]] = {}
        self._taken: dict[tuple[QuestionKind, Look], set[str]] = {}
        failed: dict[tuple[QuestionKind, Look, str], int] = {}
        for call in self.calls:
            at = (call.kind, call.look)
            if call.state == CallState.ANSWERED:
                self.answered.setdefault(at, {}).update({c: (call, n) for n, c in enumerate(call.covers)})
            is_waiting = call.state == CallState.ASKED and call.provider == settings.provider
            if call.state == CallState.ANSWERED or is_waiting:
                self._taken.setdefault(at, set()).update(call.covers)
            elif call.provider != ProviderName.SESSION and call.state != CallState.ASKED:
                for cover in call.covers:
                    failed[(*at, cover)] = failed.get((*at, cover), 0) + 1
        self.resting = {at for at, n in failed.items() if n >= settings.tries and at[2] not in self.taken(*at[:2])}

    def taken(self, kind: QuestionKind, look: Look) -> set[str]:
        """What is answered, or waits at the provider."""
        return self._taken.get((kind, look), set())

    def is_open(self, kind: QuestionKind, look: Look, cover: str) -> bool:
        return cover not in self.taken(kind, look) and (kind, look, cover) not in self.resting

    def looks(self, kind: QuestionKind) -> tuple[Look, ...]:
        return (Look.FIRST,) if self._settings.questions[kind].second is None else (Look.FIRST, Look.SECOND)

    def is_done(self, kind: QuestionKind, covers: Iterable[str]) -> bool:
        """Whether every look has answered all of them."""
        wanted = set(covers)
        return all(wanted <= self.answered.get((kind, look), {}).keys() for look in self.looks(kind))

    def part(self, kind: QuestionKind, look: Look, cover: str, rows: str, by: str, prefix: str) -> Json | None:
        """The row of an answer that speaks of one thing it covers."""
        found = self.answered.get((kind, look), {}).get(cover)
        if found is None:
            return None
        call, n = found
        return next(r for r in (call.answer or {})[rows] if r[by] == f"{prefix}{n + 1}")


def _tables(columns: Iterable[Column], about: Mapping[str, About]) -> Json:
    """The tables that columns stand in, each with the names of all its columns."""
    names: dict[tuple[str, str], list[Column]] = {}
    for column in columns:
        names.setdefault((column.source, column.table), []).append(column)
    return {
        f"{source}:{table}": {
            "title": about[source].title,
            "publisher": about[source].publisher,
            "country": about[source].country,
            "language": about[source].language,
            "rows": cs[0].facts["rows"],
            "columns": [c.name for c in cs],
        }
        for (source, table), cs in names.items()
    }


class Opening:
    """The open questions of some columns. `standards` are the elements of the landed standards, by their id."""

    def __init__(
        self,
        columns: Sequence[Column],
        about: Mapping[str, About],
        lists: Vocabulary,
        settings: Settings,
        calls: Sequence[Call],
        standards: Mapping[str, Mapping[str, str]] | None = None,
        held: Collection[QuestionKind] = HELD,
    ) -> None:
        self.columns = [c for c in columns if not c.is_empty]  # an empty one is set aside by rule
        self._beside: dict[tuple[str, str], list[Column]] = {}
        for column in columns:
            self._beside.setdefault((column.source, column.table), []).append(column)
        self._about, self._lists, self._settings, self._standards = about, lists, settings, standards or {}
        self._held = held
        self.record = Record(calls, settings)

    def questions(self) -> list[Question]:
        """What to ask now. A second look is asked with what the first was shown, so it is blind by construction."""
        first = [*self._vocabulary(), *self._change(), *self._standard(), *self._table(), *self._code()]
        return [*first, *self._second(first)]

    def _second(self, first: Sequence[Question]) -> Iterator[Question]:
        mine = self._mine()
        asked = [c.question for c in self.record.calls if c.look == Look.FIRST and c.shown and mine & set(c.covers)]
        seen: set[str] = set()
        for question in [*asked, *first]:
            if Look.SECOND not in self.record.looks(question.kind):
                continue
            left = {c for c in question.covers if self.record.is_open(question.kind, Look.SECOND, c)} - seen
            seen |= left
            if left:  # the whole of it: a part would show something else than the first look saw
                yield Question(question.kind, Look.SECOND, question.covers, question.shown, question.version)

    def _mine(self) -> set[str]:
        """Everything that a question of these columns can cover."""
        out = {c.key for c in self.columns} | {c.value_key(v) for c in self.columns for v in _coded(c)}
        out |= {self._table_key(cs) for cs in self._by_table().values()}
        candidates, disputes = self._candidates
        return out | set(candidates) | {d[0] for d in disputes} | set(self._property_keys())

    def _ask(self, kind: QuestionKind, covers: Iterable[str], lists: Json, evidence: Json) -> Question:
        shown = {"lists": lists, "evidence": evidence}
        return Question(kind, Look.FIRST, tuple(covers), shown, VERSIONS[kind])

    def _open(self, kind: QuestionKind, cover: str) -> bool:
        return self.record.is_open(kind, Look.FIRST, cover)

    # ---- vocabulary

    def _vocabulary(self) -> Iterator[Question]:
        kind = QuestionKind.VOCABULARY
        lists = {
            "kinds": dict(self._lists.kinds),
            "properties": self.properties(),
            "lists_of_terms": sorted(self._lists.terms),
        }
        waiting = sorted((c for c in self.columns if self._open(kind, c.key)), key=lambda c: c.sort)
        for some in batched(waiting, self._settings.size.columns):
            shown = {
                f"c{n}": {"of": f"{c.source}:{c.table}", **c.shown(self._settings.profile.commonest)}
                for n, c in enumerate(some, 1)
            }
            beside = [c for t in dict.fromkeys((c.source, c.table) for c in some) for c in self._beside[t]]
            yield self._ask(
                kind, (c.key for c in some), lists, {"tables": _tables(beside, self._about), "columns": shown}
            )

    def _row(self, column: Column, look: Look) -> Json | None:
        return self.record.part(QuestionKind.VOCABULARY, look, column.key, "columns", "column", "c")

    def _given(self, column: Column, look: Look) -> Proposed | str | None:
        """What a look says that a column means: a listed property's id, one that it defined, or none."""
        row = self._row(column, look)
        if row is None or row["property"] is None:
            return None
        if row["meaning"] == Meaning.PROPERTY:
            return str(row["property"])
        call, _ = self.record.answered[(QuestionKind.VOCABULARY, look)][column.key]
        said = next(p for p in (call.answer or {})["new_properties"] if p["id"] == row["property"])
        return Proposed(str(said["id"]), {k: said[k] for k in ("label", "definition", "type", "unit", "terms")})

    # ---- change

    @cached_property
    def _candidates(self) -> tuple[dict[str, tuple[Proposed, list[Column]]], list[Dispute]]:
        """The properties that answers defined, with their columns, and the columns that the looks see differently."""
        found: dict[str, tuple[Proposed, list[Column]]] = {}
        disputes: list[Dispute] = []
        for column in self.columns:
            given = [g for look in Look if (g := self._given(column, look)) is not None]
            for one in given:
                if isinstance(one, Proposed):
                    columns = found.setdefault(one.key, (one, []))[1]
                    if column not in columns:
                        columns.append(column)
            names = [g.key if isinstance(g, Proposed) else g for g in given]
            if len(set(names)) > 1:
                disputes.append((params_hash([column.key, sorted(names)]), column, given))
        return found, disputes

    @cached_property
    def _disputed(self) -> dict[str, Dispute]:
        return {d[1].key: d for d in self._candidates[1]}

    def _change(self) -> Iterator[Question]:
        kind = QuestionKind.CHANGE
        if not self.record.is_done(QuestionKind.VOCABULARY, (c.key for c in self.columns)):
            return
        candidates, disputes = self._candidates
        groups: dict[str, tuple[list[Proposed], list[Dispute]]] = {}
        for one in sorted((p for p, _ in candidates.values()), key=lambda p: (p.name, p.key)):
            groups.setdefault(one.name.split(".")[0], ([], []))[0].append(one)
        for dispute in disputes:
            first = dispute[2][0]
            name = first.name if isinstance(first, Proposed) else first
            groups.setdefault(name.split(".")[0], ([], []))[1].append(dispute)
        for ps, ds in (groups[g] for g in sorted(groups)):
            yield from self._change_of(kind, ps, ds)

    def _change_of(
        self,
        kind: QuestionKind,
        proposed: list[Proposed],
        disputes: list[Dispute],
    ) -> Iterator[Question]:
        size = self._settings.size.candidates
        ps = [p for p in proposed if self._open(kind, p.key)]
        ds = [d for d in disputes if self._open(kind, d[0])]
        for at in range(0, max(len(ps), len(ds)), size):
            some, disputed = ps[at : at + size], ds[at : at + size]
            shown = {
                f"p{n}": {
                    "property": p.name,
                    **p.said,
                    "columns": {
                        f"{c.source}:{c.table}.{c.name}": c.shown(3) for c in self._candidates[0][p.key][1][:6]
                    },
                }
                for n, p in enumerate(some, 1)
            }
            ids = {p.key: f"p{n}" for n, p in enumerate(some, 1)}
            said = {
                f"d{n}": {
                    "column": f"{c.source}:{c.table}.{c.name}",
                    **c.shown(self._settings.profile.commonest),
                    "given": [
                        ids.get(g.key, {"property": g.name, "definition": g.said["definition"]})
                        if isinstance(g, Proposed)
                        else g
                        for g in given
                    ],
                }
                for n, (_, c, given) in enumerate(disputed, 1)
            }
            lists = {"kinds": dict(self._lists.kinds), "properties": self.properties()}
            covers = (*(p.key for p in some), *(d[0] for d in disputed))
            yield self._ask(kind, covers, lists, {"candidates": shown, "disputes": said})

    def _operation(self, key: str) -> tuple[Json, Call] | None:
        """What the first `change` answer did with a candidate."""
        found = self.record.answered.get((QuestionKind.CHANGE, Look.FIRST), {}).get(key)
        if found is None:
            return None
        call, n = found
        rows = (call.answer or {})["operations"]
        return next(r for r in rows if f"p{n + 1}" in r["candidates"]), call

    def _settled(self, given: Proposed | str) -> list[tuple[str, Mapping[str, Any]]]:
        """The properties, with what is said of each, that stand for one after the `change` answers."""
        if isinstance(given, str):
            return [(given, self._lists.properties.get(given, {}))]
        found = self._operation(given.key)
        if found is None:
            return [(given.name, given.said)]
        operation, call = found
        into: list[str] = operation["into"]
        if operation["op"] in (ChangeOp.KEEP, ChangeOp.NOT_UNDERSTOOD) or not into:
            return [(given.name, given.said)]
        shown = (call.shown or {})["evidence"]["candidates"]
        out: list[tuple[str, Mapping[str, Any]]] = []
        for name in into:
            new = next((p for p in (call.answer or {})["new_properties"] if p["id"] == name), None)
            twin = next((p for c, p in shown.items() if p["property"] == name and c in operation["candidates"]), None)
            said = self._lists.properties.get(name) or new or twin or given.said
            fields = ("label", "definition", "type", "unit", "terms")
            out.append((name, {k: v for k, v in said.items() if k in fields and v is not None}))
        return out

    def meant(self, column: Column) -> list[tuple[str, Mapping[str, Any]]]:
        """The settled properties of a column, by the first look or by the choice made in a dispute."""
        given = self._given(column, Look.FIRST)
        if dispute := self._disputed.get(column.key):
            key, _, sides = dispute
            if (chosen := self._choice(key)) in self._lists.properties:
                given = chosen
            else:
                given = next((s for s in sides if isinstance(s, Proposed) and s.name == chosen), given)
        return [] if given is None else self._settled(given)

    def _choice(self, key: str) -> str | None:
        """The property chosen in a dispute, by its name."""
        found = self.record.answered.get((QuestionKind.CHANGE, Look.FIRST), {}).get(key)
        if found is None:
            return None
        call, n = found
        candidates = (call.shown or {})["evidence"]["candidates"]
        at = f"d{n + 1 - len(candidates)}"
        chosen = next(c["candidate"] for c in (call.answer or {})["choices"] if c["dispute"] == at)
        return str(candidates[chosen]["property"]) if chosen in candidates else chosen

    def _is_settled(self) -> bool:
        """Whether every column is answered and every candidate compared, so that names can be used."""
        if not self.record.is_done(QuestionKind.VOCABULARY, (c.key for c in self.columns)):
            return False
        candidates, disputes = self._candidates
        return self.record.is_done(QuestionKind.CHANGE, [*candidates, *(d[0] for d in disputes)])

    def properties(self) -> Json:
        """The listed properties."""
        return {name: dict(said) for name, said in self._lists.properties.items()}

    def _all_properties(self) -> Json:
        found = {name: dict(said) for column in self.columns for name, said in self.meant(column)}
        return {**self.properties(), **{k: v for k, v in found.items() if k not in self._lists.properties}}

    # ---- standard

    def _property_keys(self) -> dict[str, tuple[str, Json]]:
        if not self._standards or not self._is_settled():
            return {}
        used = {name for column in self.columns for name, _ in self.meant(column)}
        said = self._all_properties()
        return {params_hash([n, said[n].get("definition")]): (n, said[n]) for n in sorted(used)}

    def _standard(self) -> Iterator[Question]:
        kind = QuestionKind.STANDARD
        waiting = {k: v for k, v in self._property_keys().items() if self._open(kind, k)}
        for some in batched(waiting.items(), self._settings.size.properties):
            shown = {f"p{n}": {"property": name, **said} for n, (_, (name, said)) in enumerate(some, 1)}
            lists = {"elements": {k: dict(v) for k, v in self._standards.items()}}
            yield self._ask(kind, (k for k, _ in some), lists, {"properties": shown})

    # ---- table

    def _by_table(self) -> dict[tuple[str, str], list[Column]]:
        out: dict[tuple[str, str], list[Column]] = {}
        for column in self.columns:
            out.setdefault((column.source, column.table), []).append(column)
        return out

    @staticmethod
    def _table_key(columns: Sequence[Column]) -> str:
        return params_hash([columns[0].source, columns[0].table, sorted(c.key for c in columns)])

    def _table(self) -> Iterator[Question]:
        kind = QuestionKind.TABLE
        if kind in self._held or not self._is_settled():
            return
        waiting = {t: cs for t, cs in self._by_table().items() if self._open(kind, self._table_key(cs))}
        if not waiting:
            return
        properties = self._all_properties()
        for (source, table), columns in waiting.items():
            shown: Json = {}
            for column in columns:
                row = self._row(column, Look.FIRST) or {}
                found = {"meaning": row.get("meaning"), "properties": [n for n, _ in self.meant(column)]}
                shown[column.name] = {**column.shown(self._settings.profile.commonest), "found": found}
            lists = {"kinds": dict(self._lists.kinds), "properties": properties, "terms": self._terms()}
            about = _tables(columns, self._about)[f"{source}:{table}"]
            evidence = {"table": table, "source": source, "about": about, "columns": shown}
            yield self._ask(kind, [self._table_key(columns)], lists, evidence)

    def _terms(self) -> Json:
        return {name: dict(terms) for name, terms in self._lists.terms.items()}

    # ---- code

    def _term_columns(self) -> Iterator[tuple[Column, str, str]]:
        """The columns that a table's answer says hold terms, each with its property and list."""
        answers = self.record.answered.get((QuestionKind.TABLE, Look.FIRST), {})
        for columns in self._by_table().values():
            if (found := answers.get(self._table_key(columns))) is None:
                continue
            call, _ = found
            listed = (call.shown or {})["lists"]["properties"]
            rows = {r["column"]: r for r in (call.answer or {})["columns"]}
            for column in columns:
                for name in rows.get(column.name, {}).get("is", ()):
                    if listed.get(name, {}).get("type") == ValueType.TERM:
                        yield column, name, str(listed[name].get("terms") or name.replace(".", "_"))
                        break  # a value has one meaning; the first property is the one that is asked of

    def _code(self) -> Iterator[Question]:
        kind = QuestionKind.CODE
        waiting = [
            (column, name, terms, value)
            for column, name, terms in self._term_columns()
            for value in _coded(column)
            if self._open(kind, column.value_key(value))
        ]
        waiting.sort(key=lambda w: (w[2], w[0].sort, -w[3].count, w[3].value))
        properties = self._all_properties() if waiting else {}
        for some in batched(waiting, self._settings.size.codes):
            ids: dict[tuple[str, str, str], str] = {}
            columns: Json = {}
            values: Json = {}
            for n, (column, name, terms, value) in enumerate(some, 1):
                at = ids.setdefault((column.source, column.table, column.name), f"c{len(ids) + 1}")
                said = {"of": f"{column.source}:{column.table}", "property": name, "terms": terms}
                shown = {k: v for k, v in column.shown(0).items() if k != Basis.CODES}
                about = {k: v for k, v in properties[name].items() if k in _WORDS}
                columns.setdefault(at, {**said, **about, **shown})
                row = {"column": at, "value": value.value, "label": value.label, "rows": value.count}
                values[f"v{n}"] = {k: v for k, v in row.items() if v is not None}
            judged = set(self._settings.for_a_person)
            lists = {
                "terms": {
                    t: {c: d for c, d in self._lists.terms.get(t, {}).items() if c not in judged}
                    for t in sorted({w[2] for w in some})
                },
                "for_a_person": list(self._settings.for_a_person),
            }
            yield self._ask(
                kind, (c.value_key(v) for c, _, _, v in some), lists, {"columns": columns, "values": values}
            )


def _coded(column: Column) -> tuple[Value, ...]:
    """The values that are asked about: all of a coded column, and those that the publisher declares of any."""
    return column.values if column.facts["is_coded"] else tuple(v for v in column.values if v.label is not None)
