"""What the answers on record give the engine: the proposals of what two looks say alike, and how often each author is
right where a person has written the same thing (`openspec/changes/unify-layer`, task 2.3c).

An author is a provider, a model, a look and a version of a question. A proposal is the first look's, which the second
confirms. An author's precision is measured on the person's mappings: what its columns state (`score`) and its
rows of words.
"""

from __future__ import annotations

import json
from collections.abc import Collection, Iterator, Mapping
from dataclasses import dataclass
from functools import cache, partial
from pathlib import Path
from typing import Any

from minetl.contracts.types import ChangeOperation, MappingOrigin
from minetl.unify.calls import Call
from minetl.unify.changes import property_subject, term_subject
from minetl.unify.columns import table_key
from minetl.unify.mapping import FILE, ColumnRow, SourceMapping, TableMapping, load_mapping
from minetl.unify.model import FLAGS, GEOMETRY_TYPE, NAME_TYPE, WHOLE
from minetl.unify.names import Aside, CodeMeaning, Look, QuestionKind, ValueType, Verdict
from minetl.unify.opening import Opening
from minetl.unify.parts import Json
from minetl.unify.questions import VERSIONS, Coded, code_rows, mapping_of
from minetl.unify.score import Judge, Judged, verdicts
from minetl.unify.trial import REASON_LENGTH, Proposal

# The fewest scored answers that give an author a precision: with all of 59 right, a proposer that is right less often
# than `trial.PRECISION` (0.95) would have got there less than one time in twenty (0.95 ** 59 < 0.05).
MIN_SCORED = 59
# the range of a property by its type; a term's is its list, and a relation's kind is not said by an answer
_RANGES: Mapping[ValueType, str] = {
    ValueType.NAME: NAME_TYPE,
    ValueType.TEXT: "string",
    ValueType.QUANTITY: "decimal",
    ValueType.COUNT: WHOLE,
    ValueType.FLAG: FLAGS,
    ValueType.TIME: "date",
    ValueType.GEOMETRY: GEOMETRY_TYPE,
}


@dataclass(frozen=True)
class Agreed:
    proposals: list[Proposal]  # by operation and subject
    differing: int  # tables by their facts, columns and words that the looks say differently: nothing is proposed
    unsayable: int  # agreed, and no proposal can hold it: a query, or a property with no list or kind to range over
    sources: frozenset[str]  # of the proposals about what no person has said: the bar decides these
    queries: Mapping[str, int]  # by `source:table`, the queries that a draft needs and no proposal can hold
    unsaid: frozenset[str]  # `source:table.column` of each column that a proposal is about and no person has said


@dataclass(frozen=True)
class Score:
    right: int
    scored: int


def author(call: Call) -> str:
    return f"{call.provider}:{call.model}/{call.look}/{call.kind}:{VERSIONS[call.kind]}"


def _text(said: object) -> str:
    return json.dumps(said, sort_keys=True, ensure_ascii=False)


def _persons(catalog: Path, source: str) -> SourceMapping | None:
    return load_mapping(catalog, source) if (catalog / "mappings" / source / FILE).is_file() else None


def _rows(table: TableMapping) -> Iterator[tuple[str, str, ColumnRow]]:
    """The kind, column and row of each block of stored columns."""
    for block in table.blocks:
        if block.query is None:
            yield from ((block.record.kind, name, row) for name, row in block.columns.items())


def _words_of(mapping: SourceMapping, table: str, column: str, value: str, vocabulary: str) -> list[str | None]:
    """The terms that a person says a word of a column is, of one list or of none."""
    held = mapping.tables.get(table)
    if held is None:
        return []
    stems = {stem for _, name, row in _rows(held) if name == column for stem in row.codes}
    return [
        code.term
        for stem in sorted(stems)
        for code in mapping.codes[stem]
        if code.value.casefold() == value.casefold() and code.vocabulary in (vocabulary, None)
    ]


def _said_of(table: TableMapping | None, column: str) -> bool:
    """Whether a person has said what a column means, or that it means nothing."""
    if table is None:
        return False
    aside = table.aside
    if not isinstance(aside, dict):
        return True
    return aside.get(column, Aside.NOT_UNDERSTOOD) != Aside.NOT_UNDERSTOOD or any(
        name == column for _, name, _ in _rows(table)
    )


class _Found:
    """The proposals as they are made, and what the adds rest on."""

    def __init__(self, opening: Opening, catalog: Path) -> None:
        self.opening = opening
        self.persons = cache(partial(_persons, catalog))  # read once a source
        self.proposals: list[Proposal] = []
        self.sources: set[str] = set()
        self.unsaid: set[str] = set()
        self.differing = opening.differing
        self.unsayable = 0
        self.queries: dict[str, int] = {}
        # by the name of a new property: the calls and columns that name it, and the first reason
        self.named: dict[str, tuple[set[str], set[tuple[str, str, str]], str, Call]] = {}

    def propose(
        self,
        operation: ChangeOperation,
        subject: str,
        after: object,
        why: str,
        evidence: object,
        by: Call,
        profile: str | None,
        source: str | None,
        column: str | None = None,
    ) -> None:
        """One proposal; `source` is named where no person has said this, and its `column` where it is of one."""
        self.proposals.append(
            Proposal(
                operation=operation,
                subject=subject,
                after=_text(after),
                reason=why[:REASON_LENGTH],
                evidence=_text(evidence),
                origin=MappingOrigin.INFERRED,
                author=author(by),
                profile=profile,
            )
        )
        if source is not None:
            self.sources.add(source)
            if column is not None:
                self.unsaid.add(column)

    def _calls(self, kind: QuestionKind, cover: str) -> list[tuple[Call, int]]:
        record = self.opening.record
        return [record.answered[kind, look][cover] for look in record.looks(kind)]

    def table(self, source: str, name: str) -> None:
        columns = self.opening.tables[source, name]
        if (found := self.opening.mapped(source, name)) is None:
            return
        table = found[0]
        looks = self._calls(QuestionKind.TABLE, table_key(columns))
        drafts = [mapping_of(name, call.answer or {})[0] for call, _ in looks]
        said = {column for draft in drafts for _, column, _ in _rows(draft)}
        self.differing += len(said - {column for _, column, _ in _rows(table)})
        first = looks[0][0]
        ids = [call.id for call, _ in looks]
        answer = first.answer or {}
        whys = {row["column"]: row for block in answer["blocks"] for row in block["columns"]}
        person = self.persons(source)
        held = None if person is None else person.tables.get(name)
        stored = [b for b in table.blocks if b.query is None]
        if queried := len(table.blocks) - len(stored):
            self.unsayable += queried
            self.queries[f"{source}:{name}"] = queried
        if table.blocks and not stored:
            return
        # One block's columns are proposed one by one. A column of several blocks may mean another thing in each, which
        # no row of one column can say, so their columns stay in the table's facts.
        single = len(stored) == 1
        blocks = [b.model_copy(update={"columns": {}}) if single else b for b in stored]
        facts = table.model_copy(update={"blocks": blocks})
        self.propose(
            ChangeOperation.MAP,
            f"{source}:{name}",
            facts.model_dump(mode="json", by_alias=True, exclude_defaults=True),
            answer["why"],
            {"calls": ids, "rows": columns[0].facts["rows"]},
            first,
            table_key(columns),
            source if held is None else None,
        )
        by_name = {c.name: c for c in columns}
        for _, column, row in _rows(table):
            for property_ in row.is_:
                self._names(f"{stored[0].record.kind}.{property_}", ids, (source, name, column), whys[column], first)
            if not single or column not in by_name:
                continue
            self.propose(
                ChangeOperation.MAP,
                f"{source}:{name}.{column}",
                row.model_dump(mode="json", by_alias=True, exclude_defaults=True),
                whys[column]["why"],
                {"calls": ids, "rests_on": whys[column]["rests_on"], "rows": by_name[column].facts["count"]},
                first,
                by_name[column].key,
                None if _said_of(held, column) else source,
                f"{source}:{name}.{column}",
            )

    def _names(
        self, name: str, ids: list[str], column: tuple[str, str, str], said: Mapping[str, Any], by: Call
    ) -> None:
        calls, columns, _, _ = self.named.setdefault(name, (set(), set(), said["why"], by))
        calls.update(ids)
        columns.add(column)

    def words(self) -> None:
        agreed: dict[tuple[str, str], dict[tuple[str, str, str], Any]] = {}
        terms: dict[str, tuple[set[str], set[tuple[str, str, str]], Any, str, Call]] = {}
        for word in self.opening.words:
            source, name, column = word.column.source, word.column.table, word.column.name
            judged = self.opening.judged(word)
            if not judged:
                continue
            if (source, name) not in agreed:
                rows = self.opening.coded(source, name)
                agreed[source, name] = {(r.column, r.value, r.vocabulary): r for r in rows}
            row = agreed[source, name].get((column, word.value, word.vocabulary))
            if row is None:  # one that waits for its words to be judged is no difference
                said = {None if r is None else (r.term, r.vocabulary, r.is_new) for r in judged}
                self.differing += len(said) > 1
                continue
            looks = self._calls(QuestionKind.CODE, word.key)
            first, n = looks[0]
            answer = first.answer or {}
            given = next(v for v in answer["values"] if v["value"] == f"v{n + 1}")
            ids = [call.id for call, _ in looks]
            person = self.persons(source)
            is_said = person is not None and bool(_words_of(person, name, column, word.value, row.vocabulary))
            self.propose(
                ChangeOperation.MAP,
                f"{source}:{name}.{column}={word.value}",
                {"term": row.term, "vocabulary": row.vocabulary},
                given["why"],
                {"calls": ids, "rests_on": given["rests_on"], "rows": word.count},
                first,
                word.column.key,
                None if is_said else source,
                f"{source}:{name}.{column}",
            )
            if row.is_new and row.term is not None:
                new = next(t for t in answer["new_terms"] if t["code"] == row.term)
                subject = term_subject(row.vocabulary, row.term)
                calls, columns, _, _, _ = terms.setdefault(subject, (set(), set(), new, new["why"], first))
                calls.update(ids)
                columns.add((source, name, column))
        for subject, (calls, columns, new, why, by) in terms.items():
            after = {"title": new["label"], "description": new["definition"]}
            self._add(subject, after, why, calls, columns, by)

    def properties(self) -> None:
        for name, said in self.opening.new_properties().items():
            if name not in self.named:
                continue  # no mapping names it: nothing would use it
            range_ = said.get("terms") if said["type"] == ValueType.TERM else _RANGES.get(ValueType(said["type"]))
            if range_ is None:
                self.unsayable += 1
                continue
            if not self.opening.is_worded([said["label"], said["definition"]]):
                continue
            after: dict[str, Any] = {"title": said["label"], "description": said["definition"], "range": range_}
            if said["unit"]:
                after["unit"] = {"ucum_code": said["unit"]}
            calls, columns, why, by = self.named[name]
            kind, _, short = name.partition(".")
            self._add(property_subject(kind, short), after, why, calls, columns, by)

    def _add(
        self, subject: str, after: object, why: str, calls: set[str], columns: set[tuple[str, str, str]], by: Call
    ) -> None:
        sources = {source for source, _, _ in columns}
        evidence = {"calls": sorted(calls), "columns": len(columns), "sources": len(sources)}
        self.propose(ChangeOperation.ADD, subject, after, why, evidence, by, None, None)
        self.sources |= sources
        self.unsaid |= {f"{source}:{table}.{column}" for source, table, column in columns}


def agreed(opening: Opening, catalog: Path) -> Agreed:
    """A proposal for the facts of each table, for each column's row and each word's that both looks say alike, and an
    `add` for each property and term that they name and the vocabulary does not have."""
    found = _Found(opening, catalog)
    for source, name in opening.tables:
        found.table(source, name)
    found.words()
    found.properties()
    proposals = sorted(found.proposals, key=lambda p: (p.operation, p.subject))
    sources, unsaid = frozenset(found.sources), frozenset(found.unsaid)
    return Agreed(proposals, found.differing, found.unsayable, sources, found.queries, unsaid)


# ---- precision


def _code_word(opening: Opening, key: str, look: Look, value: str) -> Coded | None:
    """What one look's `code` answer says a word is, where it judged it."""
    answered = opening.record.answered.get((QuestionKind.CODE, look), {})
    if key not in answered:
        return None
    call = answered[key][0]
    said: Json = call.answer or {}
    return next((r for r in code_rows(call.question, said) if r.value == value), None)


def _drafts(
    opening: Opening, source: str, name: str
) -> dict[str, tuple[Call, TableMapping, dict[str, str], list[Coded]]]:
    """By look, its answer on a table: the mapping it drafts, with the words that it judged of it."""
    out: dict[str, tuple[Call, TableMapping, dict[str, str], list[Coded]]] = {}
    key = table_key(opening.tables[source, name])
    for look in opening.record.looks(QuestionKind.TABLE):
        if (at := opening.record.answered.get((QuestionKind.TABLE, look), {}).get(key)) is None:
            continue
        draft, queries = mapping_of(name, at[0].answer or {})
        words = [
            found
            for word in opening.words
            if (word.column.source, word.column.table) == (source, name)
            and (found := _code_word(opening, word.key, look, word.value)) is not None
        ]
        out[str(look)] = at[0], draft, queries, words
    return out


def scores(opening: Opening, judge: Judge, left_out: Collection[str] = ()) -> dict[str, Score]:
    """By author, the columns and words that can be judged by a person's mapping, and how many are right. No answer
    about what `left_out` names counts, a source or one of its columns: give it the columns of what the figure is to
    decide (`Agreed.unsaid`).

    A column counts where a draft gives it a meaning and `Judge.judge` has a verdict: a column that it sets aside, and
    one that is unscored, is in neither number. A word is right when a person's code row for it gives the same term,
    or none as it does."""
    counted: dict[str, list[int]] = {}
    record = opening.record

    def count(call: Call, is_right: bool) -> None:
        of = counted.setdefault(author(call), [0, 0])
        of[0] += is_right
        of[1] += 1

    for source, name in opening.tables:
        if source in left_out:
            continue
        for call, draft, queries, words in _drafts(opening, source, name).values():
            for column, found in judge.judge(source, name, draft, queries, words).items():
                is_scored = found.is_row and found.verdict != Verdict.UNSCORED
                if is_scored and f"{source}:{name}.{column}" not in left_out:
                    count(call, found.verdict == Verdict.RIGHT)
    for word in opening.words:
        source = word.column.source
        if source in left_out or f"{source}:{word.column.table}.{word.column.name}" in left_out:
            continue
        if (person := judge.persons(source)) is None:
            continue
        theirs_ = _words_of(person, word.column.table, word.column.name, word.value, word.vocabulary)
        if not theirs_:
            continue
        for look in record.looks(QuestionKind.CODE):
            if (at := record.answered.get((QuestionKind.CODE, look), {}).get(word.key)) is None:
                continue
            call, n = at
            given = next(v for v in (call.answer or {})["values"] if v["value"] == f"v{n + 1}")
            if given["meaning"] != CodeMeaning.NOT_UNDERSTOOD:
                count(call, given["term"] in theirs_)
    return {name: Score(right, total) for name, (right, total) in sorted(counted.items())}


FACTS = ("kind", "key", "key space")  # of a table's first block with no query, else its first
AGREED = "agreed"  # beside the looks: what they agree on


def _main_facts(table: TableMapping) -> tuple[object, ...] | None:
    if not table.blocks:
        return None
    record = next((b for b in table.blocks if b.query is None), table.blocks[0]).record
    return record.kind, sorted(k.lower() for k in record.key), record.key_space


@dataclass
class Shares:
    """What a run's drafts hold true, of each look and of what they agree on (`AGREED`)."""

    facts: dict[tuple[str, str], list[int]]  # by fact and who: right, and scored
    columns: dict[str, dict[tuple[str, str, str], Judged]]  # by who, the verdict on each column
    tables: list[int]  # those with an agreed mapping, of those that every look drafted
    notes: list[str]  # what a person mapped and nothing is judged by


def shares(opening: Opening, judge: Judge) -> Shares:
    out = Shares({}, {}, [0, 0], [])
    looks = opening.record.looks(QuestionKind.TABLE)
    for source, name in opening.tables:
        drafts = _drafts(opening, source, name)
        made = {who: (draft, queries, words) for who, (_, draft, queries, words) in drafts.items()}
        if len(drafts) == len(looks):
            found = opening.drafted(source, name)
            out.tables[0] += found is not None
            out.tables[1] += 1
            if found is not None:
                made[AGREED] = *found, opening.coded(source, name)
        if (person := judge.persons(source)) is None:
            continue
        held = person.tables.get(name)
        theirs = None if held is None else _main_facts(held)
        for who, (draft, queries, words) in made.items():
            if theirs is not None:
                mine = _main_facts(draft) or (None,) * len(FACTS)
                for what, said, true in zip(FACTS, mine, theirs, strict=True):
                    of = out.facts.setdefault((what, who), [0, 0])
                    of[0] += said == true
                    of[1] += 1
            for column, judged in judge.judge(source, name, draft, queries, words).items():
                out.columns.setdefault(who, {})[source, name, column] = judged
    out.notes.extend(judge.notes)
    return out


def share_lines(found: Shares) -> list[str]:
    """`shares` in words: of each look, and then of what they agree on, the facts and the columns."""
    out: list[str] = []
    every = {who for _, who in found.facts} | found.columns.keys()
    for who in [*sorted(every - {AGREED}), *([AGREED] if AGREED in every else [])]:
        named = who if who == AGREED else f"{who} look"
        if facts := [
            f"{w} {found.facts[w, who][0]} of {found.facts[w, who][1]}" for w in FACTS if (w, who) in found.facts
        ]:
            out.append(f"facts, {named}: {', '.join(facts)}")
        if columns := found.columns.get(who):
            for is_row, what in ((True, "given a meaning"), (False, "set aside")):
                of = verdicts(columns.values(), is_row)
                shown = (Verdict.CONTRADICTS, Verdict.UNSAID) if is_row else (Verdict.MISSED,)
                wrong = ", ".join(f"{v} {of[v]}" for v in (*shown, Verdict.UNSCORED))
                total = sum(of.values())
                out.append(f"columns {what}, {named}: right {of[Verdict.RIGHT]}, {wrong}, of {total}")
    if every:
        out.append(f"tables with an agreed mapping: {found.tables[0]} of {found.tables[1]}")
    out += found.notes
    return out


def precision(counted: Mapping[str, Score]) -> dict[str, float]:
    """What `trial.Inputs.precision` takes. An author with fewer than `MIN_SCORED` answers has none."""
    return {name: of.right / of.scored for name, of in counted.items() if of.scored >= MIN_SCORED}
