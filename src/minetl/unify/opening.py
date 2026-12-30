"""Which questions are open: worked out on every run from the profiles, the lists and the calls on record. Nothing is
queued.

`vocabulary` asks of every column but the empty ones and those that a join found to say again what another column says.
Once each is answered, by both looks, `change` makes one vocabulary of the properties that different answers proposed.
A property has one place in it when both looks at `change` put it with the same others, and the first look names that
place. Else it is disputed: counted, and not used.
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
from minetl.unify.parts import Json, Question
from minetl.unify.questions import VERSIONS
from minetl.unify.settings import Settings
from minetl.unify.vocabulary import Vocabulary

type Settled = tuple[str, Mapping[str, Any]]  # a property's id, and what is said of it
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
                if not (self._is_as_set(call) and self._settings.is_at_route(call)):
                    continue  # a try of another model, effort or endpoint: the question is open to what is set
                for cover in call.covers:
                    failed[(*at, cover)] = failed.get((*at, cover), 0) + 1
        self.resting = {at for at, n in failed.items() if n >= settings.tries and at[2] not in self.taken(*at[:2])}

    def _is_as_set(self, call: Call) -> bool:
        if call.look not in self.looks(call.kind):
            return False
        route = self._settings.route_for(call.kind, call.look)
        return (call.model, call.effort) == (route.model, route.effort)

    def stands(self, call: Call) -> bool:
        """Whether a call is answered, or waits where its question is routed to now."""
        is_waiting = call.state == CallState.ASKED and self._settings.is_at_route(call)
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
        resting = {cover for kind, _, cover in self.record.resting if kind == QuestionKind.VOCABULARY}
        if not self.record.is_done(QuestionKind.VOCABULARY, {c.key for c in self.columns} - resting):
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

    def _place(self, given: Proposed, look: Look) -> tuple[list[Settled], Call, ChangeOp] | None:
        """Where the `change` answer of a look leaves a candidate, or None when it has no answer yet."""
        found = self.record.answered.get((QuestionKind.CHANGE, look), {}).get(given.key)
        if found is None:
            return None
        call, n = found
        shown, answer = call.shown or {}, call.answer or {}
        operation = next(r for r in answer["operations"] if f"p{n + 1}" in r["candidates"])
        op = ChangeOp(operation["op"])
        if op in (ChangeOp.KEEP, ChangeOp.NOT_UNDERSTOOD):
            return [(given.name, given.said)], call, op
        # what a name can stand for, the nearest last: another candidate, one of these, one that is listed, a new one
        candidates = shown["evidence"]["candidates"]
        known: Json = {p["property"]: p for p in candidates.values()}
        known |= {candidates[c]["property"]: candidates[c] for c in operation["candidates"]}
        known |= shown["lists"]["properties"]
        known |= {p["id"]: p for p in answer["new_properties"]}
        return (
            [
                (name, {k: v for k, v in known.get(name, given.said).items() if k in _SAID and v is not None})
                for name in operation["into"]
            ],
            call,
            op,
        )

    @cached_property
    def _placed(self) -> dict[str, dict[Look, tuple[list[Settled], Call, ChangeOp]]]:
        """By candidate, where each look leaves it: those that every look has answered."""
        looks = self.record.looks(QuestionKind.CHANGE)
        found = {key: {look: self._place(p, look) for look in looks} for key, (p, _) in self._candidates[0].items()}
        return {key: places for key, places in found.items() if all(places.values())}  # type: ignore[misc]

    def _ends(self, key: str, look: Look) -> list[str]:
        """The ids that a look ends a candidate at. A name that was settled before, and that the question therefore
        showed as listed, is the first look's: each look reads it as where it left the property that had the name."""
        there, call, op = self._placed[key][look]
        ids = [name for name, _ in there]
        if op == ChangeOp.NOT_UNDERSTOOD:  # two of one name that nobody understood are not thereby one
            name = self._candidates[0][key][0].name
            if any(p.name == name and p.key != key for p, _ in self._candidates[0].values()):
                return [f"{name}#{key}"]
        if look == Look.FIRST:
            return ids
        return [self._as_said_by(name, key, call, look) for name in ids]

    def _as_said_by(self, name: str, key: str, call: Call, look: Look) -> str:
        if name in self._lists.properties or name not in (call.shown or {})["lists"]["properties"]:
            return name
        for other, places in self._placed.items():
            there, first, _ = places[Look.FIRST]
            if (
                other != key
                and name in {n for n, _ in there}
                and name not in (first.shown or {})["lists"]["properties"]
            ):
                return self._ends(other, look)[0]
        return name

    @cached_property
    def _together(self) -> dict[Look, dict[str, list[list[str]]]]:
        """By look and candidate, who it ends with: for each of its ids, the candidates that end there, and the id if it
        is a listed one. What a new id is called is no part of it."""
        out: dict[Look, dict[str, list[list[str]]]] = {}
        for look in self.record.looks(QuestionKind.CHANGE):
            ends = {key: self._ends(key, look) for key in self._placed}
            there: dict[str, list[str]] = {}
            for key, ids in ends.items():
                for name in ids:
                    there.setdefault(name, [name] if name in self._lists.properties else []).append(key)
            out[look] = {key: sorted(sorted(there[name]) for name in ids) for key, ids in ends.items()}
        return out

    def _is_left(self, name: str, given: Proposed, call: Call) -> bool:
        """Whether a candidate goes to the name of another that the first look, whose names are used, takes from there
        in another question. The two questions did not see each other, so the two may have changed places."""
        for other, _ in self._candidates[0].values():
            if other.name == name and other.key != given.key and (place := self._place(other, Look.FIRST)):
                there, its_call, _ = place
                if its_call.id != call.id and name not in {n for n, _ in there}:
                    return True
        return False

    def _settled(self, given: Proposed | str) -> list[Settled] | None:
        """The properties, with what is said of each, that stand for one after the `change` answers. The looks agree on
        which properties end together, and the id is then the first look's. None when they do not, or when the first
        look moves it to a place that it empties: a dispute, and nothing is used."""
        if isinstance(given, str):
            return [(given, self._lists.properties.get(given, {}))]
        if (places := self._placed.get(given.key)) is None:
            return [(given.name, given.said)]
        first = self._together[Look.FIRST][given.key]
        if any(together[given.key] != first for together in self._together.values()):
            return None
        there, call, _ = places[Look.FIRST]
        if any(self._is_left(name, given, call) for name, _ in there):
            return None
        return there

    @property
    def disputed(self) -> int:
        """The properties, and the columns, that the looks at their `change` question place differently."""
        candidates, disputes = self._candidates
        return sum(self._settled(p) is None for p, _ in candidates.values()) + sum(
            self._chosen(d) is None for d in disputes
        )

    def _settled_before(self) -> Json:
        """The new properties that earlier `change` answers settled: a later one is compared with them."""
        kept = (p for p, _ in self._candidates[0].values() if p.key in self._placed)
        return {name: dict(said) for p in kept for name, said in self._settled(p) or ()}

    def meant(self, column: Column) -> list[Settled]:
        """The settled properties of a column, by the first look or by the side chosen in a dispute."""
        if dispute := next((d for d in self._candidates[1] if d.column == column), None):
            return self._chosen(dispute) or []
        return self._of(self._side(column, Look.FIRST))

    def _of(self, side: Side | None) -> list[Settled]:
        return [] if side is None else [s for p in side.of for s in self._settled(p) or ()]

    def _chosen(self, dispute: Dispute) -> list[Settled] | None:
        """The properties of the side that is right, none if neither is. None when the looks choose differently, and
        what they choose does not come to the same properties."""
        found: list[list[Settled]] = []
        for look in self.record.looks(QuestionKind.CHANGE):
            answered = self.record.answered.get((QuestionKind.CHANGE, look), {}).get(dispute.key)
            if answered is None:
                return self._of(self._side(dispute.column, Look.FIRST))  # not answered yet
            call, n = answered
            at = f"d{n + 1 - len((call.shown or {})['evidence']['candidates'])}"
            chosen = next(c["side"] for c in (call.answer or {})["choices"] if c["dispute"] == at)
            found.append([] if chosen is None else self._of(dispute.sides[int(chosen.removeprefix("s")) - 1]))
        names = {tuple(sorted(n for n, _ in one)) for one in found}
        return found[0] if len(names) == 1 else None

    def _listed(self) -> Json:
        return {name: dict(said) for name, said in self._lists.properties.items()}
