"""The value model's arithmetic (docs/SPEC-UOD.md section 4): provenance codes, confidence, corroboration, basis keys.

Pure functions, no I/O, no clock. Confidence is stored as float32 at two decimals; every function here
returns a number already rounded that way, so a value computed twice is identical.
"""

from __future__ import annotations

import hashlib
import json
from typing import Iterable, Mapping

SOURCE, DERIVED, INFERRED, UNKNOWN, NOT_APPLICABLE = "source", "derived", "inferred", "unknown", "not_applicable"
PROVENANCE = (SOURCE, DERIVED, INFERRED, UNKNOWN, NOT_APPLICABLE)
KNOWN = (SOURCE, DERIVED, INFERRED)  # provenance codes that state a value
STRENGTH = {SOURCE: 0, DERIVED: 1, INFERRED: 2}  # a stronger layer never yields to a weaker one (section 1.4)
GRADES = ("high", "medium", "low")
CORROBORATION_CAP = 0.99
INFERRED_CAP = 0.9


def q(c: float) -> float:
    """Confidence at two decimals, clamped to [0, 1]."""
    return min(1.0, max(0.0, round(float(c) + 1e-9, 2)))


def grade(c: float) -> str:
    """high (0.8 and over), medium (0.5 to under 0.8), low (under 0.5)."""
    return "high" if c >= 0.8 - 1e-6 else "medium" if c >= 0.5 - 1e-6 else "low"


def derived_confidence(reliability: float, inputs: Iterable[float] = ()) -> float:
    """A rule's declared reliability times the lowest input confidence (no inputs: the reliability)."""
    return q(reliability * min(inputs, default=1.0))


def inferred_confidence(score: float, inputs: Iterable[float] = ()) -> float:
    """A model's calibrated score, never above 0.9, times the lowest input confidence."""
    return q(min(score, INFERRED_CAP) * min(inputs, default=1.0))


def corroborate(confidences: Iterable[float]) -> float:
    """Independent members asserting the same value: 1 - prod(1 - c), capped at 0.99. One member keeps its own."""
    cs = list(confidences)
    if len(cs) <= 1:
        return q(cs[0]) if cs else 0.0
    miss = 1.0
    for c in cs:
        miss *= 1.0 - c
    return q(min(CORROBORATION_CAP, 1.0 - miss))


def independent(items: Iterable[tuple[str, float]], derived_from: Mapping[str, list[str]] | None = None) -> list[float]:
    """Collapse (source_id, confidence) pairs so a source that copies another counts once. `derived_from[s]` lists the
    sources s may copy; s counts with the first listed parent that is itself among the voters (following that chain),
    so a national source that copies "a state" counts once when that state's record is there, and alone when none is.
    A group keeps its highest confidence."""
    derived_from = derived_from or {}
    items = list(items)
    voters = {sid for sid, _ in items}

    def root(s: str) -> str:
        best, cur, seen = s, s, {s}
        while True:
            parents = [p for p in derived_from.get(cur) or [] if p not in seen]
            if not parents:
                return best
            cur = next((p for p in parents if p in voters), parents[0])
            seen.add(cur)
            if cur in voters:
                best = cur

    best: dict[str, float] = {}
    for sid, c in items:
        r = root(sid)
        best[r] = max(best.get(r, 0.0), c)
    return [best[k] for k in sorted(best)]


def strongest(provenances: Iterable[str]) -> str:
    """The strongest known provenance among the codes (source, then derived, then inferred); unknown if none."""
    known = [p for p in provenances if p in STRENGTH]
    return min(known, key=STRENGTH.__getitem__) if known else UNKNOWN


def canonical(entry: dict) -> str:
    return json.dumps(entry, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def basis_key(entry: dict) -> int:
    """A stable int32 key for a basis entry: the first 31 bits of sha256 over its canonical JSON. Silver buckets and
    gold compute the same key without sharing state; `basis.json` writers check that keys do not collide."""
    return int(hashlib.sha256(canonical(entry).encode()).hexdigest()[:8], 16) & 0x7FFFFFFF


def analysis_id(entry: dict) -> str:
    """`<component>@<version>+<first 8 of sha256>` (docs/SPEC-VERSIONING.md), the D37 identity of a basis."""
    kind = entry["kind"]
    if kind == "source":
        component, version = f"mapping:{entry['source_id']}", entry["mapping_version"]
    elif kind == "rule":
        component, version = f"rule:{entry['rule_id']}", entry["version"]
    elif kind == "catalogue":
        component, version = f"catalogue:{entry['source_id']}", 1
    else:
        component, version = kind, 1
    return f"{component}@{version}+{hashlib.sha256(canonical(entry).encode()).hexdigest()[:8]}"


UNKNOWN_BASIS = {"kind": "unknown"}
