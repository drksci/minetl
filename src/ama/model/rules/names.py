"""Names: `name_key_v1`, `name_fold_v1`, `party_kind_v1` (rules.yaml)."""

from __future__ import annotations

import hashlib
import re
import unicodedata

NAME_KEY_V1 = 1
NAME_FOLD_V1 = 1
PARTY_KIND_V1 = 1

_ORG = re.compile(
    r"\b(PTY|LTD|LIMITED|CORP|CORPORATION|N\.?L\.?|INC|COMPANY|CO\.?|MINING|MINES|MINERALS?|RESOURCES|SYNDICATE|GROUP|TRUST|HOLDINGS|AUSTRALIA|AUSTRALIAN|ENTERPRISES|EXPLORATION|METALS|GOLD|COPPER|ENERGY|INVESTMENTS|DEVELOPMENTS?|INDUSTRIES|PARTNERS|ASSOCIATES|SERVICES|QUARRIES|QUARRY|CEMENT|COAL|JV|J/V|VENTURE|BHP|CRA|WMC|MIM)\b"
)
_GOV = re.compile(r"\b(STATE|COUNCIL|DEPARTMENT|SHIRE|QUEENSLAND GOVERNMENT|COMMONWEALTH)\b")


def name_key(name: str) -> str:
    """NFKD, drop combining marks, casefold, runs outside [a-z0-9] to '-', trimmed; at most 64 characters (a longer key
    is cut to 55 and suffixed '-' and the first 8 hex of sha256 of the whole key)."""
    s = unicodedata.normalize("NFKD", name or "")
    s = "".join(c for c in s if not unicodedata.combining(c)).casefold()
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")
    if len(s) > 64:
        s = s[:55].rstrip("-") + "-" + hashlib.sha256(s.encode()).hexdigest()[:8]
    return s


def name_fold(name: str) -> str:
    """NFKC, casefold, NFKD without combining marks, punctuation (category P*) to a space, whitespace collapsed."""
    s = unicodedata.normalize("NFKC", name or "").casefold()
    s = "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c))
    s = "".join(" " if unicodedata.category(c).startswith("P") else c for c in s)
    return " ".join(s.split())


def party_kind(name: str | None) -> str:
    """ORGANISATION, GOVERNMENT or PERSON by the word lists of rules.yaml; no name: UNKNOWN. Organisation words are
    tested first, as the rule is written: 'STATE COAL CO' is an organisation."""
    if not name or not name.strip():
        return "UNKNOWN"
    u = " ".join(name.upper().split())
    if _ORG.search(u):
        return "ORGANISATION"
    if _GOV.search(u):
        return "GOVERNMENT"
    return "PERSON"
