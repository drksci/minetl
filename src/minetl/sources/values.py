"""Cells and terms: how the mapping interpreter reads one publisher value (`harmonise.py`, `features.py`).

Nothing here reads the network or a clock. A value the mapping cannot place is not guessed: an unmapped publisher
word is counted as drift by the `Tracker`, a value a rule does not handle as unhandled.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Sequence
from datetime import date, datetime
from decimal import Decimal

from minetl.sources.crosswalk import Match, Vocabularies

_NUMBER = re.compile(r"-?\d+(?:\.\d+)?")


def clean(value: object) -> object | None:
    """None for a null, an empty string or one space (`null_values: ["", " "]`); strings are trimmed."""
    if value is None:
        return None
    if isinstance(value, str):
        text = value.strip()
        return text or None
    return value


def as_text(value: object) -> str | None:
    v = clean(value)
    if v is None:
        return None
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    if isinstance(v, datetime):
        return v.date().isoformat()
    return str(v)


def as_float(value: object) -> float | None:
    v = clean(value)
    if v is None:
        return None
    if isinstance(v, bool):
        return None
    if isinstance(v, int | float | Decimal):
        return float(v)
    try:
        return float(str(v))
    except ValueError:
        return None


def first_number(value: object) -> float | None:
    """A number, or the first number written in a text ("100 metres" -> 100.0); None when there is none."""
    n = as_float(value)
    if n is not None:
        return n
    text = as_text(value)
    m = _NUMBER.search(text) if text else None
    return float(m.group(0)) if m else None


def as_year(value: object) -> str | None:
    n = as_float(value)
    return None if n is None else str(int(n))


def as_day(value: object) -> str | None:
    v = clean(value)
    if isinstance(v, datetime):
        return v.date().isoformat()
    if isinstance(v, date):
        return v.isoformat()
    return None if v is None else str(v)[:10]


def is_null(value: object, null_values: Sequence[object]) -> bool:
    """The cell is null, or one of the column's stated non-values (`null_values: [-999, 0, Unnamed]`)."""
    v = clean(value)
    if v is None:
        return True
    if not null_values:
        return False
    text, number = as_text(v), as_float(v)
    for n in null_values:
        if isinstance(n, int | float) and not isinstance(n, bool):
            if number is not None and number == float(n):
                return True
        elif text == str(n):
            return True
    return False


def parts(value: object, split: str | None) -> list[str]:
    """The publisher's text, or its parts by the column's `split` pattern (a regular expression), trimmed, non-empty."""
    text = as_text(value)
    if text is None:
        return []
    if not split:
        return [text]
    return [p.strip() for p in re.split(split, text) if p and p.strip()]


class Tracker:
    """Where the interpreter counts what it could not place."""

    def __init__(self) -> None:
        self.drift: dict[str, Counter[str]] = {}
        self.unhandled: dict[str, Counter[str]] = {}

    def note_drift(self, where: str, value: object) -> None:
        self.drift.setdefault(where, Counter())[str(value)] += 1

    def note_unhandled(self, rule: str, value: object) -> None:
        self.unhandled.setdefault(rule, Counter())[str(value)[:60]] += 1


def term(
    vocabs: Vocabularies, tracker: Tracker, stem: str | None, vocab: str | None, value: object
) -> tuple[Match | None, str | None]:
    """The term the publisher's `value` stands for: through a crosswalk when there is one, else by the vocabulary."""
    text = as_text(value)
    if text is None:
        return None, None
    if stem:
        m = vocabs.crosswalk(stem).lookup(text, vocabs)
        if m is None:
            tracker.note_drift(stem, text)
        return m, text
    if vocab:
        code = vocabs.get(vocab).code(text)
        if code is None:
            tracker.note_drift(vocab, text)
            return None, text
        return Match(vocab, code, "exact", 1.0), text
    return None, text
