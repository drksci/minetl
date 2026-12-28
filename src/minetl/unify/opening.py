"""Which questions are open: worked out on every run from the profiles, the lists and the calls on record. Nothing is
queued.

`vocabulary` asks of every column but the empty ones and those that a join found to say again what another column says.
Once each is answered, by both looks, `change` makes one vocabulary of the properties that different answers proposed.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from functools import cached_property
from itertools import batched
from typing import Any

from minetl.contracts.keys import params_hash
from minetl.unify.calls import Call
from minetl.unify.columns import Column
from minetl.unify.names import CallState, ChangeOp, Look, Meaning, ProviderName, QuestionKind
from minetl.unify.parts import Question
from minetl.unify.questions import VERSIONS
from minetl.unify.settings import Settings
from minetl.unify.vocabulary import Vocabulary

type Json = dict[str, Any]
_SAID = ("label", "definition", "type", "unit", "terms")  # what a property says of itself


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


@dataclass(frozen=True)
class Side:
    """What one look says that a column means."""

    meaning: Meaning
    of: tuple[Proposed | str, ...]  # a listed property by its id
    decided_by: str | None
    about: str | None

    @property
    def key(self) -> str:
        """Alike for two answers that say the same. Why a column is set aside is no difference."""
        is_one = self.meaning in (Meaning.PROPERTY, Meaning.NEW_PROPERTY)
        names = sorted(p.key if isinstance(p, Proposed) else p for p in self.of)
        return params_hash([Meaning.PROPERTY if is_one else self.meaning, names, self.decided_by, self.about])


@dataclass(frozen=True)
class Dispute:
    """A column that the looks see differently. The order of the sides does not say which look was first."""

    column: Column
    sides: tuple[Side, ...]

    @property
    def key(self) -> str:
        return params_hash([self.column.key, [s.key for s in self.sides]])

    @property
    def kind(self) -> str:
        """The kind of thing it is asked about with: that of the first property named, if any is."""
        names = [p.name if isinstance(p, Proposed) else p for s in self.sides for p in s.of]
        return names[0].split(".")[0] if names else ""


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
            if self.stands(call):
                self._taken.setdefault(at, set()).update(call.covers)
            elif call.provider != ProviderName.SESSION and call.state != CallState.ASKED:
                if call.state == CallState.BROKEN and not call.cost_usd:
                    continue  # the provider took nothing on: that is no try
                for cover in call.covers:
                    failed[(*at, cover)] = failed.get((*at, cover), 0) + 1
        self.resting = {at for at, n in failed.items() if n >= settings.tries and at[2] not in self.taken(*at[:2])}

    def stands(self, call: Call) -> bool:
        """Whether a call is answered, or waits at the provider that is set."""
        is_waiting = call.state == CallState.ASKED and call.provider == self._settings.provider
        return call.state == CallState.ANSWERED or is_waiting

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
    """The open questions of some columns."""

    def __init__(
        self,
        columns: Sequence[Column],
        about: Mapping[str, About],
        lists: Vocabulary,
        settings: Settings,
        calls: Sequence[Call],
    ) -> None:
        self.columns = [c for c in columns if not c.is_empty and not c.is_said_elsewhere]
        self._beside: dict[tuple[str, str], list[Column]] = {}
        for column in columns:
            self._beside.setdefault((column.source, column.table), []).append(column)
        self._about, self._lists, self._settings = about, lists, settings
        self.record = Record(calls, settings)

    def questions(self) -> list[Question]:
        """What to ask now. A second look is asked with what the first was shown, so it is blind by construction."""
        first = [*self._vocabulary(), *self._change()]
        return [*first, *self._second(first)]

    def _second(self, first: Sequence[Question]) -> Iterator[Question]:
        candidates, disputes = self._candidates
        mine = {c.key for c in self.columns} | candidates.keys() | {d.key for d in disputes}
        asked = [c.question for c in self.record.calls if c.look == Look.FIRST and c.shown and self.record.stands(c)]
        seen: set[str] = set()
        for question in [*asked, *first]:
            if Look.SECOND not in self.record.looks(question.kind):
                continue
            left = {c for c in question.covers if c in mine and self.record.is_open(question.kind, Look.SECOND, c)}
            if left - seen:  # the whole of it: a part would show something else than the first look saw
                yield Question(question.kind, Look.SECOND, question.covers, question.shown, question.version)
            seen |= left

    def _ask(self, kind: QuestionKind, covers: Iterable[str], lists: Json, evidence: Json) -> Question:
        shown = {"lists": lists, "evidence": evidence}
        return Question(kind, Look.FIRST, tuple(covers), shown, VERSIONS[kind])

    def _open(self, kind: QuestionKind, cover: str) -> bool:
        return self.record.is_open(kind, Look.FIRST, cover)

    # ---- vocabulary

    def _vocabulary(self) -> Iterator[Question]:
        kind = QuestionKind.VOCABULARY
        lists = {"kinds": dict(self._lists.kinds), "properties": self._listed(), "terms": self._lists.first_terms()}
        waiting = sorted((c for c in self.columns if self._open(kind, c.key)), key=lambda c: c.sort)
        for some in batched(waiting, self._settings.size.columns):
            shown = {
                f"c{n}": {"of": f"{c.source}:{c.table}", **c.shown(self._settings.profile.commonest)}
                for n, c in enumerate(some, 1)
            }
            beside = [c for t in dict.fromkeys((c.source, c.table) for c in some) for c in self._beside[t]]
            evidence = {"tables": _tables(beside, self._about), "columns": shown}
            yield self._ask(kind, (c.key for c in some), lists, evidence)

    def _side(self, column: Column, look: Look) -> Side | None:
        """What a look answered about a column."""
        found = self.record.answered.get((QuestionKind.VOCABULARY, look), {}).get(column.key)
        if found is None:
            return None
        call, n = found
        answer = call.answer or {}
        row = next(r for r in answer["columns"] if r["column"] == f"c{n + 1}")
        new: dict[str, Proposed] = {}
        for said in answer["new_properties"]:
            new[said["id"]] = Proposed(said["id"], {k: said[k] for k in _SAID})
        named: list[str] = row["properties"]
        of = tuple(new.get(name, name) for name in named)
        return Side(Meaning(row["meaning"]), of, row["decided_by"], row["about"])

    # ---- change

    @cached_property
    def _candidates(self) -> tuple[dict[str, tuple[Proposed, list[Column]]], list[Dispute]]:
        """The properties that answers defined, with their columns, and the columns that the looks see differently."""
        found: dict[str, tuple[Proposed, list[Column]]] = {}
        disputes: list[Dispute] = []
        for column in self.columns:
            sides = {s.key: s for look in Look if (s := self._side(column, look)) is not None}
            for one in (p for s in sides.values() for p in s.of):
                if isinstance(one, Proposed):
                    columns = found.setdefault(one.key, (one, []))[1]
                    if column not in columns:
                        columns.append(column)
            if len(sides) > 1:
                disputes.append(Dispute(column, tuple(sides[k] for k in sorted(sides))))
        return found, disputes

    def _change(self) -> Iterator[Question]:
        if not self.record.is_done(QuestionKind.VOCABULARY, (c.key for c in self.columns)):
            return
        candidates, disputes = self._candidates
        groups: dict[str, tuple[list[Proposed], list[Dispute]]] = {}
        for one in sorted((p for p, _ in candidates.values()), key=lambda p: (p.name, p.key)):
            if self._open(QuestionKind.CHANGE, one.key):
                groups.setdefault(one.name.split(".")[0], ([], []))[0].append(one)
        for dispute in disputes:
            if self._open(QuestionKind.CHANGE, dispute.key):
                groups.setdefault(dispute.kind, ([], []))[1].append(dispute)
        size = self._settings.size.candidates
        for proposed, disputed in (groups[g] for g in sorted(groups)):
            for at in range(0, max(len(proposed), len(disputed)), size):
                yield self._change_of(proposed[at : at + size], disputed[at : at + size])

    def _change_of(self, proposed: Sequence[Proposed], disputes: Sequence[Dispute]) -> Question:
        candidates = {
            f"p{n}": {
                "property": p.name,
                **p.said,
                "columns": {f"{c.source}:{c.table}.{c.name}": c.shown(3) for c in self._candidates[0][p.key][1][:6]},
            }
            for n, p in enumerate(proposed, 1)
        }
        disputed = {
            f"d{n}": {
                "column": f"{d.column.source}:{d.column.table}.{d.column.name}",
                **d.column.shown(self._settings.profile.commonest),
                "sides": {f"s{m}": self._said(side) for m, side in enumerate(d.sides, 1)},
            }
            for n, d in enumerate(disputes, 1)
        }
        lists = {
            "kinds": dict(self._lists.kinds),
            "properties": {**self._settled_before(), **self._listed()},
            "terms": sorted(self._lists.terms),
        }
        covers = (*(p.key for p in proposed), *(d.key for d in disputes))
        return self._ask(QuestionKind.CHANGE, covers, lists, {"candidates": candidates, "disputes": disputed})

    def _said(self, side: Side) -> Json:
        """A side as a question shows it, each property with its definition."""
        listed = self._lists.properties
        of = [
            {"property": p.name, "definition": p.said["definition"]}
            if isinstance(p, Proposed)
            else {"property": p, "definition": listed.get(p, {}).get("definition")}
            for p in side.of
        ]
        said = {"meaning": side.meaning, "properties": of, "decided_by": side.decided_by, "about": side.about}
        return {k: v for k, v in said.items() if v}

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
        if found is None or found[0]["op"] in (ChangeOp.KEEP, ChangeOp.NOT_UNDERSTOOD):
            return [(given.name, given.said)]
        operation, call = found
        shown, answer = call.shown or {}, call.answer or {}
        # what a name can stand for, the nearest last: another candidate, one of these, one that is listed, a new one
        candidates = shown["evidence"]["candidates"]
        known: Json = {p["property"]: p for p in candidates.values()}
        known |= {candidates[c]["property"]: candidates[c] for c in operation["candidates"]}
        known |= shown["lists"]["properties"]
        known |= {p["id"]: p for p in answer["new_properties"]}
        return [
            (name, {k: v for k, v in known.get(name, given.said).items() if k in _SAID and v is not None})
            for name in operation["into"]
        ]

    def _settled_before(self) -> Json:
        """The new properties that earlier `change` answers settled: a later one is compared with them."""
        kept = (p for p, _ in self._candidates[0].values() if self._operation(p.key) is not None)
        return {name: dict(said) for p in kept for name, said in self._settled(p)}

    def meant(self, column: Column) -> list[tuple[str, Mapping[str, Any]]]:
        """The settled properties of a column, by the first look or by the side chosen in a dispute."""
        side = self._side(column, Look.FIRST)
        if dispute := next((d for d in self._candidates[1] if d.column == column), None):
            is_chosen, chosen = self._choice(dispute)
            side = chosen if is_chosen else side
        return [] if side is None else [s for p in side.of for s in self._settled(p)]

    def _choice(self, dispute: Dispute) -> tuple[bool, Side | None]:
        """Whether a dispute is answered, and the side that is right, if one is."""
        found = self.record.answered.get((QuestionKind.CHANGE, Look.FIRST), {}).get(dispute.key)
        if found is None:
            return False, None
        call, n = found
        at = f"d{n + 1 - len((call.shown or {})['evidence']['candidates'])}"
        chosen = next(c["side"] for c in (call.answer or {})["choices"] if c["dispute"] == at)
        return True, None if chosen is None else dispute.sides[int(chosen.removeprefix("s")) - 1]

    def _listed(self) -> Json:
        return {name: dict(said) for name, said in self._lists.properties.items()}
