"""The licence texts that a publisher's own answers state (`Kind.licences`), and whether they say something new.

A text that says something the last fetch did not hear holds the source. Some name the day of the data, so a date or a
time is never compared, and a copyright notice changes each January, so neither is a year in a sentence with a
copyright sign. Any other year is: "Terms 2024" may be other terms than "Terms 2019". Dates in words are known in
English only. A text that is gone holds nothing: a licence that is not stated is no reason to hold (D177).
"""

from __future__ import annotations

import calendar
import re
from collections.abc import Iterable, Sequence
from itertools import takewhile

_YEAR = r"(?:19|20)\d\d"
_MONTH = "|".join(  # "may" in small letters is a word of licences, not a month
    f"{name[:3]}(?:{name[3:]})?|{name.upper()}|{name[:3].upper()}" for name in list(calendar.month_name)[1:]
)
_DAY = r"\d{1,2}(?:st|nd|rd|th)?"
_WHEN = re.compile(
    rf"\b{_YEAR}([/.-])\d{{1,2}}\1\d{{1,2}}(?!\d)"  # 2026-12-28, also before a T
    rf"|\b\d{{1,2}}([/.-])\d{{1,2}}\2{_YEAR}\b"  # 28.12.2026
    rf"|\b\d{{1,2}}([/-])\d{{1,2}}\3\d\d\b"  # 28/12/26
    rf"|\b(?:(?:Mon|Tues|Wednes|Thurs|Fri|Satur|Sun)day,? )?{_DAY}[ -](?:{_MONTH})\b\.?(?:,?[ -]{_YEAR}\b)?"
    rf"|\b(?:{_MONTH})\b\.? (?:{_DAY},? )?{_YEAR}\b|\b(?:{_MONTH})\b\.? {_DAY}\b"
    rf"|\b{_YEAR}\d{{4}}(?:T?\d{{4,6}})?Z?\b|\b1\d{{9}}(?:\d{{3}})?\b"  # 20261228T101112Z, or seconds since 1970
    r"|(?:T|\b)\d{1,2}:\d\d(?::\d\d(?:\.\d+)?)?(?: ?[AaPp]\.?[Mm]\b)?(?:Z\b| ?[+-]\d\d:?\d\d\b)?"
)
_YEARS = re.compile(rf"\b{_YEAR}\b(?:(?: ?[-\u2013] ?|, ?){_YEAR}\b)*")
_NOTICE = re.compile(r"©|\(c\)|\bcopyright\b", re.IGNORECASE)
_SENTENCE = re.compile(r"(?<=[.;|]) ")
_RESTRICTS = re.compile(
    r"all rights reserved|non-?commercial|\bnc\b|no[- ]?deriv|\bnd\b|personal use|internal use|confidential|prohibited"
    r"|permission|\b(?:not|no) (?:\w+ ){0,4}(?:commercial|cop(?:y|ied)|distribut|redistribut|reproduc|resale|passed)",
    re.IGNORECASE,
)
_NO_TEXT = frozenset({"", "none", "null", "n/a"})  # how OGC services say that there is nothing to say
SHOWN = 160  # characters of a text in the message of a run
BEFORE = 30  # of those, how many come before the first difference


def heard(texts: Iterable[str]) -> tuple[str, ...]:
    """The texts without their white space, each once; those that say nothing are left out."""
    found = {" ".join(text.split()) for text in texts}
    return tuple(sorted(t for t in found if t.casefold() not in _NO_TEXT))


def restricts(texts: Iterable[str]) -> str | None:
    """The first text with words of terms that forbid something, quoted: worth a person's reading, no more."""
    return next((_shown(t, t[: found.start()]) for t in texts if (found := _RESTRICTS.search(t))), None)


def _compared(text: str) -> str:
    sentences = _SENTENCE.split(_WHEN.sub("#", text))
    dated = " ".join(_YEARS.sub("#", s) if _NOTICE.search(s) else s for s in sentences)
    return re.sub(r"#(?:[ ,]*#)+", "#", dated).casefold()


def _shown(text: str, beside: str) -> str:
    """The part of a text that differs from the one it is shown beside."""
    same = sum(1 for _ in takewhile(lambda pair: pair[0] == pair[1], zip(text, beside, strict=False)))
    start = max(0, same - BEFORE) if len(text) > SHOWN else 0
    part = "".join(c for c in text[start : start + SHOWN] if c.isprintable())
    return f'"{"…" * (start > 0)}{part}{"…" * (start + SHOWN < len(text))}"'


def unlike(texts: Iterable[str], others: Iterable[str]) -> tuple[str, ...]:
    """Those of the texts that say something none of the others does, compared whole."""
    known = {_compared(t) for t in others}
    return tuple(t for t in texts if _compared(t) not in known)


def change(before: Sequence[str], now: Sequence[str]) -> str | None:
    """What the texts of `now` say that those of `before` did not, each quoted; None when nothing, or when none was
    known."""
    new = unlike(now, before)
    if not before or not new:
        return None
    gone = unlike(before, now)
    beside = gone[0] if gone else before[0]
    says = "; ".join(_shown(text, beside) for text in new)
    return f"it said {_shown(beside, new[0])} and now says {says}" if gone else f"it now also says {says}"
