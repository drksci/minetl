"""One published assay value, normalised. Pure: the publisher's text and unit in, the value columns out.

The normalised unit follows the analyte's class: `g/t` for precious metals, `%` for major elements and oxides, `ppm`
for trace elements. A grade by volume (`g/m3`, `kg/m3`) stays by volume, since no density is known. A below-detection
result (`<x`, or a negative number where the publisher documents that convention) has no value, never a zero: the limit
is kept in `detection_limit`.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

_PPM = {"ppm": 1.0, "g/t": 1.0, "ppb": 0.001, "%": 10_000.0}  # mass fractions, in parts per million
_VOLUME = {"g/m3": 1.0, "kg/m3": 1000.0}  # grams per cubic metre
_TARGET = {"precious": "g/t", "major": "%", "trace": "ppm"}


@dataclass(frozen=True)
class Value:
    value_published: str
    value: float | None
    unit: str
    conversion: str
    below_detection: bool
    detection_limit: float | None


def published_text(raw: object) -> str:
    """The value as written; a number the service typed as a float loses only its empty `.0`."""
    if isinstance(raw, float) and raw.is_integer() and abs(raw) < 1e15:
        return str(int(raw))
    return str(raw).strip()


def _number(text: str) -> float | None:
    try:
        number = float(text)
    except ValueError:
        return None
    return number if math.isfinite(number) else None


def _convert(number: float, unit: str, target: str) -> float:
    table = _VOLUME if unit in _VOLUME else _PPM
    return float(f"{number * table[unit] / table[target]:.12g}")


def _conversion(unit: str, target: str) -> str:
    if unit == target:
        return "none"
    table = _VOLUME if unit in _VOLUME else _PPM
    factor = table[unit] / table[target]
    if factor == 1:
        return f"{unit}→{target}"
    return f"{unit}×{factor:g}→{target}" if factor > 1 else f"{unit}/{1 / factor:g}→{target}"  # noqa: RUF001


def normalise(raw: object, unit: str, analyte_class: str, *, negative_is_below_detection: bool = False) -> Value:
    """`unit` is one of ppm, ppb, g/t, %, g/m3, kg/m3. Text that is no number keeps its words and has no value."""
    if unit not in _PPM and unit not in _VOLUME:
        raise ValueError(f"no conversion for unit {unit!r}")
    target = "g/m3" if unit in _VOLUME else _TARGET[analyte_class]
    text = published_text(raw)
    conversion = _conversion(unit, target)
    below = text.startswith("<")
    number = _number(text[1:].strip() if below else text)
    if number is not None and number < 0 and negative_is_below_detection:
        below, number = True, -number
    if below:
        limit = None if number is None else _convert(number, unit, target)
        return Value(text, None, target, conversion, True, limit)
    # `>x` (above the method's range) and words such as "trace" have no value: the published text says it
    return Value(text, None if number is None else _convert(number, unit, target), target, conversion, False, None)
