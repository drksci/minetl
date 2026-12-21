"""Small pure parsing rules of the MINOCC mappings, each versioned (ported from AMA's `model/rules`).

`working_flag_v1`, `host_rock_split_v1`, `commodity_list_v1`, `text_join_v1`, `doc_ref_v1`. A value a rule does not
handle returns None and the caller counts it as unhandled; nothing is guessed.
"""

from __future__ import annotations

import re
from typing import NamedTuple

WORKING_FLAG_V1 = 1
HOST_ROCK_SPLIT_V1 = 1
COMMODITY_LIST_V1 = 1
TEXT_JOIN_V1 = 1
DOC_REF_V1 = 1


class WorkingFlag(NamedTuple):
    presence: str  # PRESENT | ABSENT
    number: int | None  # how many, when the publisher said


def working_flag(value: object) -> WorkingFlag | None:
    """Y -> PRESENT (no count); 0 -> ABSENT with count 0; a positive integer n -> PRESENT with count n."""
    if value is None:
        return None
    s = str(value).strip()
    if s.upper() == "Y":
        return WorkingFlag("PRESENT", None)
    if re.fullmatch(r"\d+(?:\.0+)?", s):
        n = int(float(s))
        return WorkingFlag("ABSENT", 0) if n == 0 else WorkingFlag("PRESENT", n)
    return None


class HostRock(NamedTuple):
    unit: str | None
    age: str | None
    lithology: str | None


def host_rock_split(value: str | None) -> HostRock | None:
    """Exactly three ';' parts (stratigraphic unit; geological age; lithology), trimmed; an empty part is None."""
    if value is None:
        return None
    parts = [p.strip() for p in value.split(";")]
    if len(parts) != 3:
        return None
    return HostRock(parts[0] or None, parts[1] or None, parts[2] or None)


class CommodityPart(NamedTuple):
    token: str
    code: str  # the leading run of letters, upper case
    size: str | None  # the suffix of "Au(vs)"


_PART = re.compile(r"^([A-Za-z0-9]+)(?:\(([a-z]+)\))?$")


def commodity_list(text: str | None, sep: str | None = ";") -> list[CommodityPart]:
    """Parts of a commodity list; `sep` None splits on whitespace (the 2017 database), ";" is the live layer."""
    if text is None or not str(text).strip():
        return []
    parts = str(text).split(sep) if sep else str(text).split()
    out: list[CommodityPart] = []
    for p in parts:
        tok = p.strip().strip('"')
        m = re.match(r"[A-Za-z]+", tok)
        if not m:
            continue
        mm = _PART.match(tok)
        out.append(CommodityPart(tok, m.group().upper(), mm.group(2) if mm else None))
    return out


def text_join(chunks: list[str | None]) -> str:
    """Chunks of one (site, kind) in row order, joined by one space; whitespace collapsed."""
    return " ".join(" ".join(c for c in chunks if c is not None).split())


class DocRef(NamedTuple):
    system: str  # minocc-br | erms
    key: str  # br12345
    native_ref: str


def doc_ref(text: str | None) -> DocRef | str | None:
    """'BR <n>' -> minocc-br; 'ERMS <n>' -> erms; blank -> None (no relation); anything else -> 'unhandled'."""
    if text is None or not text.strip():
        return None
    m = re.fullmatch(r"\s*(BR|ERMS)\s*0*(\d+)\s*", text.upper())
    if not m:
        return "unhandled"
    system = "minocc-br" if m.group(1) == "BR" else "erms"
    return DocRef(system, f"{m.group(1).lower()}{int(m.group(2))}", f"{m.group(1)} {int(m.group(2))}")
