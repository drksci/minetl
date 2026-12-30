"""The readers of free text (design sections 4 and 9): what a text says of its own record, worked out from it.

A reader is a function from a text to its findings, in one table by name; a mapping names the readers allowed on a
column. A finding is a `derived` statement beside the text, which stays whole and as served: it quotes the words it was
read from and names its reader. Each distinct text is read once, in Python: the patterns are the tested ones, whose
ordering and overlap rules a DuckDB pattern (RE2) does not hold.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from minetl.core.measure import _AXIS, _DIM, parse_dimensions  # pyright: ignore[reportPrivateUsage]: for the quote
from minetl.unify.names import ReaderName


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


READERS: dict[ReaderName, Reader] = {
    ReaderName.DIMENSIONS: Reader(_dimensions, frozenset(_MOST_M)),
}
