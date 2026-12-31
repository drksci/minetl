"""Which questions are open: worked out on every run from the profiles, the lists and the calls on record. Nothing is
queued.

`vocabulary` asks of every column but the empty ones and those that a join found to say again what another column says.
Once each is answered, by both looks, `change` makes one vocabulary of the properties that different answers proposed.
A property has one place in it when both looks at `change` put it with the same others, and the first look names that
place. Else it is disputed: counted, and not used.

`table` then asks for the draft of each table's mapping, one table a question, and `code` for the term of each word of
the columns that a table's answer says hold terms, and of the words that the gaps name. Last, with nothing else to ask,
`wording` asks whether our own words in those answers say what we may not.

An answer of a table or of codes applies what both looks say alike: the two are compared here, beside `mapped` and
`coded`. A column set aside as not understood is asked about again when a property has been added since.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from functools import cached_property
from itertools import batched
from typing import Any, cast

from minetl.contracts.keys import params_hash
from minetl.unify.calls import Call
from minetl.unify.columns import Column, table_key, with_names
from minetl.unify.facts import primary
from minetl.unify.gaps import PROPERTIES_OF, Gap, GapKind
from minetl.unify.map import can_convert
from minetl.unify.mapping import Block, ColumnRow, TableMapping, parsed_query, query_reads
from minetl.unify.model import GEOMETRY_TYPE, Property
from minetl.unify.names import (
    Aside,
    Basis,
    CallState,
    ChangeOp,
    Look,
    Meaning,
    ProviderName,
    QuestionKind,
    Relation,
    ValueType,
)
from minetl.unify.parts import Json, Question
from minetl.unify.questions import VERSIONS, Coded, code_rows, mapping_of, no_rows
from minetl.unify.select import cut
from minetl.unify.settings import Settings
from minetl.unify.vocabulary import Vocabulary

type Settled = tuple[str, Mapping[str, Any]]  # a property's id, and what is said of it
_SAID = ("label", "definition", "type", "unit", "terms")  # what a property says of itself
_PROSE = ("why", "label", "definition", "condition")  # the keys of an answer under which the words are ours
_TEXT_SHOWN = 500  # characters of a publisher's description, alias or label that a table or code question shows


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
class Word:
    """One word of a column whose words are terms of a list: what a `code` question asks about."""

    column: Column
    vocabulary: str
    value: str
    label: str | None
    count: int

    @property
    def key(self) -> str:
        """The word with its column's own facts and no other word, so that a new one asks about itself only."""
        said = [self.column.facts[f] for f in ("type", "alias", "description", "unit")]
        at = [self.column.source, self.column.table, self.column.name]
        return params_hash([*at, said, self.vocabulary, self.value, self.label])


def _cut(shown: Mapping[str, Any]) -> Json:
    """A column's evidence with no text of its publisher longer than a question holds."""
    out = {k: v[:_TEXT_SHOWN] if isinstance(v, str) else v for k, v in shown.items()}
    if Basis.CODES in out:
        out[Basis.CODES] = [[value, label[:_TEXT_SHOWN]] for value, label in out[Basis.CODES]]
    return out


def _is_nothing(value: str, nothing: Sequence[str | float]) -> bool:
    """Whether a word is one that means no value, as `select_of` reads `nothing`: a number is compared as a number."""
    said = value.strip().lower()
    if said in {v.strip().lower() for v in nothing if isinstance(v, str)}:
        return True
    try:
        number = float(said)
    except ValueError:
        return False
    return number in [v for v in nothing if not isinstance(v, str)]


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

    def __init__(
        self, calls: Sequence[Call], settings: Settings, is_stale: Callable[[Call, str], bool] = lambda _c, _k: False
    ) -> None:
        """`is_stale` says which covers of a call are to be asked about again: they count as neither answered nor
        taken."""
        self._settings, self.is_stale = settings, is_stale
        self.calls = [c for c in calls if c.version == VERSIONS[c.kind]]
        self.answered: dict[tuple[QuestionKind, Look], dict[str, tuple[Call, int]]] = {}
        self._taken: dict[tuple[QuestionKind, Look], set[str]] = {}
        failed: dict[tuple[QuestionKind, Look, str], int] = {}
        for call in self.calls:
            at = (call.kind, call.look)
            covers = [(n, c) for n, c in enumerate(call.covers) if not self.is_stale(call, c)]
            if call.state == CallState.ANSWERED:
                self.answered.setdefault(at, {}).update({c: (call, n) for n, c in covers})
            if self.stands(call):
                self._taken.setdefault(at, set()).update(c for _, c in covers)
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
        gaps: Sequence[Gap] = (),
    ) -> None:
        self.columns = [c for c in columns if not c.is_empty and not c.is_said_elsewhere]
        self._beside: dict[tuple[str, str], list[Column]] = {}
        for column in columns:
            self._beside.setdefault((column.source, column.table), []).append(column)
        self._about, self._lists, self._settings = about, lists, settings
        self._gaps = [g for g in gaps if g.kind == GapKind.NO_TERM]
        self._not_understood = _not_understood(calls)
        self.record = Record(calls, settings, self._is_stale_column)
        if stale := self._stale_tables():
            self.record = Record(calls, settings, lambda c, k: self._is_stale_column(c, k) or (c.id, k) in stale)

    def _is_stale_column(self, call: Call, cover: str) -> bool:
        """Whether a `vocabulary` call was asked about a column, which a look did not understand, before a property was
        added that could be its meaning: the column is then asked about again, by both looks, with that listed."""
        if call.kind != QuestionKind.VOCABULARY or cover not in self._not_understood or call.shown is None:
            return False
        column = next((c for c in self.columns if c.key == cover), None)
        added = self._lists.properties.keys() - call.shown["lists"]["properties"].keys()
        return column is not None and any(can_fit(column.facts, self._lists.properties[p]) for p in added)

    def _stale_tables(self) -> set[tuple[str, str]]:
        """The `table` calls, by id and cover, that were shown a column as meaning nothing which now has a meaning:
        the draft is asked for again, so that the meaning gets to the mapping."""
        calls = [c for c in self.record.calls if c.kind == QuestionKind.TABLE and c.shown]
        if not calls or not self._not_understood:
            return set()
        tables = {table_key(columns): columns for columns in self._beside.values()}
        resting = {cover for kind, _, cover in self.record.resting if kind == QuestionKind.VOCABULARY}
        lost = self._not_understood - resting
        out: set[tuple[str, str]] = set()
        for call in calls:
            assert call.shown is not None
            shown = {c["name"]: c for c in call.shown["evidence"]["columns"]}
            for cover in call.covers:
                if any(
                    c.key in lost and not shown[c.name].get("proposed", {}).get("properties") and self.meant(c)
                    for c in tables.get(cover, ())
                ):
                    out.add((call.id, cover))
        return out

    def questions(self) -> list[Question]:
        """What to ask now. A second look is asked with what the first was shown, so it is blind by construction."""
        first = [*self._vocabulary(), *self._change(), *self._table(), *self._code()]
        first = first or [*self._wording()]
        return [*first, *self._second(first)]

    def _second(self, first: Sequence[Question]) -> Iterator[Question]:
        candidates, disputes = self._candidates
        mine = {c.key for c in self.columns} | candidates.keys() | {d.key for d in disputes}
        mine |= {table_key(columns) for columns in self._beside.values()} | {w.key for w in self._words}
        mine |= self._texts.keys()
        asked = [
            c.question
            for c in self.record.calls
            if c.look == Look.FIRST
            and c.shown
            and self.record.stands(c)
            and not any(self.record.is_stale(c, cover) for cover in c.covers)
        ]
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

    @property
    def _is_answered(self) -> bool:
        """Whether every column has its `vocabulary` answers, or rests."""
        resting = {cover for kind, _, cover in self.record.resting if kind == QuestionKind.VOCABULARY}
        return self.record.is_done(QuestionKind.VOCABULARY, {c.key for c in self.columns} - resting)

    def _change(self) -> Iterator[Question]:
        if not self._is_answered:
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
            "properties": {**_stated(self._settled_before()), **self._listed()},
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
                (name, {k: known.get(name, given.said).get(k) for k in _SAID})  # all of them, None where unsaid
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

    @property
    def tables(self) -> dict[tuple[str, str], list[Column]]:
        """Every table with all its columns, those that no question asks about included."""
        return dict(sorted(self._beside.items()))

    @property
    def words(self) -> list[Word]:
        """The words that `code` questions ask about."""
        return self._words

    def new_properties(self) -> Json:
        """By `<kind>.<name>`, the properties that the answers propose and the vocabulary does not have."""
        have = self._lists.ontology.classes if self._lists.ontology else {}
        found = self._settled_before()
        return {
            n: s
            for n, s in found.items()
            if n.partition(".")[2] not in getattr(have.get(n.partition(".")[0]), "attributes", ())
        }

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

    # ---- table

    @property
    def _is_compared(self) -> bool:
        """Whether every property and dispute has its `change` answers, or rests: a table is asked about only then."""
        candidates, disputes = self._candidates
        resting = {cover for kind, _, cover in self.record.resting if kind == QuestionKind.CHANGE}
        return self.record.is_done(QuestionKind.CHANGE, (candidates.keys() | {d.key for d in disputes}) - resting)

    def _table(self) -> Iterator[Question]:
        kind = QuestionKind.TABLE
        if self._lists.ontology is None or not (self._is_answered and self._is_compared):
            return
        lists: Json | None = None
        answered = self.record.answered.get((QuestionKind.VOCABULARY, Look.FIRST), {}).keys()
        for (source, table), columns in sorted(self._beside.items()):
            asked = {c.key for c in self.columns if (c.source, c.table) == (source, table)}
            if asked and not asked & answered:  # nothing is known of it: there is nothing to draft from
                continue
            if self._open(kind, table_key(columns)):
                lists = lists or self._mapping_lists()
                about = self._about[source]
                meta = {
                    "name": table,
                    "source": source,
                    "title": about.title,
                    "publisher": about.publisher,
                    "country": about.country,
                    "language": about.language,
                    "rows": columns[0].facts["rows"],
                }
                evidence = {"table": meta, "columns": [self._drafted(c) for c in columns]}
                yield self._ask(kind, (table_key(columns),), lists, evidence)

    def _drafted(self, column: Column) -> Json:
        """A column as a `table` question shows it: its profile, what a join says of it, and its settled meaning."""
        out = _cut(column.shown(self._settings.profile.commonest))
        said = [
            {"column": f"{r['of_table']}.{r['of_column']}", "relation": r["relation"]}
            for r in column.relations
            if r["relation"] != Relation.NEAR
        ]
        if said:
            out["equals"] = [*out.get("equals", []), *said]
            with_names(out)
        resting = {cover for kind, _, cover in self.record.resting if kind == QuestionKind.VOCABULARY}
        if column.key not in resting and (side := self._side(column, Look.FIRST)) is not None:
            found = {
                "meaning": side.meaning,
                "properties": [name for name, _ in self.meant(column)],
                "decided_by": side.decided_by,
                "about": side.about,
            }
            out["proposed"] = {k: v for k, v in found.items() if v}
        return out

    def _mapping_lists(self) -> Json:
        """Every kind with its properties, listed or settled since, and the codes of every list of terms: all that a
        mapping can name."""
        ontology = self._lists.ontology
        assert ontology is not None
        properties: dict[str, dict[str, Json]] = {
            kind: {name: self._property(said) for name, said in holder.attributes.items()}
            for kind, holder in ontology.classes.items()
        }
        for name, said in self._settled_before().items():
            kind, _, short = name.partition(".")
            if kind in self._lists.kinds:
                new = {k: said[k] for k in ("label", "definition", "type", "unit") if said.get(k)}
                if said.get("terms"):
                    new["list"] = said["terms"]
                properties.setdefault(kind, {}).setdefault(short, new)
        return {
            "kinds": dict(self._lists.kinds),
            "properties": properties,
            "terms": {name: list(enum.permissible_values) for name, enum in ontology.enums.items()},
            "key_spaces": list(self._lists.key_spaces),
            "judgement": {name: sorted(found) for name in ontology.enums if (found := ontology.judgements(name))},
        }

    def _property(self, said: Property) -> Json:
        ontology = self._lists.ontology
        assert ontology is not None
        held = ontology.value_type(said)
        out: Json = {"definition": said.description, "type": held}
        range_ = said.range or ontology.default_range
        if held == ValueType.TERM:
            out["list"] = range_
        if held == ValueType.RELATION:
            out["to"] = range_
        if said.unit is not None:
            out["unit"] = said.unit.ucum_code
        ours = said.annotations
        out |= {k: v for k, v in (("applies", ours.applies), ("of", ours.of)) if v is not None}
        return out

    def mapped(self, source: str, table: str) -> tuple[TableMapping, dict[str, str]] | None:
        """What both looks say alike of a table's mapping, with the SQL of its queries. None while a look has not
        answered, where they differ on the table's facts, and until the first look's words are judged clean."""
        if (found := self.drafted(source, table)) is None:
            return None
        key = table_key(self._beside[source, table])
        call, _ = self.record.answered[QuestionKind.TABLE, Look.FIRST][key]
        return found if self.is_worded(_prose(call)) else None

    def drafted(self, source: str, table: str) -> tuple[TableMapping, dict[str, str]] | None:
        """`mapped` whatever its words say: what the codes of a table are asked about."""
        columns = self._beside.get((source, table))
        if columns is None or not self.record.is_done(QuestionKind.TABLE, [table_key(columns)]):
            return None
        found: list[tuple[TableMapping, dict[str, str]]] = []
        for look in self.record.looks(QuestionKind.TABLE):
            call, _ = self.record.answered[QuestionKind.TABLE, look][table_key(columns)]
            found.append(mapping_of(table, call.answer or {}))
        if len(found) == 1:
            return found[0]
        stored = {c.name: str(c.facts["type"]) for c in self._beside[source, table]}
        return _agreed(found[0], found[1], stored, {c.name: _cells(c) for c in columns})

    # ---- code

    @cached_property
    def _words(self) -> list[Word]:
        """The words of every column that a mapped table says holds terms of a list, the commonest first. A column that
        a query gives is not a stored one: nothing was profiled of it, and it has none here."""
        ontology = self._lists.ontology
        if ontology is None:
            return []
        out: dict[str, Word] = {}
        for (source, table), columns in sorted(self._beside.items()):
            if (found := self.drafted(source, table)) is None:
                continue
            stored = {c.name: c for c in columns}
            for block in (b for b in found[0].blocks if b.query is None):
                of_kind = ontology.classes.get(block.record.kind)
                for name, row in block.columns.items():
                    if row.by is None or of_kind is None or name not in stored:
                        continue
                    ranges = (of_kind.attributes[p].range for p in row.is_ if p in of_kind.attributes)
                    listed = next((r for r in ranges if r is not None and r in ontology.enums), None)
                    if listed is None:
                        continue
                    for value, label, count in _said_words(stored[name], row.split):
                        if not _is_nothing(value, row.nothing):
                            word = Word(stored[name], listed, value, label, count)
                            out[word.key] = word
        return [*out.values(), *self._gap_words(out.values())]

    def _gap_words(self, profiled: Iterable[Word]) -> Iterator[Word]:
        """The words that the gaps name and no profile gave: of query results, of `names` columns, and the rarer ones.
        The commonest of a column first, as many as one question holds: the next come when those have their rows."""
        have = {(w.column.source, w.column.table, w.column.name, w.vocabulary, w.value) for w in profiled}
        taken: dict[tuple[str, str, str, str], int] = {}
        for gap in sorted(self._gaps, key=lambda g: (g.source, g.table, str(g.column), -g.count, str(g.value))):
            assert gap.column is not None and gap.value is not None and gap.vocabulary is not None
            at = gap.source, gap.table, gap.column, gap.vocabulary
            if (*at, gap.value) in have or gap.source not in self._about:
                continue
            beside = self._beside.get((gap.source, gap.table), [])
            column = next((c for c in beside if c.name == gap.column), None) or _unprofiled(*at[:3])
            if column.facts["names_people"]:
                continue
            label = next((v.label for v in column.values if v.value == gap.value), None)
            word = Word(column, gap.vocabulary, gap.value, label, gap.count)
            if self._open(QuestionKind.CODE, word.key):  # what is answered or waits takes no other's place
                taken[at] = taken.get(at, 0) + 1
                if taken[at] > self._settings.size.values:
                    continue
            yield word

    def _code(self) -> Iterator[Question]:
        kind = QuestionKind.CODE
        ontology = self._lists.ontology
        waiting: dict[tuple[str, str], list[Word]] = {}  # by column and list
        for word in self._words:
            if self._open(kind, word.key):
                waiting.setdefault((word.column.key, word.vocabulary), []).append(word)
        for words in waiting.values():
            assert ontology is not None
            column, listed = words[0].column, words[0].vocabulary
            if listed.startswith(PROPERTIES_OF):  # a word of a `names` column names a property
                holder = ontology.classes[listed.removeprefix(PROPERTIES_OF)]
                terms = {name: said.description or name for name, said in holder.attributes.items()}
                judged: list[str] = []
            else:
                terms = {
                    code: "; ".join(w for w in (term.title, term.description) if w)
                    for code, term in ontology.enums[listed].permissible_values.items()
                }
                judged = sorted(ontology.judgements(listed))
            said = _cut(column.shown(self._settings.profile.commonest))
            beside = {k: said[k] for k in ("name", "alias", "description", "type", "unit") if k in said}
            about = self._about[column.source]
            meta = {
                "name": column.table,
                "title": about.title,
                "publisher": about.publisher,
                "country": about.country,
                "language": about.language,
                "columns": [c.name for c in self._beside.get((column.source, column.table), [column])],
            }
            for some in batched(words, self._settings.size.values):
                values = {
                    f"v{n}": {
                        "value": w.value,
                        "rows": w.count,
                        **({"label": w.label[:_TEXT_SHOWN]} if w.label else {}),
                    }
                    for n, w in enumerate(some, 1)
                }
                evidence = {"table": meta, "column": beside, "values": values}
                lists = {"list": listed, "terms": terms, "judgement": judged}
                yield self._ask(kind, (w.key for w in some), lists, evidence)

    def coded(self, source: str, table: str) -> list[Coded]:
        """The words of a table that every look judged alike, once the first look's words are judged clean."""
        out: list[Coded] = []
        for word in self._words:
            if (word.column.source, word.column.table) != (source, table):
                continue
            found = self.judged(word)
            if not found or found[0] is None or len({_judgement(r) for r in found}) > 1:
                continue
            first, n = self.record.answered[QuestionKind.CODE, Look.FIRST][word.key]
            if self.is_worded(_word_prose(first, n)):
                out.append(found[0])
        return out

    def judged(self, word: Word) -> list[Coded | None]:
        """What each look in turn says a word is, None where one did not understand it; empty until all have
        answered."""
        if not self.record.is_done(QuestionKind.CODE, [word.key]):
            return []
        found: list[Coded | None] = []
        for look in self.record.looks(QuestionKind.CODE):
            call, n = self.record.answered[QuestionKind.CODE, look][word.key]
            value = (call.shown or {})["evidence"]["values"][f"v{n + 1}"]["value"]
            rows = code_rows(call.question, call.answer or {})
            found.append(next((r for r in rows if r.value == value), None))
        return found

    # ---- wording

    @cached_property
    def _texts(self) -> dict[str, str]:
        """By what it is known by, each text of ours in the first look's answers that may be published."""
        calls: dict[str, Call] = {}
        for kind in (QuestionKind.CHANGE, QuestionKind.TABLE, QuestionKind.CODE):
            calls |= {call.id: call for call, _ in self.record.answered.get((kind, Look.FIRST), {}).values()}
        return {_text_key(text): text for call in calls.values() for text in _prose(call)}

    @property
    def differing(self) -> int:
        """The tables whose looks have answered and differ on the facts: nothing of them is used until their evidence
        changes."""
        return sum(
            self.record.is_done(QuestionKind.TABLE, [table_key(columns)]) and self.drafted(*at) is None
            for at, columns in self._beside.items()
        )

    @property
    def claiming(self) -> int:
        """The texts of ours that a look at `wording` found a claim in: what rests on one is not used."""
        found: set[str] = set()
        for look in self.record.looks(QuestionKind.WORDING):
            for key, (call, n) in self.record.answered.get((QuestionKind.WORDING, look), {}).items():
                if key in self._texts and _says_claim(call, n):
                    found.add(key)
        return len(found)

    def is_worded(self, texts: Iterable[str]) -> bool:
        """Whether every look at `wording` has judged each of `texts` and found no claim in it. What our filter of
        words lets through waits for this (`wording.py`)."""
        for look in self.record.looks(QuestionKind.WORDING):
            judged = self.record.answered.get((QuestionKind.WORDING, look), {})
            for text in texts:
                if (found := judged.get(_text_key(text))) is None:
                    return False
                if _says_claim(*found):
                    return False
        return True

    def _wording(self) -> Iterator[Question]:
        kind = QuestionKind.WORDING
        waiting = sorted((key, text) for key, text in self._texts.items() if self._open(kind, key))
        for some in batched(waiting, self._settings.size.values):
            evidence = {"texts": {f"t{n}": text for n, (_, text) in enumerate(some, 1)}}
            yield self._ask(kind, (key for key, _ in some), {}, evidence)


def _says_claim(call: Call, n: int) -> bool:
    return next(r["claims"] for r in (call.answer or {})["texts"] if r["text"] == f"t{n + 1}")


def _word_prose(call: Call, n: int) -> list[str]:
    """The texts of ours that a `code` answer gives one word: its reason, and those of the term it defines for it."""
    answer = call.answer or {}
    row = next(r for r in answer["values"] if r["value"] == f"v{n + 1}")
    terms = [t for t in answer["new_terms"] if t["code"] == row["term"]]
    return [said[k] for said in (row, *terms) for k in _PROSE if isinstance(said.get(k), str) and said[k].strip()]


def _judgement(row: Coded | None) -> tuple[str | None, str, bool] | None:
    """What two looks must say alike of a word."""
    return None if row is None else (row.term, row.vocabulary, row.is_new)


def _not_understood(calls: Sequence[Call]) -> set[str]:
    """The columns that a `vocabulary` answer did not understand."""
    out: set[str] = set()
    for call in calls:
        if call.kind != QuestionKind.VOCABULARY or call.state != CallState.ANSWERED:
            continue
        said = {r["column"]: r["meaning"] for r in (call.answer or {}).get("columns", ())}
        out |= {c for n, c in enumerate(call.covers) if said.get(f"c{n + 1}") == Meaning.NOT_UNDERSTOOD}
    return out


def can_fit(facts: Mapping[str, Any], said: Mapping[str, Any]) -> bool:
    """Whether a column, by its stored type and unit, can hold what a property is."""
    held, wanted = str(facts["type"]), said.get("type")
    is_binary = "binary" in held or GEOMETRY_TYPE in held
    if wanted == ValueType.GEOMETRY or is_binary:
        return wanted == ValueType.GEOMETRY and is_binary
    is_number = held.startswith(("int", "uint", "float", "double", "halffloat", "decimal"))
    is_text = "string" in held
    if wanted in (ValueType.QUANTITY, ValueType.COUNT):
        if not (is_number or (is_text and facts["low"] is not None)):
            return False
        word, unit = facts["unit"], said.get("unit")
        return not (word and unit) or can_convert(word, unit)
    if wanted == ValueType.TIME:
        is_temporal = held.startswith(("date", "time"))
        return is_temporal or is_number or any("9" in s for s in facts["shapes"] or ())
    if wanted == ValueType.FLAG:
        return held == "bool" or bool(facts.get("is_coded"))
    if wanted in (ValueType.NAME, ValueType.TEXT):
        return is_text
    return True  # a term or a relation is named by a word or a number


def _text_key(text: str) -> str:
    return params_hash([QuestionKind.WORDING, text])


def _prose(call: Call) -> list[str]:
    """The texts of an answer that are our words: its reasons, labels and definitions, and those of the candidates that
    a `change` question showed, which other answers wrote."""
    out: dict[str, None] = {}

    def walk(said: object) -> None:
        if isinstance(said, Mapping):
            for key, value in cast("Mapping[str, object]", said).items():
                if key in _PROSE and isinstance(value, str) and value.strip():
                    out[value] = None
                else:
                    walk(value)
        elif isinstance(said, list):
            for each in cast("list[object]", said):
                walk(each)

    walk(call.answer)
    if call.kind == QuestionKind.CHANGE:
        walk((call.shown or {})["evidence"]["candidates"])
    return list(out)


def _unprofiled(source: str, table: str, name: str) -> Column:
    """A column of a query's result: nothing was profiled of it."""
    facts = dict.fromkeys(("type", "alias", "description", "unit", "low", "high", "shapes", "words", "separator"))
    return Column(source, table, name, {**facts, "rows": 0, "count": 0, "distinct": 0, "names_people": False})


# ---- where two looks at a table differ


def _facts(table: TableMapping) -> tuple[object, ...]:
    """What two looks must say alike of a table for anything of it to be used."""
    said = [primary(name) if name else None for name in (table.lang, table.country)]
    return (*said, table.aside == Aside.OUT_OF_SCOPE)


def _key(block: Block, stored: Mapping[str, str]) -> list[str]:
    """The key of a block, a stored column by its own name however a look wrote it."""
    names = {name.lower(): name for name in stored}
    return [names.get(k.lower(), k) for k in block.record.key]


def _identity(block: Block, queries: Mapping[str, str], stored: Mapping[str, str]) -> str:
    """What two blocks must say alike to be one: what identifies or counts, and of a block with a query what it says
    of which columns too."""
    record = block.record
    said: Json = {"kind": record.kind, "key_space": record.key_space, "compiles": record.compiles}
    said["key"] = _key(block, stored)
    if block.query is not None:
        said["query"] = parsed_query(queries[block.query])
        said["columns"] = {name: _row_said(row) for name, row in block.columns.items()}
        said["constant"] = block.constant
    return params_hash(said)


def _stated(properties: Json) -> Json:
    """What a question shows of new properties: of each, only what is said of it."""
    return {name: {k: v for k, v in said.items() if v is not None} for name, said in properties.items()}


def _said_words(column: Column, split: str | None) -> list[tuple[str, str | None, int]]:
    """The words of a column's values with their labels and rows, the commonest first: each value, or where a cell
    holds a list, each piece once, with the rows of every value that holds it. The values are those that the profile
    holds, which of a column with many are the commonest ones only."""
    if split is None:
        return [(v.value, v.label, v.count) for v in column.values]
    rows: dict[str, int] = {}
    for pieces, value in zip(cut([v.value for v in column.values], split) or [], column.values, strict=False):
        for piece in dict.fromkeys(pieces):
            rows[piece] = rows.get(piece, 0) + value.count
    labels = {v.value: v.label for v in column.values}
    return [(piece, labels.get(piece), count) for piece, count in sorted(rows.items(), key=lambda r: (-r[1], r[0]))]


def _cells(column: Column) -> list[str]:
    """What the profile holds of a column's cells, to try a pattern on: the values, which of a column with many are
    the commonest only. Where it holds the items of lists in place of the cells, they are joined again by its mark,
    with and without a space."""
    values = [v.value for v in column.values]
    mark = column.facts.get("separator")
    return [mark.join(values), f"{mark} ".join(values)] if mark and values else values


def _alike(mine: ColumnRow, theirs: ColumnRow, values: Sequence[str]) -> bool:
    """Whether two looks say the same of a column. Two `split` patterns are the same where they cut each of `values`
    into the same pieces, and at least one of them into more than one."""
    if mine.split and theirs.split and mine.split != theirs.split:
        first, second = cut(values, mine.split), cut(values, theirs.split)
        is_tried = first is not None and second is not None
        if is_tried and first == second and any(len(pieces) > 1 for pieces in first or []):
            theirs = theirs.model_copy(update={"split": mine.split})
    return _row_said(mine) == _row_said(theirs)


def _row_said(row: ColumnRow) -> Json:
    out = row.model_dump(mode="json", by_alias=True)
    out["nothing"] = sorted(map(str, row.nothing))
    return out


def _reads(blocks: Sequence[Block], queries: Mapping[str, str], stored: Mapping[str, str]) -> set[str]:
    """The stored columns that the blocks read."""
    found: set[str] = set()
    with no_rows(list(stored.items())) as (con, _):
        for block in blocks:
            if block.query is None:
                of = {r.of for r in block.columns.values() if r.of is not None}
                found |= {c.lower() for c in {*block.columns, *block.record.key, *of}}
            else:
                found |= query_reads(con, queries[block.query])
    return {name for name in stored if name.lower() in found}


def _agreed(
    first: tuple[TableMapping, dict[str, str]],
    second: tuple[TableMapping, dict[str, str]],
    stored: Mapping[str, str],
    values: Mapping[str, Sequence[str]],
) -> tuple[TableMapping, dict[str, str]] | None:
    """Of the first look's mapping of a table, what the second says too, and where they differ on a matter that neither
    identifies nor counts, what claims least. A column that they say something else of is set aside as not understood,
    as is one that hangs on such a column, or that only a block reads that is left out. `stored` is the type of each
    column of the table, and `values` what the profile holds of each, by which two `split` patterns are compared; the
    first look's is kept. None where they differ on the table's facts, or on the first block with no query of either."""
    table, queries = first
    if _facts(table) != _facts(second[0]):
        return None
    others: dict[str, list[Block]] = {}
    for block in second[0].blocks:
        others.setdefault(_identity(block, second[1], stored), []).append(block)
    pairs: list[tuple[Block, Block]] = []
    left_out: list[Block] = []
    for block in table.blocks:
        # two blocks of one identity are told apart by their place among them
        if found := others.get(_identity(block, queries, stored)):
            pairs.append((block, found.pop(0)))
        else:
            left_out.append(block)
    unmatched = [b for some in others.values() for b in some]
    for blocks, missed in ((table.blocks, left_out), (second[0].blocks, unmatched)):
        main = next((b for b in blocks if b.query is None), None)
        if main is not None and any(b is main for b in missed):
            return None
    differ = _reads(left_out, queries, stored)
    differ -= _reads([mine for mine, _ in pairs], queries, stored)
    kept: list[tuple[Block, dict[str, ColumnRow]]] = []
    for block, other in pairs:
        if block.query is None:
            names = block.columns.keys() | other.columns.keys()
            mine, theirs = block.columns, other.columns
            differ |= {
                n
                for n in names
                if n not in mine or n not in theirs or not _alike(mine[n], theirs[n], values.get(n, []))
            }
        claimed = block.model_dump(by_alias=True)
        claimed["record"] |= {"key": _key(block, stored), "lists": block.record.lists and other.record.lists}
        claimed["point_is"] = block.point_is if block.point_is == other.point_is else None
        claimed["constant"] = {p: v for p, v in block.constant.items() if other.constant.get(p) == v}
        kept.append((Block.model_validate(claimed), dict(block.columns)))
    while True:  # a part, a label or a namer of a column that is left out says nothing without it
        hanging = {
            name
            for block, _ in kept
            for name, row in block.columns.items()
            if name not in differ and {row.with_, row.names, row.of} & differ
        }
        if not hanging:
            break
        differ |= hanging
    blocks = [
        Block.model_validate(dict(b) | {"columns": {n: r for n, r in columns.items() if n not in differ}})
        for b, columns in kept
    ]
    aside = table.aside
    if isinstance(aside, dict):
        # one look sets aside what the other gives a row
        theirs_aside = second[0].aside if isinstance(second[0].aside, dict) else {}
        differ |= aside.keys() ^ theirs_aside.keys()
        aside = {n: why for n, why in aside.items() if n not in differ}
        aside |= {n: Aside.NOT_UNDERSTOOD for n in differ}
    said = dict(table) | {"blocks": blocks, "aside": aside}
    for name in ("distance_m", "copied_m"):  # 0 is null
        said[name] = (getattr(table, name) or None) if getattr(table, name) == getattr(second[0], name) else None
    used = {b.query for b in blocks}
    return TableMapping.model_validate(said), {name: sql for name, sql in queries.items() if name in used}
