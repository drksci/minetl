"""Attribute functions for measurements (docs/SPEC-ATTRIBUTES.md A1.8a): units, and `dimensions_v1`.

Pure functions, no I/O. A parse returns the value and how the text qualified it, never a guess:

    qualifier   meaning
    at_least    ">" or "OVER": the value is a lower bound
    at_most     "<" or "UP TO": the value is an upper bound
    approx      "~", "ABOUT", "APPROX": the value is approximate
    range       "a-b" or "a TO b": value is the larger end, `value_min` the smaller
    None        a plain number
"""

from __future__ import annotations

import re

DIMENSIONS_V1 = 1  # version of the rule; bump it when its behaviour changes (catalog/ontology/derivations.yaml)

LENGTH_TO_M = {None: 1.0, "M": 1.0, "METRE": 1.0, "METRES": 1.0, "KM": 1000.0, "FT": 0.3048, "FEET": 0.3048}
MASS_TO_T = {
    "t": 1.0,
    "kt": 1e3,
    "mt": 1e6,
    "kg": 1e-3,
    "g": 1e-6,
    "oz": 31.1034768e-6,
    "ozt": 31.1034768e-6,
    "lb": 0.45359237e-3,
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


def to_metres(value: float, unit: str | None = None) -> float:
    """A length in metres. No unit means metres; an unknown unit is an error, never a guess."""
    return float(value) * LENGTH_TO_M[unit.upper() if unit else None]


def parse_dimensions(text: str | None) -> dict[str, dict]:
    """`dimensions_v1`: "12 LONG, 3 WIDE AND >5 DEEP" -> {length: 12, width: 3, depth: {value_min: 5, qualifier: at_least}}.

    Metres unless the text says FT, FEET or KM; L, W and D abbreviate LONG, WIDE and DEEP. The first value per axis
    wins; everything else stays in the source text. Axes: length, width, depth, height."""
    out: dict[str, dict] = {}
    if not text:
        return out
    for m in _DIM.finditer(text.upper()):
        axis = _AXIS[m.group("axis")]
        if axis in out:
            continue
        unit = m.group("u")
        a = to_metres(m.group(2), unit)
        b = to_metres(m.group(3), unit) if m.group(3) else None
        q = (m.group("q") or "").strip()
        if q in _LOWER:
            out[axis] = {"value_min": a, "value_num": a, "qualifier": "at_least"}
        elif q in _UPPER:
            out[axis] = {"value_max": a, "value_num": a, "qualifier": "at_most"}
        elif b is not None:
            out[axis] = {"value_min": min(a, b), "value_max": max(a, b), "value_num": max(a, b), "qualifier": "range"}
        else:
            out[axis] = {"value_num": a, "qualifier": "approx" if q else None}
    return out


def dimension(text: str | None, axis: str, max_valid: float | None = None) -> tuple[float, str | None] | None:
    """One axis of `dimensions_v1` as (metres, qualifier), or None when the text gives none or it is above `max_valid`
    (a text slip such as "8 KM DEEP" for a depth is dropped, never stored)."""
    got = parse_dimensions(text).get(axis)
    if not got or (max_valid is not None and got["value_num"] > max_valid):
        return None
    return got["value_num"], got["qualifier"]


def parse_field(spec: dict, text: str | None) -> tuple[float | None, str | None]:
    """A mapping line `{op: parse, rule: dimensions_v1, select: depth, max_valid: 2500}` on a source text: (value, qualifier)."""
    if spec["rule"] != "dimensions_v1":
        raise ValueError(f"unknown rule {spec['rule']!r}")
    got = dimension(text, spec["select"], spec.get("max_valid"))
    return got if got else (None, None)
