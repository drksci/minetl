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


def _dimensions(text: str, _kind: str | None) -> list[Finding]:
    upper = text.upper()
    quotes: dict[str, str] = {}
    for found in _DIM.finditer(upper):
        quotes.setdefault(_AXIS[found.group("axis")], text[found.start() : found.end()].strip())
    out: list[Finding] = []
    for axis, got in parse_dimensions(text).items():
        name = f"{axis}_m"
        if name not in _MOST_M or got.metres > _MOST_M[name]:
            continue
        qualifier = _QUALIFIERS[got.qualifier] if got.qualifier else None
        out.append(
            Finding(
                name,
                quotes[axis],
                number=got.metres,  # of a range, the larger end; both ends are in the quote
                unit="m",
                qualifier=qualifier,
                confidence=_QUALIFIED if qualifier else 1.0,
            )
        )
    return out


# depth_phrase_v1, location_note_v1, old_tenure_v1, mining_field_v1 and url_v1 were AMA's `rules/text.py`, deleted
# with it (commit 40187f4d) and in no module that stays: their patterns are here. The frozen pipeline never ran them.
_DEPTHS = (
    re.compile(r"(\d+(?:\.\d+)?)\s*(M|METRES?|METERS?|FT|FEET|')?\s*(?:DEEP|IN\s+DEPTH)\b", re.IGNORECASE),
    re.compile(r"\bDEPTH\s+OF\s*(\d+(?:\.\d+)?)\s*(M|METRES?|FT|FEET)?", re.IGNORECASE),
)
_FEET = ("FT", "FEET", "'")
_NEGATED = re.compile(r"\b(?:NOT|NEVER)\s+$", re.IGNORECASE)
_DATES = range(1800, 2031)  # a whole number here with no unit is a year, and no depth
_NARRATIVE = 0.6  # a depth in a narrative may be a drillhole's or an orebody's


def _depth_phrase(text: str, _kind: str | None) -> list[Finding]:
    """The greatest depth that the text states; no unit is metres."""
    best: tuple[float, str] | None = None
    for pattern in _DEPTHS:
        for found in pattern.finditer(text):
            value, unit = float(found.group(1)), (found.group(2) or "").upper()
            metres = value * LENGTH_TO_M["FT"] if unit in _FEET else value
            dated = not unit and value.is_integer() and int(value) in _DATES
            if dated or metres > _MOST_M["depth_m"] or _NEGATED.search(text[: found.start()]):
                continue
            if best is None or metres > best[0]:
                best = (metres, found.group(0))
    if best is None:
        return []
    return [Finding("depth_m", best[1], number=best[0], unit="m", confidence=_NARRATIVE)]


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


READERS: dict[ReaderName, Reader] = {
    ReaderName.DIMENSIONS: Reader(_dimensions, frozenset(_MOST_M)),
    ReaderName.DEPTH_PHRASE: Reader(_depth_phrase, frozenset({"depth_m"}), _NARRATIVES),
    ReaderName.LOCATION_NOTE: Reader(
        _location_note, frozenset({"location_method", "field_checked"}), frozenset({"LOCATION ACCURACY (MINOCC)"})
    ),
    ReaderName.OLD_TENURE: Reader(
        _old_tenure, frozenset({"historic_tenure_ref"}), frozenset({"OLD MINING TENURE INFORMATION"})
    ),
    ReaderName.MINING_FIELD: Reader(_mining_field, frozenset({"site_place"}), frozenset(_PLACES)),
    ReaderName.URL: Reader(_url, frozenset({"web_link"}), frozenset({"WEB PAGE ADDRESS"})),
}
