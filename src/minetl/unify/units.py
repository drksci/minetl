"""The units that a publisher's own words name for a column: its name, alias, description and code list."""

from __future__ import annotations

import re

from minetl.unify.profile import Stated

# a word that names a unit wherever it stands -> its UCUM code
_WORDS = {
    **dict.fromkeys(("metre", "metres", "meter", "meters", "metro", "metros"), "m"),
    **dict.fromkeys(("kilometre", "kilometres", "kilometer", "kilometers"), "km"),
    **dict.fromkeys(("centimetre", "centimetres", "centimeter", "centimeters"), "cm"),
    **dict.fromkeys(("millimetre", "millimetres", "millimeter", "millimeters"), "mm"),
    **dict.fromkeys(("feet", "foot"), "[ft_i]"),
    **dict.fromkeys(("tonne", "tonnes"), "t"),
    **dict.fromkeys(("kilogram", "kilograms"), "kg"),
    **dict.fromkeys(("hectare", "hectares"), "har"),
}
# a short form: a unit in a column's name, and in a text only in brackets, after `in` or after a number
_SHORT = {
    "m": "m",
    "km": "km",
    "cm": "cm",
    "mm": "mm",
    "ft": "[ft_i]",
    "kg": "kg",
    "t": "t",
    "ha": "har",
    "m2": "m2",
    "km2": "km2",
}
_ALTERNATIVES = "|".join(sorted(_SHORT, key=len, reverse=True))
_IN_TEXT = re.compile(rf"(?:[(\[]\s*|\bin\s+|\d\s*)({_ALTERNATIVES})(?![\w/])", re.IGNORECASE)


def _tokens(text: str) -> list[str]:
    parted = re.sub(r"([a-z])([A-Z])", r"\1 \2", text).lower()
    return re.findall(r"km2|m2|[^\W\d_]+", parted)


def units_named(column: str, stated: Stated) -> set[str]:
    """The UCUM codes of the units that the publisher's words about a column name."""
    named: set[str] = set()
    for name in (column, stated.alias or ""):
        words = _tokens(name)
        # a single `t` or `g` says a unit only at the end of a name
        named |= {_SHORT[w] for i, w in enumerate(words) if w in _SHORT and (w != "t" or i == len(words) - 1)}
        named |= {_WORDS[w] for w in words if w in _WORDS}
    texts = [stated.description or "", *stated.codes, *stated.codes.values(), stated.alias or ""]
    for text in texts:
        named |= {_WORDS[w] for w in _tokens(text) if w in _WORDS}
        named |= {_SHORT[m.group(1).lower()] for m in _IN_TEXT.finditer(text)}
    return named
