"""Document and tenure keys: `doc_ref_v1`, `tenure_ref_v1`, `biblio_type_v1` (rules.yaml)."""

from __future__ import annotations

import re

from .. import crosswalk

DOC_REF_V1 = 1
TENURE_REF_V1 = 1
BIBLIO_TYPE_V1 = 1


def doc_ref(text: str | None, jurisdiction: str = "au-qld") -> dict | None | str:
    """'BR <n>' -> system minocc-br; 'ERMS <n>' -> system erms; blank -> None (no relation); anything else ->
    'unhandled'. Returns {system, key, native_ref, id}."""
    if text is None or not text.strip():
        return None
    m = re.fullmatch(r"\s*(BR|ERMS)\s*0*(\d+)\s*", text.upper())
    if not m:
        return "unhandled"
    system = "minocc-br" if m.group(1) == "BR" else "erms"
    key = f"{m.group(1).lower()}{int(m.group(2))}"
    return {
        "system": system,
        "key": key,
        "native_ref": f"{m.group(1)} {int(m.group(2))}",
        "id": f"ama://doc/{jurisdiction}/{system}/{key}",
    }


def tenure_ref(text: str | None, jurisdiction: str = "au-qld") -> dict | None | str:
    """'^\\s*([A-Z]+)\\s*(\\d+)\\s*$' -> ama://tenement/<jurisdiction>/minocc/<prefix lower>-<number>; the prefix through
    the tenure_prefix crosswalk (tenure_type term or None); blank -> None; anything else -> 'unhandled'."""
    if text is None or not text.strip():
        return None
    m = re.fullmatch(r"\s*([A-Z]+)\s*(\d+)\s*", text.upper())
    if not m:
        return "unhandled"
    prefix, number = m.group(1), m.group(2)
    mm = crosswalk.lookup("au_qld_minocc_db.tenure_prefix", prefix)
    ttype = None if mm is crosswalk.UNMAPPED or mm.code is None else mm.code
    return {
        "prefix": prefix,
        "number": number,
        "tenure_type": ttype,
        "id": f"ama://tenement/{jurisdiction}/minocc/{prefix.lower()}-{number}",
    }


_TYPES = [
    ("THESIS", r"\bTHESIS\b|\bUNIVERSITY\b"),
    ("MAP", r"\bMAP\b|1\s*:\s*\d"),
    ("JOURNAL_ARTICLE", r"JOURNAL|PROCEEDINGS|BULLETIN OF|ECONOMIC GEOLOGY|AUSIMM|TRANSACTIONS"),
    (
        "SURVEY_PUBLICATION",
        r"GEOLOGICAL SURVEY|GEOLOGICAL RECORD|QUEENSLAND GOVERNMENT MINING|PUBLICATION|MEMOIR|RECORD\b|BMR|BUREAU OF MINERAL|GEOSCIENCE AUSTRALIA|REPORT \d|RECORDS?\s+\d{4}",
    ),
    ("GOVERNMENT_REPORT", r"ANNUAL REPORT|DEPARTMENT OF MINES|WARDEN|PARLIAMENT|LEGISLATIVE"),
    ("COMPANY_REPORT", r"COMPANY REPORT|\bCR\s*\d+|\bPTY\b|\bLTD\b|LIMITED|N\.L\."),
    ("BOOK", r"PRESS|PUBLISHERS?\b|BOOK"),
]


def biblio_type(citation_source: str | None) -> str:
    """First match on the upper-cased citation source (order of rules.yaml); else OTHER; no source: UNKNOWN."""
    if citation_source is None or not citation_source.strip():
        return "UNKNOWN"
    u = citation_source.upper()
    for code, pat in _TYPES:
        if re.search(pat, u):
            return code
    return "OTHER"
