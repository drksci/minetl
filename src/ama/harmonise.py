"""Harmonise a silver row to the ontology (docs/SPEC-ONTOLOGY.md sections 2 to 7, roadmap A1.4).

Pure functions only: no I/O, no pipeline state. Every function is a function of one silver row, a
mapping's ``harmonise:`` block and the parsed vocabularies, so harmonisation cannot move matching,
ids or members. Ported from ``docs/ontology-proposed/reference.py``.
"""

from __future__ import annotations

import re

KIND_UNKNOWN = "UNKNOWN"


def clean_token(t: str) -> str:
    """Section 4.3. Upper-case, trim, strip quotes, collapse spaces, drop one wrapping or unbalanced bracket."""
    t = re.sub(r"\s+", " ", t.strip().strip('"').upper()).strip()
    if t.startswith("(") and t.endswith(")"):
        t = t[1:-1]
    elif t.startswith("(") and ")" not in t:
        t = t[1:]
    elif t.endswith(")") and "(" not in t:
        t = t[:-1]
    return re.sub(r"\s+", " ", t).strip()


def commodity_names(com: dict) -> dict:
    """Upper-cased term names, aliases and compound aliases -> a term or a list of terms.

    Raises ValueError when one name would stand for two different terms.
    """
    out: dict = {}
    for term, spec in com["terms"].items():
        for n in [spec["name"].upper(), *spec.get("aliases", [])]:
            if out.get(n, term) != term:
                raise ValueError(f"name {n!r} names two terms")
            out[n] = term
    for n, terms in (com.get("compound_aliases") or {}).items():
        if n in out:
            raise ValueError(f"compound alias {n!r} is also a name")
        out[n] = terms
    return out


def tokens(row: dict, spec: dict) -> list[str]:
    """Sorted distinct cleaned commodity tokens of a row, from ``spec['from']`` (split on ``sep`` if it is text)."""
    raw = row.get(spec["from"])
    parts = (raw or "").split(spec["sep"]) if spec["from"] == "commodities_raw" else (raw or [])
    return sorted({clean_token(p) for p in parts} - {""})


def commodity_terms(toks: list[str], spec: dict, names: dict) -> tuple[list[str], list[str]]:
    """(sorted terms, unmapped tokens). The source map first; names and aliases only if ``names: true``."""
    out: set[str] = set()
    unmapped = []
    m = spec.get("map") or {}
    for t in toks:
        if t in m:
            v = m[t]
        elif spec.get("names") and t in names:
            v = names[t]
        else:
            unmapped.append(t)
            continue
        if v is not None:
            out |= set(v) if isinstance(v, list) else {v}
    return sorted(out), unmapped


def site_kind(row: dict, rules: list[dict]) -> str | None:
    """The ``then`` of the first rule whose every ``when`` column holds one of its values (None matches null)."""
    for r in rules:
        if all(row.get(c) in vals for c, vals in r["when"].items()):
            return r["then"]
    return None


def quarry_rule(kind: str, groups: list[str]) -> str:
    """Section 3.3: a MINE whose only commodity group is CONSTRUCTION is a QUARRY."""
    return "QUARRY" if kind == "MINE" and groups and set(groups) <= {"CONSTRUCTION"} else kind


def working_types(row: dict, spec: dict | None) -> tuple[list[str], list[str]]:
    """(sorted working_type terms, unmapped raw values). ``sep`` splits a multi-valued field."""
    if spec is None or row.get(spec["from"]) is None:
        return [], []
    raw = row[spec["from"]]
    parts = [p.strip() for p in raw.split(spec["sep"]) if p.strip()] if spec.get("sep") else [raw]
    out: set[str] = set()
    unmapped = []
    for p in parts:
        if p not in spec["map"]:
            unmapped.append(p)
            continue
        v = spec["map"][p]
        if v is not None:
            out |= set(v) if isinstance(v, list) else {v}
    return sorted(out), unmapped


def size_class(raw: str | None, spec: dict | None) -> tuple[int | None, str | None, bool]:
    """(size_class, size_basis, mapped). An unmapped raw value gives (None, None, False)."""
    if spec is None or raw is None:
        return None, None, True
    if raw not in spec["map"]:
        return None, None, False
    v = spec["map"][raw]
    return v, (spec["basis"] if v is not None else None), True


def era(year: int | None, eras: dict) -> str | None:
    """The ``mining_era`` term whose bounds contain ``year`` (from inclusive, to exclusive); None without a year."""
    if year is None:
        return None
    for term, s in eras["terms"].items():
        if "from_year" in s or "to_year" in s:
            a, b = s.get("from_year"), s.get("to_year")
            if (a is None or year >= a) and (b is None or year < b):
                return term
    return None


def apply_checked(row: dict, mapping: dict, vocab: dict) -> tuple[dict, dict]:
    """(row with the harmonised columns set, problems). ``problems`` lists what the maps did not cover.

    ``vocab`` holds the parsed ``commodity``, ``site_kind``, ``size_class``, ``mining_era`` and
    ``working_type`` files. ``size_class_raw`` is read from the row (a ``fields`` line fills it), not set.
    """
    h = mapping["harmonise"]
    names = commodity_names(vocab["commodity"])
    group = {t: s["group"] for t, s in vocab["commodity"]["terms"].items()}
    realm = {t: s["realm"] for t, s in vocab["working_type"]["terms"].items()}
    syms, bad_tokens = commodity_terms(tokens(row, h["commodity"]), h["commodity"], names)
    groups = sorted({group[s] for s in syms})
    kind = site_kind(row, h["site_kind"]["rules"])
    wts, bad_working = working_types(row, h.get("working_type"))
    sc, basis, size_ok = size_class(row.get("size_class_raw"), h.get("size_class"))
    out = dict(row)
    out.update(
        site_kind=quarry_rule(kind or KIND_UNKNOWN, groups),
        commodity_symbols=syms,
        commodity_groups=groups,
        working_types=wts,
        working_realms=sorted({realm[w] for w in wts}),
        size_class=sc,
        size_basis=basis,
        era=era(row.get("discovery_year"), vocab["mining_era"]),
    )
    problems = {
        "no_rule": kind is None,
        "unmapped_tokens": bad_tokens,
        "unmapped_working": bad_working,
        "unmapped_size": not size_ok,
    }
    return out, problems


def apply(row: dict, mapping: dict, vocab: dict) -> dict:
    """Section 9: ``apply_checked`` without the problems."""
    return apply_checked(row, mapping, vocab)[0]
