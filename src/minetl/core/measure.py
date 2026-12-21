"""`dimensions_v1`: the depth, length and width a publisher's work-extent text states (pure, no I/O).

Ported from AMA's `measure.py`. A parse returns the value and how the text qualified it, never a guess:

    qualifier   meaning
    at_least    ">" or "OVER": the value is a lower bound
    at_most     "<" or "UP TO": the value is an upper bound
    approx      "~", "ABOUT", "APPROX": the value is approximate
    range       "a-b" or "a TO b": the value is the larger end, `value_min` the smaller
    None        a plain number
"""

from __future__ import annotations

import re
from typing import NamedTuple

DIMENSIONS_V1 = 1  # bump when the rule's behaviour changes: it is stamped on every value it derives

_LENGTH_TO_M: dict[str | None, float] = {
    None: 1.0,
    "M": 1.0,
    "METRE": 1.0,
    "METRES": 1.0,
    "KM": 1000.0,
    "FT": 0.3048,
    "FEET": 0.3048,
}
_NUM = r"(\d+(?:\.\d+)?)"
_DIM = re.compile(
    r"(?P<q>[<>~]|ABOUT |APPROX\.? |UP TO |OVER )?"
    + _NUM
    + r"(?:\s*(?:-|TO)\s*"
    + _NUM
    + r")?\s*(?P<u>METRES|METRE|KM|M|FT|FEET)?\.?\s*"
    r"(?P<axis>LONG|LENGTH|WIDE|WIDTH|DEEP|DEPTH|HIGH|L|W|D)\b"
)
_AXIS = {
    "LONG": "length",
    "LENGTH": "length",
    "L": "length",
    "WIDE": "width",
    "WIDTH": "width",
    "W": "width",
    "DEEP": "depth",
    "DEPTH": "depth",
    "D": "depth",
    "HIGH": "height",
}
_LOWER, _UPPER = {">", "OVER"}, {"<", "UP TO"}


class Dimension(NamedTuple):
    metres: float  # the value; for a range, the larger end
    qualifier: str | None
    value_min: float | None = None
    value_max: float | None = None


def parse_dimensions(text: str | None) -> dict[str, Dimension]:
    """ "12 LONG, 3 WIDE AND >5 DEEP" -> length 12, width 3, depth 5 (at_least). Metres unless the text says FT, FEET
    or KM. The first value per axis wins; everything else stays in the source text."""
    out: dict[str, Dimension] = {}
    if not text:
        return out
    for m in _DIM.finditer(text.upper()):
        axis = _AXIS[m.group("axis")]
        if axis in out:
            continue
        scale = _LENGTH_TO_M[m.group("u")]
        a = float(m.group(2)) * scale
        b = float(m.group(3)) * scale if m.group(3) else None
        q = (m.group("q") or "").strip()
        if q in _LOWER:
            out[axis] = Dimension(a, "at_least", value_min=a)
        elif q in _UPPER:
            out[axis] = Dimension(a, "at_most", value_max=a)
        elif b is not None:
            out[axis] = Dimension(max(a, b), "range", value_min=min(a, b), value_max=max(a, b))
        else:
            out[axis] = Dimension(a, "approx" if q else None)
    return out


def dimension(text: str | None, axis: str, max_valid: float | None = None) -> Dimension | None:
    """One axis, or None when the text gives none or it is above `max_valid` (a slip such as "8 KM DEEP" for a
    depth is dropped, never stored)."""
    got = parse_dimensions(text).get(axis)
    if got is None or (max_valid is not None and got.metres > max_valid):
        return None
    return got
