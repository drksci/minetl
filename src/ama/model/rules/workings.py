"""Working, host rock and commodity-list rules: `working_flag_v1`, `host_rock_split_v1`, `commodity_list_v1`,
`size_band_v1` (rules.yaml)."""

from __future__ import annotations

import re

from .. import crosswalk

WORKING_FLAG_V1 = 1
HOST_ROCK_SPLIT_V1 = 1
COMMODITY_LIST_V1 = 1
SIZE_BAND_V1 = 1
SIZE_BAND_V2 = (
    2  # v2: MILLION TONES (the publisher's spelling on 3 coal rows) reads as MILLION TONNES (lead, 2026-12-14)
)


def working_flag(value) -> dict | None:
    """Y -> PRESENT (no count); 0 -> ABSENT with count 0; a positive integer n -> PRESENT with count n; anything else
    is unhandled (None)."""
    if value is None:
        return None
    s = str(value).strip()
    if s.upper() == "Y":
        return {"presence": "PRESENT", "count": None}
    if re.fullmatch(r"\d+(?:\.0+)?", s):
        n = int(float(s))
        return {"presence": "ABSENT", "count": 0} if n == 0 else {"presence": "PRESENT", "count": n}
    return None


def host_rock_split(value: str | None) -> dict | None:
    """Exactly three ';' parts (stratigraphic unit; geological age; lithology), trimmed; an empty part is None. A value
    without exactly three parts is unhandled (None)."""
    if value is None:
        return None
    parts = [p.strip() for p in value.split(";")]
    if len(parts) != 3:
        return None
    return {"unit": parts[0] or None, "age": parts[1] or None, "lithology": parts[2] or None}


_PART = re.compile(r"^([A-Za-z0-9]+)(?:\(([a-z]+)\))?$")


def commodity_list(text: str | None, sep: str | None = ";") -> list[dict]:
    """Parts of a commodity list. `sep` ';' (live layer) or None for whitespace (2017 database). Each part
    `CODE(size)`: the code is today's `codes` op (leading run of letters, upper-cased, so commodity_codes stays
    byte-identical to the format-1 run), the source token is kept, the suffix is the size word (or None).
    Result: [{token, code, size}] in order of appearance (the caller sorts and de-duplicates)."""
    if text is None or not str(text).strip():
        return []
    parts = str(text).split(sep) if sep else str(text).split()
    out = []
    for p in parts:
        tok = p.strip().strip('"')
        m = re.match(r"[A-Za-z]+", tok)
        if not m:
            continue  # the `codes` op drops a part with no leading letters
        mm = _PART.match(tok)
        out.append({"token": tok, "code": m.group().upper(), "size": mm.group(2) if mm else None})
    return out


_BAND = re.compile(
    r"^(?P<op><|>)?\s*(?P<a>\d[\d ]*(?:\.\d+)?)\s*(?:-\s*(?P<b>\d[\d ]*(?:\.\d+)?))?\s*(?P<u>TONNES?|T|BILLION BARRELS|BARRELS|MILLION TONN?ES)$"
)
_UNIT = {
    "TONNE": "t",
    "TONNES": "t",
    "T": "t",
    "BARRELS": "[bbl_us]",
    "BILLION BARRELS": "[bbl_us]",
    "MILLION TONNES": "t",
}
_SCALE = {"BILLION BARRELS": 1e9, "MILLION TONNES": 1e6}


def size_band(text: str | None, strip_prefix: tuple[str, ...] = (), version: int = 2) -> dict | None:
    """The size band of 'main_occur_size_def' (live) or 'Main Commodity Size' (2017: the leading size word removed).
    Returns {qualifier, vmin, vmax, unit} (spaces inside numbers are thousands separators); None when the text is not
    of the shape. `<` gives vmax with qualifier lt; `>` vmin with gt; `a-b` a range."""
    if text is None:
        return None
    s = " ".join(text.upper().split())
    for w in sorted(strip_prefix, key=len, reverse=True):
        if s.startswith(w.upper() + " "):
            s = s[len(w) + 1 :]
            break
    m = _BAND.match(s)
    if not m:
        return None
    num = lambda x: float(x.replace(" ", ""))  # noqa: E731
    if m.group("u") == "MILLION TONES":
        if version < 2:
            return None
    u = "MILLION TONNES" if m.group("u") == "MILLION TONES" else m.group("u")
    scale = _SCALE.get(u, 1.0)
    a, b = num(m.group("a")) * scale, (num(m.group("b")) * scale if m.group("b") else None)
    unit = _UNIT[u]
    if m.group("op") == "<":
        return {"qualifier": "lt", "vmin": None, "vmax": a, "unit": unit}
    if m.group("op") == ">":
        return {"qualifier": "gt", "vmin": a, "vmax": None, "unit": unit}
    if b is not None:
        return {"qualifier": "range", "vmin": a, "vmax": b, "unit": unit}
    return {"qualifier": "eq", "vmin": None, "vmax": None, "value": a, "unit": unit}
