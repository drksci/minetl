"""Production rules: `production_items_v1`, `ore_amount_v1`, `production_date_v1` (rules.yaml)."""

from __future__ import annotations

import datetime as dt
import re

from .. import crosswalk

PRODUCTION_ITEMS_V1 = 1
ORE_AMOUNT_V1 = 1
PRODUCTION_DATE_V1 = 1

_NUM = re.compile(r"\d[\d.,]*$")
_UNITS = {"KG": "kg", "T": "t", "A$": "[AUD]", "KL": "kL", "CM": "cm", "M*3": "m3"}
_GRADE_UNITS = {"G/T": "g/t", "%": "%", "G/M*3": "g/m3"}


def _number(tok: str) -> float | None:
    s = tok.replace(",", "")
    try:
        return float(s)
    except ValueError:
        return None


def _product_form_suffix(words: list[str], forms: set[str]) -> tuple[list[str], str | None]:
    """Split the words into (commodity words, the longest suffix that is a product form of the crosswalk)."""
    for k in range(len(words), 0, -1):
        cand = " ".join(words[-k:])
        if cand in forms:
            return words[:-k], cand
    return words, None


def product_forms() -> set[str]:
    return set(crosswalk.load("au_qld_minocc_db.product_form").by_label)


def production_items(text: str | None, forms: set[str] | None = None) -> tuple[list[dict], bool]:
    """Items of a PRODUCTION memo. Returns (items, parsed): `parsed` is False when the value is unparsed (kept as text).
    An item: {index, amount, unit, commodity (name as written), product_form (as written or None), grade, grade_unit}.
    Grammar per item: [NUMBER UNIT] WORD+ [NUMBER GRADE_UNIT]; a NUMBER UNIT pair after words starts the next item; a
    NUMBER GRADE_UNIT pair after words is the current item's grade; any other number makes the whole value unparsed."""
    forms = forms if forms is not None else product_forms()
    toks = (text or "").upper().split()
    if not toks:
        return [], True
    items: list[dict] = []
    cur: dict | None = None
    i = 0

    def new(amount=None, unit=None):
        return {"amount": amount, "unit": unit, "words": [], "grade": None, "grade_unit": None}

    while i < len(toks):
        t = toks[i]
        nxt = toks[i + 1] if i + 1 < len(toks) else None
        if _NUM.match(t) and nxt in _UNITS and (cur is None or cur["words"]):
            if cur is not None:
                items.append(cur)
            cur = new(_number(t), _UNITS[nxt])
            i += 2
        elif _NUM.match(t) and nxt in _GRADE_UNITS and cur is not None and cur["words"]:
            cur["grade"], cur["grade_unit"] = _number(t), _GRADE_UNITS[nxt]
            items.append(
                cur
            )  # a grade ends the item: words after it start the next (4 memos have such amount-less items)
            cur = None
            i += 2
        elif _NUM.match(t):
            return [], False
        else:
            if cur is None:
                cur = new()
            cur["words"].append(t)
            i += 1
    if cur is not None:
        items.append(cur)
    out = []
    for n, it in enumerate(items, 1):
        commodity, form = _product_form_suffix(it["words"], forms)
        out.append(
            {
                "index": n,
                "amount": it["amount"],
                "unit": it["unit"],
                "commodity": " ".join(commodity) or None,
                "product_form": form,
                "grade": it["grade"],
                "grade_unit": it["grade_unit"],
            }
        )
    return out, True


_ORE = re.compile(r"^\s*(\d[\d.,]*)?\s*(T|M\*3|M\*3/D|ML|TONNES)\s*$")


def ore_amount(text: str | None) -> dict | None:
    """{value, unit} or None. A missing number is no amount (the unit alone is a placeholder); a rate (M*3/D) is no
    statement. T and TONNES -> t; M*3 -> m3; ML -> ML."""
    if text is None:
        return None
    m = _ORE.match(text.upper())
    if not m or m.group(1) is None or m.group(2) == "M*3/D":
        return None
    v = _number(m.group(1))
    if v is None:
        return None
    return {"value": v, "unit": {"T": "t", "TONNES": "t", "M*3": "m3", "ML": "ML"}[m.group(2)]}


def _date(v) -> dt.date | None:
    if v is None:
        return None
    d = v.date() if isinstance(v, dt.datetime) else v
    return None if d < dt.date(1900, 1, 1) else d  # an Access date before 1900 (serial 0 or 1) is a placeholder


def production_period(start, end) -> dict:
    """{period_type, t_from, t_to, t_precision} for a start and end date (staged timestamps or dates, None when the
    publisher's value was a placeholder). A start on 07-01 and an end on 06-30 of the next year is a FINANCIAL_YEAR;
    01-01 to 12-31 of one year a CALENDAR_YEAR; anything else an INTERVAL with day precision; neither: UNDATED."""
    a, b = _date(start), _date(end)
    if a is None and b is None:
        return {"period_type": "UNDATED", "t_from": None, "t_to": None, "t_precision": "unknown"}
    if a and b:
        if (a.month, a.day) == (7, 1) and (b.month, b.day) == (6, 30) and b.year == a.year + 1:
            return {"period_type": "FINANCIAL_YEAR", "t_from": a, "t_to": b, "t_precision": "day"}
        if (a.month, a.day) == (1, 1) and (b.month, b.day) == (12, 31) and a.year == b.year:
            return {"period_type": "CALENDAR_YEAR", "t_from": a, "t_to": b, "t_precision": "day"}
    return {"period_type": "INTERVAL", "t_from": a, "t_to": b, "t_precision": "day"}
