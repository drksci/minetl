"""Text rules: `depth_phrase_v1`, `location_note_v1`, `old_tenure_v1`, `mining_field_v1`, `url_v1`, `text_join_v1`."""

from __future__ import annotations

import re

DEPTH_PHRASE_V1 = 1
LOCATION_NOTE_V1 = 1
OLD_TENURE_V1 = 1
MINING_FIELD_V1 = 1
URL_V1 = 1
TEXT_JOIN_V1 = 1

FT = 0.3048
_DEPTH_A = re.compile(r"(\d+(?:\.\d+)?)\s*(M|METRES?|METERS?|FT|FEET|')?\s*(?:DEEP|IN DEPTH)\b")
_DEPTH_B = re.compile(r"\bDEPTH OF\s*(\d+(?:\.\d+)?)\s*(M|METRES?|FT|FEET)?")
MAX_DEPTH_M = 2500.0


def _norm(text: str) -> str:
    return " ".join(text.upper().split())


def depth_phrase(text: str | None) -> dict | None:
    """The greatest depth phrase of a narrative: no unit is metres; FT, FEET and ' are feet (x 0.3048); a value above
    2500 m is a slip and dropped. Returns {depth_m, original (the matched substring), span (start, end in the
    normalised text)} or None. Applied only to texts of kind WORKINGS, HISTORY and REMARKS."""
    if not text:
        return None
    s = _norm(text)
    best = None
    for pat in (_DEPTH_A, _DEPTH_B):
        for m in pat.finditer(s):
            v = float(m.group(1))
            unit = (m.group(2) or "M").upper()
            m_ = v * FT if unit in ("FT", "FEET", "'") else v
            if m_ > MAX_DEPTH_M:
                continue
            if best is None or m_ > best["depth_m"]:
                best = {"depth_m": m_, "original": m.group(0), "span": (m.start(), m.end())}
    return best


_LOC = re.compile(r"^\s*(?P<method>[^/]+?)\s*/\s*(?P<acc>\d+(?:\.\d+)?)\s*(?P<u>M|KM)\b\.?\s*$")


def location_method_from_text(method: str) -> str:
    u = method.upper()
    if "GPS" in u:
        return "GPS"
    if "FIELD" in u:
        return "FIELD_INSPECTION"
    if "AIR" in u and "PHOTO" in u:
        return "AIR_PHOTO"
    if "LEASE" in u or "PLAN" in u:
        return "LEASE_PLAN"
    if "MAP" in u:
        return "TOPOGRAPHIC_MAP"
    if re.search(r"\(\d{4}[A-Z]?\)|CR\s*\d+", method):
        return "PUBLISHED_REPORT"
    return "OTHER"


def location_note(text: str | None) -> dict:
    """{method, accuracy_m, field_checked}: 'NOT BEEN FIELD[- ]CHECKED' gives field_checked False; 'METHOD / n M' a
    method code and an accuracy in metres. Keys are None when the text does not say."""
    out = {"method": None, "accuracy_m": None, "field_checked": None}
    if not text:
        return out
    text = _norm(text)
    if re.search(r"NOT BEEN FIELD[- ]CHECKED", text):
        out["field_checked"] = False
    m = _LOC.match(text)
    if m:
        acc = float(m.group("acc"))
        out["accuracy_m"] = acc * (1000.0 if m.group("u").upper() == "KM" else 1.0)
        out["method"] = location_method_from_text(m.group("method"))
    return out


_TENURE = re.compile(
    r"\b(?:OLD\s+)?(GML|GMA|MLA|ML|MC|MF|GMH|MPL|ME|DL|AL|PA|EPM|MDL|TL|ATP)S?\s*(?:NOS?\.?\s*)?((?:\d+[A-Z]?)(?:\s*(?:,|&|AND)\s*\d+[A-Z]?)*)"
)


def old_tenure(text: str | None, jurisdiction: str = "au-qld") -> list[dict]:
    """Every historic title reference, in order (a title named twice is two references; the caller de-duplicates by id):
    [{prefix, number, id}] with id ama://tenement/<jurisdiction>/minocc-old/<prefix>-<number>."""
    if not text:
        return []
    out = []
    for m in _TENURE.finditer(_norm(text)):
        prefix = m.group(1)
        for num in re.split(r"\s*(?:,|&|AND)\s*", m.group(2)):
            num = num.strip()
            if not num:
                continue
            out.append(
                {
                    "prefix": prefix,
                    "number": num,
                    "id": f"ama://tenement/{jurisdiction}/minocc-old/{prefix.lower()}-{num.lower()}",
                }
            )
    return out


def mining_field(text: str | None) -> str | None:
    """The whole text, trimmed, a trailing '.' removed, upper-cased; None when empty."""
    if text is None:
        return None
    s = text.strip().rstrip(".").strip().upper()
    return s or None


_URL = re.compile(r"^(?:https?://)?(?:www\.)?[A-Za-z0-9\-]+(?:\.[A-Za-z0-9\-]+)+(?:/\S*)?$")


def url(text: str | None) -> str | None:
    """A normalised URL (lower-case host, https:// when no scheme) or None. Links are recorded, never fetched."""
    if text is None:
        return None
    s = text.strip().rstrip(".")
    if not _URL.match(s):
        return None
    if "://" not in s:
        s = "https://" + s
    scheme, rest = s.split("://", 1)
    host, sep, path = rest.partition("/")
    return f"{scheme.lower()}://{host.lower()}{sep}{path}"


def text_join(chunks: list[str]) -> str:
    """Chunks of one (site, kind) in staged row order (`_ord`), joined by one space; whitespace collapsed."""
    return " ".join(" ".join(c for c in chunks if c is not None).split())
