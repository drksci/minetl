"""The readers of free text (design sections 4 and 9): what a text says of its own record, worked out from it.

A reader is a function from a text to its findings, in one table by name; a mapping names the readers allowed on a
column. A finding is a `derived` statement beside the text, which stays whole and as served: it quotes the words it was
read from and names its reader. Each distinct text is read once, in Python: the patterns are the tested ones, whose
ordering and overlap rules a DuckDB pattern (RE2) does not hold.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass

from minetl.core.measure import _AXIS, _DIM, LENGTH_TO_M, parse_dimensions  # pyright: ignore[reportPrivateUsage]: for the quote
from minetl.unify.names import ReaderName, RefKind


@dataclass(frozen=True)
class Finding:
    """One thing that a text says: a property, its value, and the words that say it."""

    property: str
    quote: str
    number: float | None = None
    unit: str | None = None
    text: str | None = None
    term: str | None = None
    ref_kind: str | None = None
    ref_space: str | None = None
    ref_key: str | None = None
    of: str | None = None  # a term of a list: what the value is of
    qualifier: str | None = None
    confidence: float = 1.0


@dataclass(frozen=True)
class Reader:
    """`read` takes the text and the publisher's kind of it, where the column has one. `states` are the properties it
    can give; `kinds`, the publisher's kinds that it reads (any, where the column has no kind)."""

    read: Callable[[str, str | None], list[Finding]]
    states: frozenset[str]
    kinds: frozenset[str] | None = None


# dimensions_v1: `core.measure`, which the frozen pipeline reads with. The limits and weights are its mappings'.
_MOST_M = {"depth_m": 2500.0, "length_m": 20000.0, "width_m": 5000.0}  # above it, a slip: nothing is read
_QUALIFIERS = {"at_least": "at least", "at_most": "at most", "approx": "about", "range": "range"}
_QUALIFIED = 0.9
_SIGNS = (  # the words before a number that qualify it; the first that fits: "not more than" is "at most"
    ("at_most", r"(?:NOT|NO)\s+MORE\s+THAN|LESS\s+THAN|UP\s+TO|AT\s+MOST|<+"),
    ("at_least", r"(?:NOT|NO)\s+LESS\s+THAN|MORE\s+THAN|GREATER\s+THAN|AT\s+LEAST|IN\s+EXCESS\s+OF|OVER|>+"),
    ("approx", r"ABOUT|APPROXIMATELY|APPROX\.?|AROUND|ROUGHLY|CIRCA|~"),
)
_SIGN = "|".join(rf"(?P<{name}>{words})" for name, words in _SIGNS)
_BEFORE = re.compile(rf"(?<![A-Za-z])(?:{_SIGN})\s*(?:A\s+)?$", re.IGNORECASE)


def _sign(before: str) -> tuple[str | None, int]:
    """The qualifier that the end of `before` states, and where its words begin."""
    found = _BEFORE.search(before)
    return (found.lastgroup, found.start()) if found else (None, len(before))


def _sized(name: str, quote: str, high: float, low: float | None, sign: str | None, confidence: float) -> list[Finding]:
    """A size, of a range its larger end, and both ends of a range."""
    qualifier = _QUALIFIERS[sign] if sign else None
    out = [Finding(name, quote, number=high, unit="m", qualifier=qualifier, confidence=confidence)]
    if low is not None and low < high:
        out += [
            Finding(f"{name}{end}", quote, number=value, unit="m", confidence=confidence)
            for end, value in (("_min", low), ("_max", high))
        ]
    return out


# What `_DIM` would read as its last digits alone: thousands after a space or a comma, a decimal comma and ".9"
_SPLIT = re.compile(r"(?<=\d) (?=000(?!\d))|(?<=\d),(?=\d{3}(?!\d))|(?P<decimal>(?<=\d),(?=\d))|(?<![\w.])(?=\.\d)")


def _plain(text: str) -> tuple[str, list[int]]:
    """`text` with its numbers written plainly, and where in `text` each character of it stands."""
    out: list[str] = []
    at: list[int] = []
    done = 0
    for found in _SPLIT.finditer(text):
        out.append(text[done : found.start()])
        at += range(done, found.start())
        new = "." if found.group("decimal") else "" if found.group(0) else "0"
        out.append(new)
        at += [found.start()] * len(new)
        done = found.end()
    out.append(text[done:])
    at += range(done, len(text))
    return "".join(out), at


def _dimensions(text: str, _kind: str | None) -> list[Finding]:
    plain, at = _plain(text)
    where: dict[str, tuple[int, int]] = {}
    for found in _DIM.finditer(plain.upper()):
        where.setdefault(_AXIS[found.group("axis")], found.span())
    out: list[Finding] = []
    for axis, got in parse_dimensions(plain).items():
        name = f"{axis}_m"
        if name not in _MOST_M or got.metres > _MOST_M[name]:
            continue
        start, end = at[where[axis][0]], at[where[axis][1] - 1] + 1
        sign = got.qualifier
        if sign is None:  # words that `_DIM` does not take: "> 15M", "LESS THAN"
            sign, start = _sign(text[:start])[0], min(start, _sign(text[:start])[1])
        low = got.value_min if got.value_max is not None else None
        out += _sized(name, text[start:end].strip(), got.metres, low, sign, _QUALIFIED if sign else 1.0)
    return out


# depth_phrase_v1, location_note_v1, old_tenure_v1, mining_field_v1 and url_v1 were AMA's `rules/text.py`, deleted
# with it (commit 40187f4d) and in no module that stays: their patterns are here. The frozen pipeline never ran them.
_NUMBER = r"\d+(?:\.\d+)?"
_UNIT = r"(?:METRES?|METERS?|FEET|FT|M|')(?![A-Z])"
_TO = r"\s*(?:-|TO)\s*"
_DEPTHS = (
    re.compile(
        rf"(?P<a>{_NUMBER})\s*(?P<u>{_UNIT})?(?:{_TO}(?P<b>{_NUMBER})\s*(?P<v>{_UNIT})?)?"
        rf"\s*(?:DEEP|IN\s+DEPTH)\b",
        re.IGNORECASE,
    ),
    re.compile(
        rf"\bDEPTH\s+OF\s*(?P<sign>(?:{'|'.join(words for _, words in _SIGNS)})\s*(?:A\s+)?)?"
        rf"(?P<a>{_NUMBER})(?:\s*(?P<u>{_UNIT}))?"
        rf"(?:{_TO}(?P<b>{_NUMBER})(?![\d.])(?!\s*(?:%|G/T|LEVEL|(?:M\s*)?(?:WIDE|LONG)))(?:\s*(?P<v>{_UNIT}))?)?",
        re.IGNORECASE,
    ),
)
_FEET = ("FT", "FEET", "'")
_NEGATED = re.compile(r"\b(?:NOT|NEVER)\s+$", re.IGNORECASE)
_DATES = range(1800, 2031)  # a whole number here with no unit is a year, and no depth
_NARRATIVE = 0.6  # a depth in a narrative may be an orebody's
_SENTENCE_END = re.compile(r"[.!?;]\s+(?=[A-Z])")
_DRILLING = re.compile(r"\b(?:DRILL\w*|DDH\w*|(?:BORE)?HOLES?|BORE[DS]?|PERCUSSION|AUGER\w*|RAB|RC)\b", re.IGNORECASE)
_WORKING = re.compile(
    r"\b(?:SHAFTS?|PITS?|ADITS?|TUNNELS?|WINZES?|STOP(?:ES?|ED|ING)|WORKINGS?|WORKED|OPEN[- ]?CUTS?|COSTEAN\w*"
    r"|TRENCH\w*|EXCAVAT\w*|DRIVES?|DRIVEN|MINE[SD]?|MINING|SHOAD\w*|POTHOLES?|SUNK|SINKING|DUG|QUARR\w*"
    r"|DECLINE|LEVELS?|CROSS[- ]?CUTS?)\b",
    re.IGNORECASE,
)


def _drilled(text: str, start: int, end: int) -> bool:
    """Whether the sentence of `text[start:end]` names drilling and no working."""
    ends = list(_SENTENCE_END.finditer(text))
    first = max((e.end() for e in ends if e.end() <= start), default=0)
    last = min((e.start() for e in ends if e.start() >= end), default=len(text))
    sentence = text[first:last]
    return bool(_DRILLING.search(sentence)) and not _WORKING.search(sentence)


def _metres(number: str, unit: str) -> float | None:
    """The depth that a number with this unit states; no unit is metres. None: a date, or a slip."""
    value = float(number)
    metres = value * LENGTH_TO_M["FT"] if unit.upper() in _FEET else value
    dated = not unit and value.is_integer() and int(value) in _DATES
    return None if dated or metres > _MOST_M["depth_m"] else metres


def _depth_phrase(text: str, _kind: str | None) -> list[Finding]:
    """The greatest depth that the text states, leaving out those of drillholes."""
    best: tuple[float, float | None, str, str | None] | None = None
    for pattern in _DEPTHS:
        for found in pattern.finditer(text):
            said = found.groupdict()
            if "sign" in said:
                sign, start = _sign(said["sign"] or "")[0], found.start()
            else:
                sign, start = _sign(text[: found.start()])
            if _NEGATED.search(text[:start]) or _drilled(text, found.start(), found.end()):
                continue
            unit, other = said["u"] or "", said["v"] or ""
            first = _metres(said["a"], unit or other)
            second = None if said["b"] is None else _metres(said["b"], other or unit)
            if first is not None and second is not None and first < second:
                low, high, sign = first, second, "range"
            else:  # one depth: the number next to "deep", or the one after "depth of"
                low, high = None, second if said["b"] is not None and "sign" not in said else first
            if high is not None and (best is None or high > best[0]):
                quote = text[min(start, found.start()) : found.end()].strip()
                best = (high, low, quote, sign)
    if best is None:
        return []
    high, low, quote, sign = best
    return _sized("depth_m", quote, high, low, sign, _NARRATIVE)


_ACCURACY = re.compile(r"^\s*(?P<method>[^/]+?)\s*/\s*\d+(?:\.\d+)?\s*(?:M|KM)\b\.?\s*$", re.IGNORECASE)
_UNCHECKED = re.compile(r"\bNOT(?:\s+BEEN)?\s+FIELD[-\s]+CHECKED?\b", re.IGNORECASE)
_VISITED = re.compile(r"\bFIELD[-\s]+(?:INSPECTION|CHECK)", re.IGNORECASE)  # "field" alone is a sheet or a season
_NOT = re.compile(r"\bNOT?\b", re.IGNORECASE)
_CITATION = re.compile(r"\(\d{4}[A-Z]?\)|CR\s*\d+", re.IGNORECASE)
_METHODS = (  # the first whose words are all in the method's text
    ("GPS", ("GPS",)),
    ("AIR_PHOTO", ("AIR", "PHOTO")),
    ("LEASE_PLAN", ("LEASE",)),
    ("LEASE_PLAN", ("PLAN",)),
    ("TOPOGRAPHIC_MAP", ("MAP",)),
)


def _method(words: str) -> str:
    upper = words.upper()
    if _VISITED.search(words) and not _NOT.search(words):
        return "FIELD_INSPECTION"
    for term, wanted in _METHODS:
        if all(word in upper for word in wanted):
            return term
    return "PUBLISHED_REPORT" if _CITATION.search(words) else "OTHER"


def _location_note(text: str, _kind: str | None) -> list[Finding]:
    """ "METHOD/100m" says how the position was found; its accuracy is a note and replaces no stated accuracy."""
    out: list[Finding] = []
    if found := _ACCURACY.match(text):
        out.append(Finding("location_method", found.group("method"), term=_method(found.group("method"))))
    if unchecked := _UNCHECKED.search(text):
        out.append(Finding("field_checked", unchecked.group(0), term="false"))
    return out


# A number may end in the letters of its mining field ("GML71LEYB"): all of them are the number's.
_TITLE_NUMBER = r"\d+(?:[A-Z]{1,6}\b)?(?!\d|[/.]\d{1,2}[/.]\d)"  # "14/09/1989" is a date, and no number
_TITLES = re.compile(
    r"\b(?:OLD\s+)?(GML|GMA|MLA|ML|MC|MF|GMH|MPL|ME|DL|AL|PA|EPM|MDL|TL|ATP)S?\s*(?:NOS?\.?\s*)?"
    rf"({_TITLE_NUMBER}(?:\s*(?:,|&|AND)\s*{_TITLE_NUMBER})*)",
    re.IGNORECASE,
)
_AND = re.compile(r"\s*(?:,|&|\bAND\b)\s*", re.IGNORECASE)
_OLD_TITLES = "old_tenure"  # a key space of its own: a former title's number may be another title's today


def _old_tenure(text: str, _kind: str | None) -> list[Finding]:
    """Each former title that the text names, once: "MLs 8939 and 8940" is two."""
    out: dict[str, Finding] = {}
    for found in _TITLES.finditer(text):
        for number in _AND.split(found.group(2)):
            key = f"{found.group(1)}-{number}".lower()
            out.setdefault(
                key,
                Finding(
                    "historic_tenure_ref", found.group(0), ref_kind=RefKind.TENURE, ref_space=_OLD_TITLES, ref_key=key
                ),
            )
    return list(out.values())


_NAME_WORDS = 6  # a name is short; more is a sentence about the place, and names nothing by itself
_PLACES = {  # by the publisher's kind of the text: the kind of place, and its key space
    "HISTORIC MINING FIELD": ("MINING_FIELD", "mining_field_name"),
    "STREAM NAME": ("DRAINAGE", "drainage_name"),
    "DRAINAGE SYSTEM NAME": ("DRAINAGE", "drainage_name"),
}


def _mining_field(text: str, kind: str | None) -> list[Finding]:
    """The place that a text of one name is: a mining field, or the stream of a text that the publisher says is one."""
    name = " ".join(text.split()).rstrip(".").strip()
    if kind not in _PLACES or not name or len(name.split()) > _NAME_WORDS:
        return []
    key = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    if not key:
        return []
    of, space = _PLACES[kind]
    return [Finding("site_place", name, ref_kind=RefKind.PLACE, ref_space=space, ref_key=key, of=of)]


_ADDRESS = re.compile(r"(?:https?://)?(?:www\.)?[A-Za-z0-9\-]+(?:\.[A-Za-z0-9\-]+)+(?:/\S*)?", re.IGNORECASE)


def _url(text: str, _kind: str | None) -> list[Finding]:
    """A text that is one address: with `https://` where it gives no scheme, its scheme and host in small letters.
    It is recorded, and never fetched."""
    address = text.strip().rstrip(".")
    if not _ADDRESS.fullmatch(address):
        return []
    scheme, _, rest = (address if "://" in address else f"https://{address}").partition("://")
    host, slash, path = rest.partition("/")
    return [Finding("web_link", address, text=f"{scheme.lower()}://{host.lower()}{slash}{path}")]


_NARRATIVES = frozenset(  # the kinds of `Text` that the frozen mapping allows a depth phrase in
    {
        "MINERAL OCCURRENCE REMARKS",
        "OTHER REMARKS",
        "MINE WORKINGS COMMENTS",
        "HISTORICAL INFORMATION ABOUT SITE",
    }
)


def _with_ends(*sizes: str) -> frozenset[str]:
    return frozenset(f"{size}{end}" for size in sizes for end in ("", "_min", "_max"))


READERS: dict[ReaderName, Reader] = {
    ReaderName.DIMENSIONS: Reader(_dimensions, _with_ends(*_MOST_M)),
    ReaderName.DEPTH_PHRASE: Reader(_depth_phrase, _with_ends("depth_m"), _NARRATIVES),
    ReaderName.LOCATION_NOTE: Reader(
        _location_note, frozenset({"location_method", "field_checked"}), frozenset({"LOCATION ACCURACY (MINOCC)"})
    ),
    ReaderName.OLD_TENURE: Reader(
        _old_tenure, frozenset({"historic_tenure_ref"}), frozenset({"OLD MINING TENURE INFORMATION"})
    ),
    ReaderName.MINING_FIELD: Reader(_mining_field, frozenset({"site_place"}), frozenset(_PLACES)),
    ReaderName.URL: Reader(_url, frozenset({"web_link"}), frozenset({"WEB PAGE ADDRESS"})),
}
