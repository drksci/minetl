"""Resource rules: `resource_ore_v1`, `resource_items_v1`, `reporting_code_from_year_v1` (rules.yaml)."""

from __future__ import annotations

import re

from .. import crosswalk

RESOURCE_ORE_V1 = 1
RESOURCE_ITEMS_V1 = 1
REPORTING_CODE_FROM_YEAR_V1 = 1

_CAT = r"(?:MEASURED|INDICATED|INFERRED|PROVED|PROBABLE)"
_ORE = re.compile(
    rf"^(?P<cat>{_CAT}(?: - {_CAT})* (?:MINERAL RESOURCE|ORE RESERVE))\s*(?P<n>\d[\d.,]*)?\s*(?P<u>T|M\*3|MM\*3|MT|T/VM)?\s*$"
)
_ORE_UNITS = {"T": ("t", 1.0), "MT": ("Mt", 1.0), "M*3": ("m3", 1.0), "MM*3": ("Mm3", 1.0)}  # T/VM: no ore_tonnage


def resource_ore(text: str | None) -> dict | None:
    """{category (source text), term (our measure_category code), amount, unit} or None when the text is not of the
    shape. T/VM (tonnes per vertical metre) gives no amount."""
    if text is None:
        return None
    m = _ORE.match(" ".join(text.upper().split()))
    if not m:
        return None
    cat = m.group("cat")
    mm = crosswalk.lookup("au_qld_minocc_db.resource_category", cat)
    code = None if mm is crosswalk.UNMAPPED else mm.code
    amount = unit = None
    if m.group("n") and m.group("u") in _ORE_UNITS:
        try:
            amount = float(m.group("n").replace(",", ""))
            unit = _ORE_UNITS[m.group("u")][0]
        except ValueError:
            amount = None
    return {"category": cat, "term": code, "amount": amount, "unit": unit}


_TONN_UNITS = {"T": "t", "KG": "kg", "BAROL": "[bbl_us]", "T/VM": "t/m", "M*3": "m3", "CM": "cm", "MT": "Mt"}
_GRADE_UNITS = {
    "%": "%",
    "G/T": "g/t",
    "G/M*3": "g/m3",
    "KG/M*3": "kg/m3",
    "L/T": "L/t",
    "PPM": "[ppm]",
    "MG/L": "mg/L",
}
_NUM = re.compile(r"\d[\d.,]*$")


def _items(text: str | None, units: dict[str, str], tail_is_code: bool) -> list[dict]:
    toks = (text or "").upper().split()
    items, cur = [], None
    i = 0
    while i < len(toks):
        t = toks[i]
        nxt = toks[i + 1] if i + 1 < len(toks) else None
        if _NUM.match(t) and nxt in units:
            if cur:
                items.append(cur)
            try:
                cur = {"value": float(t.replace(",", "")), "unit": units[nxt], "words": []}
            except ValueError:
                cur = None
            i += 2
        else:
            if cur is None:
                cur = {"value": None, "unit": None, "words": []}
            cur["words"].append(t)
            i += 1
    if cur:
        items.append(cur)
    return items


def resource_items(tonnage: str | None, grade: str | None) -> list[dict]:
    """Commodity Tonnage items (NUMBER UNIT WORD+) and Commodity Grade items (NUMBER UNIT CODE), paired by commodity
    term. A grade with no unit word (a bare code) gives no grade; an unpaired item is kept alone.
    Each result: {commodity (words), term (crosswalked or None), amount, unit, grade, grade_unit, grade_code}."""
    out: dict[str, dict] = {}
    order: list[str] = []
    for it in _items(tonnage, _TONN_UNITS, False):
        name = " ".join(it["words"])
        m = crosswalk.lookup("au_qld_minocc_db.production_commodity", name)
        term = None if m is crosswalk.UNMAPPED or m.code is None else m.code
        key = term or f"~{name}"
        if key not in out:
            out[key] = {
                "commodity": name,
                "term": term,
                "amount": it["value"],
                "unit": it["unit"],
                "grade": None,
                "grade_unit": None,
                "grade_code": None,
            }
            order.append(key)
    for it in _items(grade, _GRADE_UNITS, True):
        if it["value"] is None:
            continue  # a bare code with no unit word
        code = " ".join(it["words"])
        m = crosswalk.lookup("au_qld_minocc_db.grade_code", code)
        term = None if m is crosswalk.UNMAPPED or m.code is None else m.code
        key = term or f"~{code}"
        row = out.setdefault(
            key,
            {
                "commodity": code,
                "term": term,
                "amount": None,
                "unit": None,
                "grade": None,
                "grade_unit": None,
                "grade_code": None,
            },
        )
        if key not in order:
            order.append(key)
        row["grade"], row["grade_unit"], row["grade_code"] = it["value"], it["unit"], code
    return [out[k] for k in order]


def reporting_code_from_year(year) -> str:
    """PRE_CODE before 1989 (the first JORC Code); NOT_STATED from 1989 on (no code is stated in the data); no year:
    UNKNOWN."""
    if year is None:
        return "UNKNOWN"
    return "PRE_CODE" if int(year) < 1989 else "NOT_STATED"
