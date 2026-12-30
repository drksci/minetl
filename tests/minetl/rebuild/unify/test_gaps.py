"""The gaps of the layer, the questions they open, and what both looks must say alike before an answer applies."""

from __future__ import annotations

import json
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

import pytest

from minetl.unify.ask import ask, lines
from minetl.unify.calls import Call, CallBook
from minetl.unify.columns import Column
from minetl.unify.gaps import PROPERTIES_OF, Gap, GapKind, gaps
from minetl.unify.names import Aside, Basis, CallState, CodeMeaning, Look, Meaning, QuestionKind
from minetl.unify.opening import Opening, can_fit
from minetl.unify.questions import instructions
from minetl.unify.settings import Settings
from minetl.unify.trial import Layer
from minetl.unify.vocabulary import Vocabulary
from rebuild.unify.fixtures import ABOUT, SETTINGS, SHAFTS, Answering, answer, at_every, block, profiled
from rebuild.unify.fixtures import row as column_row
from rebuild.unify.test_drafting import LISTS
from rebuild.unify.test_trial import SOURCE, column, facts, inputs, run

pytestmark = pytest.mark.fast


def _open(root: Path, columns: list[Column]) -> Opening:
    return Opening(columns, ABOUT, LISTS, SETTINGS, CallBook(root).calls)


def _answered(root: Path, columns: list[Column], provider: Answering, lists: Vocabulary = LISTS, **said: Any) -> None:
    """Ask until nothing more opens."""
    for _ in range(8):
        ask(columns, ABOUT, lists, SETTINGS, at_every(SETTINGS, provider), CallBook(root), lambda _: None, **said)


def _layer(tmp_path: Path, columns: dict[str, Any], rows: Sequence[Any] = ()) -> tuple[Any, Layer]:
    tmp_path.mkdir(exist_ok=True)
    given = inputs(tmp_path, columns)
    return given, run(given, list(rows)).layer


def test_a_table_with_no_facts_and_a_column_with_no_row_are_gaps(tmp_path: Path) -> None:
    given, layer = _layer(tmp_path, {"NOTE": ["x"]})
    assert [g.kind for g in gaps(given.tables, layer, None)] == [GapKind.NO_FACTS]
    given, layer = _layer(tmp_path / "b", {"NOTE": ["x"], "B": ["y"]}, [facts(), column("NOTE", "note")])
    found = gaps(given.tables, layer, {SOURCE})
    assert [(g.kind, g.column) for g in found] == [(GapKind.NO_ROW, "B")]
    assert [g.kind for g in gaps(given.tables, layer, set())][-1] == GapKind.NO_LINE


def test_a_word_with_no_term_is_a_gap_of_a_statement_and_of_a_names_column(tmp_path: Path) -> None:
    stored = {"STATE": ["Old", "Old", "New"], "WHAT": ["Depth", "Depth", "Width"], "VALUE": ["1", "2", "3"]}
    named = [column("VALUE", "remark"), column("WHAT", {"names": "VALUE"})]
    rows = [facts(), column("STATE", {"is": "status", "by": "label"}), *named]
    given, layer = _layer(tmp_path, stored, rows)
    found = [g for g in gaps(given.tables, layer, None) if g.kind == GapKind.NO_TERM]
    assert sorted((g.column, g.value, g.vocabulary, g.count) for g in found) == [
        ("STATE", "New", "status", 1),
        ("STATE", "Old", "status", 2),
        ("WHAT", "Depth", f"{PROPERTIES_OF}site", 2),
        ("WHAT", "Width", f"{PROPERTIES_OF}site", 1),
    ]


def test_the_words_that_the_gaps_name_are_asked_about_once(tmp_path: Path) -> None:
    columns = [c for c in profiled(tmp_path) if c.source == SHAFTS]
    _answered(tmp_path, columns, Answering())
    held = [
        Gap(GapKind.NO_TERM, SHAFTS, "data", "from_a_query", "Winze", "working_type", 3),
        Gap(GapKind.NO_TERM, SHAFTS, "data", "WHAT", "Depth", f"{PROPERTIES_OF}working", 1),
        Gap(GapKind.NO_TERM, SHAFTS, "data", "KIND", "Shaft", "working_type", 20),  # asked from its profile
    ]
    opening = Opening(columns, ABOUT, LISTS, SETTINGS, CallBook(tmp_path).calls, held)
    asked = [q for q in opening.questions() if q.look == Look.FIRST]
    assert [[v["value"] for v in q.shown["evidence"]["values"].values()] for q in asked] == [["Depth"], ["Winze"]]
    _answered(tmp_path, columns, Answering(), gaps=held)
    assert not Opening(columns, ABOUT, LISTS, SETTINGS, CallBook(tmp_path).calls, held).questions()


# ---- not understood, and a property added since


class _Lost(Answering):
    """Understands no `REMARKS`."""

    def send(self, calls: Sequence[Call]) -> list[Call]:
        done = super().send(calls)
        for n, call in enumerate(done):
            if call.kind == QuestionKind.VOCABULARY:
                said = json.loads(json.dumps(call.answer))
                asked = call.question.shown["evidence"]["columns"]
                for row, shown in zip(said["columns"], asked.values(), strict=True):
                    if shown["name"] == "REMARKS":
                        row |= {"meaning": Meaning.NOT_UNDERSTOOD, "properties": []}
                done[n] = call.ended(CallState.ANSWERED, model="m", answer=said)
        return done


def test_a_column_not_understood_is_asked_about_again_when_a_property_is_added(tmp_path: Path) -> None:
    columns = [c for c in profiled(tmp_path) if c.source == SHAFTS]
    _answered(tmp_path, columns, _Lost())
    assert not _open(tmp_path, columns).questions()
    listed = {**LISTS.properties, "working.description": {"label": "Description", "definition": "d", "type": "text"}}
    more = Vocabulary(LISTS.kinds, listed, LISTS.terms, LISTS.ontology, LISTS.key_spaces)
    again = Opening(columns, ABOUT, more, SETTINGS, CallBook(tmp_path).calls).questions()
    assert {q.kind for q in again} == {QuestionKind.VOCABULARY}
    for question in again:
        asked = {c["name"] for c in question.shown["evidence"]["columns"].values()}
        assert "REMARKS" in asked and not asked & {"ID", "KIND", "DEPTH"}  # those were understood
        assert "working.description" in question.shown["lists"]["properties"]
    _answered(tmp_path, columns, _Lost(), more)
    assert not Opening(columns, ABOUT, more, SETTINGS, CallBook(tmp_path).calls).questions()


# ---- the second look


class _Differs(Answering):
    """The second look says something else of what `change` is given."""

    def __init__(self, kind: QuestionKind, change: Any, look: Look = Look.SECOND) -> None:
        super().__init__()
        self._kind, self._change, self._look = kind, change, look

    def send(self, calls: Sequence[Call]) -> list[Call]:
        self.sent += calls
        out: list[Call] = []
        for call in calls:
            said = answer(call.question)
            if call.kind == self._kind and call.look == self._look:
                said = self._change(said)
            out.append(call.ended(CallState.ANSWERED, model="m", answer=said))
        return out


def _drafted(tmp_path: Path, provider: Answering) -> tuple[list[Column], Opening]:
    columns = [c for c in profiled(tmp_path) if c.source == SHAFTS]
    _answered(tmp_path, columns, provider)
    return columns, _open(tmp_path, columns)


def _row(said: dict[str, Any], name: str) -> dict[str, Any]:
    return next(r for r in said["blocks"][0]["columns"] if r["column"] == name)


def test_a_column_that_the_looks_read_differently_is_set_aside(tmp_path: Path) -> None:
    def change(said: dict[str, Any]) -> dict[str, Any]:
        _row(said, "DEPTH")["unit"] = "[ft_i]"
        return said

    _, found = _drafted(tmp_path, _Differs(QuestionKind.TABLE, change))
    mapped = found.mapped(SHAFTS, "data")
    assert mapped is not None
    table = mapped[0]
    assert "DEPTH" not in table.blocks[0].columns and "KIND" in table.blocks[0].columns
    assert isinstance(table.aside, dict) and table.aside["DEPTH"] == Aside.NOT_UNDERSTOOD


Change = Callable[[dict[str, Any]], dict[str, Any]]


def _saying(**said: Any) -> Change:
    def change(answered: dict[str, Any]) -> dict[str, Any]:
        return answered | said

    return change


def _of_record(**said: Any) -> Change:
    def change(answered: dict[str, Any]) -> dict[str, Any]:
        answered["blocks"][0]["record"] |= said
        return answered

    return change


@pytest.mark.parametrize(
    "change",
    [
        _saying(lang="de"),
        _saying(country="de"),
        _of_record(kind="site"),
        _of_record(key=["OWNER"]),
        _of_record(key_space="au_qld_minocc"),
        _of_record(compiles=True),
    ],
    ids=["lang", "country", "kind", "key", "key space", "compiles"],
)
def test_looks_that_differ_on_what_identifies_or_counts_give_no_mapping(tmp_path: Path, change: Change) -> None:
    _, found = _drafted(tmp_path, _Differs(QuestionKind.TABLE, change))
    assert found.mapped(SHAFTS, "data") is None


def test_where_they_differ_on_the_rest_the_mapping_claims_least(tmp_path: Path) -> None:
    def change(said: dict[str, Any]) -> dict[str, Any]:
        said["blocks"][0]["point_is"] = "COLLAR"
        said["blocks"][0]["record"] |= {"lists": True, "key": ["id"]}  # a column by another case of its name
        return said | {"distance_m": 100, "copied_m": 0}

    _, found = _drafted(tmp_path, _Differs(QuestionKind.TABLE, change))
    mapped = found.mapped(SHAFTS, "data")
    assert mapped is not None
    table = mapped[0]
    record = table.blocks[0].record
    assert (table.distance_m, table.copied_m, table.blocks[0].point_is) == (None, None, None)
    assert (record.lists, record.key) == (False, ["ID"])
    assert "DEPTH" in table.blocks[0].columns


def _with_block(said: dict[str, Any], query: str | None) -> dict[str, Any]:
    """A further block, of the parties that the owners are: by a query, or of the stored column."""
    said["aside"] = [a for a in said["aside"] if a["column"] != "OWNER"]
    rows = [] if query else [column_row("OWNER", "name")]
    said["blocks"].append(block("party", SHAFTS, ["OWNER"], *rows, query=query))
    if query:
        said["blocks"][-1]["constant"] = [{"property": "name", "value": "a party"}]
    return said


@pytest.mark.parametrize("query", [None, "SELECT ID, OWNER FROM T"], ids=["plain", "queried"])
def test_a_further_block_that_only_one_look_has_is_left_out(tmp_path: Path, query: str | None) -> None:
    def further(said: dict[str, Any]) -> dict[str, Any]:
        return _with_block(said, query)

    provider = _Differs(QuestionKind.TABLE, further, Look.FIRST)
    _, found = _drafted(tmp_path, provider)
    mapped = found.mapped(SHAFTS, "data")
    assert mapped is not None and not mapped[1]
    table = mapped[0]
    assert [b.record.kind for b in table.blocks] == ["working"]
    assert isinstance(table.aside, dict) and table.aside["OWNER"] == Aside.NOT_UNDERSTOOD


def test_every_column_is_shown_the_names_that_an_answer_may_rest_on(tmp_path: Path) -> None:
    columns = [c for c in profiled(tmp_path) if c.source == SHAFTS]
    shown = columns[0].shown(5)
    named = {k for k in shown if k in set(Basis)}
    assert set(shown["may_rest_on"]) == named | {Basis.TABLE, Basis.LISTS}


@pytest.mark.parametrize("kind", [QuestionKind.VOCABULARY, QuestionKind.TABLE, QuestionKind.CODE])
def test_the_system_text_says_where_the_names_are(kind: QuestionKind) -> None:
    assert "`may_rest_on`" in instructions(kind)


def test_the_system_text_says_what_to_do_with_a_column_of_another_table() -> None:
    said = instructions(QuestionKind.TABLE)
    assert "`relation: repeated`" in said and "`relation: code_of`" in said and "`key_space`" in said


def test_a_word_that_the_looks_judge_differently_has_no_code_row(tmp_path: Path) -> None:
    def change(said: dict[str, Any]) -> dict[str, Any]:
        said["values"][0] |= {"meaning": CodeMeaning.TERM, "term": "ADIT"}
        return said

    _, found = _drafted(tmp_path, _Differs(QuestionKind.CODE, change))
    assert [c.value for c in found.coded(SHAFTS, "data")] == ["Shaft"]


def test_nothing_applies_until_our_words_are_judged_and_none_makes_a_claim(tmp_path: Path) -> None:
    def claim(said: dict[str, Any]) -> dict[str, Any]:
        said["texts"][0]["claims"] = True
        return said

    _, found = _drafted(tmp_path, _Differs(QuestionKind.WORDING, claim, Look.FIRST))
    assert not found.questions()
    assert found.is_worded([]) and not found.is_worded(["never judged"])
    assert found.mapped(SHAFTS, "data") is None


# ---- what the review found


@pytest.mark.parametrize(("word", "fits"), [(None, True), ("M", True), ("km", True), ("t", False), ("?", True)])
def test_a_column_of_another_dimension_cannot_be_the_new_property(word: str | None, fits: bool) -> None:
    facts_ = {"type": "double", "unit": word, "low": "1", "shapes": None}
    assert can_fit(facts_, {"type": "quantity", "unit": "m"}) == fits


@pytest.mark.parametrize("kind", [k for k in QuestionKind if k != QuestionKind.WORDING])
def test_only_wording_may_have_one_look(kind: QuestionKind) -> None:
    said = SETTINGS.model_dump(mode="json", exclude_unset=True)
    said["questions"][kind]["second"] = None
    with pytest.raises(ValueError, match="second"):
        Settings.model_validate(said)


def test_answered_words_leave_their_places_to_the_others(tmp_path: Path) -> None:
    columns = [c for c in profiled(tmp_path) if c.source == SHAFTS]
    _answered(tmp_path, columns, Answering())
    held = [Gap(GapKind.NO_TERM, SHAFTS, "data", "from_a_query", f"w{n:03}", "working_type", 1) for n in range(130)]

    class _Unsure(Answering):
        def send(self, calls: Sequence[Call]) -> list[Call]:
            done = super().send(calls)
            for n, call in enumerate(done):
                if call.kind == QuestionKind.CODE:
                    said = json.loads(json.dumps(call.answer))
                    for row in said["values"]:
                        row |= {"meaning": CodeMeaning.NOT_UNDERSTOOD, "term": None}
                    done[n] = call.ended(CallState.ANSWERED, model="m", answer=said)
            return done

    provider = _Unsure()
    _answered(tmp_path, columns, provider, gaps=held)
    asked = {
        v["value"]
        for c in provider.sent
        if c.kind == QuestionKind.CODE
        for v in c.question.shown["evidence"]["values"].values()
    }
    assert asked >= {g.value for g in held}


def _more(name: str, type_: str, unit: str | None = None) -> Vocabulary:
    said = {"label": name, "definition": "d", "type": type_, "unit": unit}
    listed = {**LISTS.properties, f"working.{name}": said}
    return Vocabulary(LISTS.kinds, listed, LISTS.terms, LISTS.ontology, LISTS.key_spaces)


@pytest.mark.parametrize(
    ("type_", "unit", "reopened"),
    [("text", None, ["METALS", "OWNER", "REMARKS", "SIZE"]), ("geometry", None, []), ("quantity", "m", [])],
)
def test_only_a_column_that_the_new_property_can_fit_is_asked_again(
    tmp_path: Path, type_: str, unit: str | None, reopened: list[str]
) -> None:
    columns = [c for c in profiled(tmp_path) if c.source == SHAFTS]
    _answered(tmp_path, columns, _Lost())
    again = Opening(columns, ABOUT, _more("added", type_, unit), SETTINGS, CallBook(tmp_path).calls).questions()
    asked = {
        c["name"] for q in again if q.kind == QuestionKind.VOCABULARY for c in q.shown["evidence"]["columns"].values()
    }
    assert sorted(asked) == reopened


def test_a_new_meaning_gets_to_the_mapping(tmp_path: Path) -> None:
    columns = [c for c in profiled(tmp_path) if c.source == SHAFTS]
    _answered(tmp_path, columns, _Lost())

    class _Found(Answering):
        def send(self, calls: Sequence[Call]) -> list[Call]:
            done = super().send(calls)
            for n, call in enumerate(done):
                if call.kind == QuestionKind.VOCABULARY:
                    said = json.loads(json.dumps(call.answer))
                    shown = call.question.shown["evidence"]["columns"].values()
                    for row, column_ in zip(said["columns"], shown, strict=True):
                        if column_["name"] == "REMARKS":
                            row |= {"meaning": Meaning.PROPERTY, "properties": ["working.description"]}
                    done[n] = call.ended(CallState.ANSWERED, model="m", answer=said)
            return done

    provider = _Found()
    _answered(tmp_path, columns, provider, _more("description", "text"))
    tables = [c for c in provider.sent if c.kind == QuestionKind.TABLE]
    assert tables
    drafted = {c["name"]: c for c in tables[0].question.shown["evidence"]["columns"]}
    assert drafted["REMARKS"]["proposed"]["properties"] == ["working.description"]


@pytest.mark.parametrize(("lang", "country"), [("en-GB", "xx-a"), ("EN", "XX")])
def test_looks_agree_on_a_country_and_a_language_as_the_bounds_read_them(
    tmp_path: Path, lang: str, country: str
) -> None:
    def change(said: dict[str, Any]) -> dict[str, Any]:
        return {**said, "lang": lang, "country": country}

    class _Both(_Differs):
        def send(self, calls: Sequence[Call]) -> list[Call]:
            done = super().send(calls)
            return [
                c.ended(CallState.ANSWERED, model="m", answer={**(c.answer or {}), "lang": "en", "country": "XX"})
                if c.kind == QuestionKind.TABLE and c.look == Look.FIRST
                else c
                for c in done
            ]

    _, found = _drafted(tmp_path, _Both(QuestionKind.TABLE, change))
    assert found.mapped(SHAFTS, "data") is not None


def test_what_holds_a_table_back_is_counted_and_reported(tmp_path: Path) -> None:
    columns = [c for c in profiled(tmp_path) if c.source == SHAFTS]

    def claim(said: dict[str, Any]) -> dict[str, Any]:
        said["texts"][0]["claims"] = True
        return said

    for provider, at in (
        (_Differs(QuestionKind.TABLE, _saying(lang="de")), 0),
        (_Differs(QuestionKind.WORDING, claim, Look.FIRST), 1),
    ):
        root = tmp_path / str(at)
        done = None
        for _ in range(8):
            done = ask(columns, ABOUT, LISTS, SETTINGS, at_every(SETTINGS, provider), CallBook(root), lambda _: None)
        assert done is not None
        assert (done.differing, done.claiming) == ((1, 0) if at == 0 else (0, 1))
        assert any("differ" in line or "claim" in line for line in lines(done, SETTINGS))


def test_a_flagged_word_keeps_no_other_back(tmp_path: Path) -> None:
    def why(said: dict[str, Any]) -> dict[str, Any]:
        said["values"][0]["why"] = "flagged"
        return said

    class _Flags(_Differs):
        def send(self, calls: Sequence[Call]) -> list[Call]:
            done = super().send(calls)
            for n, call in enumerate(done):
                if call.kind == QuestionKind.WORDING:
                    said = json.loads(json.dumps(call.answer))
                    texts = call.question.shown["evidence"]["texts"]
                    for row in said["texts"]:
                        row["claims"] = texts[row["text"]] == "flagged"
                    done[n] = call.ended(CallState.ANSWERED, model="m", answer=said)
            return done

    _, found = _drafted(tmp_path, _Flags(QuestionKind.CODE, why, Look.FIRST))
    assert [c.value for c in found.coded(SHAFTS, "data")] == ["Shaft"]
