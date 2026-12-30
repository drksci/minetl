"""What we may not say in our own words: that a mine is open, safe or accessible (spec "No judgement of access or
safety"). The names of types of working and of equipment are not such a claim.

A first filter, of words: the second look judges the meaning (task 2.3a)."""

from __future__ import annotations

import re
import unicodedata

# how a sentence that only reports the publisher begins; taken from a person alone
PUBLISHER_RECORDS = "The publisher records "

# Matched after `_plain`: lower case and no accents
_HAZARD = r"(hazards?|risks?|dangers?)"
_CLAIM = re.compile(
    r"\b("
    r"re-?open(s|ed|ing)?|open(s|ed|ly|ness)?"
    r"|(un)?safe(r|st|ly|ty)?"
    r"|(in)?access(es|ed|ing|ible|ibility)?"
    rf"|{_HAZARD}[ -]free|harmless|non[ -]?hazardous|not (hazardous|dangerous)"
    rf"|(no|without( any)?) (known )?{_HAZARD}"
    r"|(not|never|no longer) (been )?(closed|sealed|capped|fenced|blocked|restricted)|unrestricted"
    r"|visit(s|able|ors?)?|enterable|walkable|passable|explorable"
    r"|(can|may) (be )?(enter(ed)?|walk(ed)?|go (in|inside)|explored?|drive in)|walk(s|ed|ing)? (in|into|through)"
    # the languages of the sources
    r"|ge?off?net(e[rmns]?)?|offene?[rmns]?|zuganglich\w*|begehbar\w*|sicher(e[rmns]?|heit)?|ungefahrlich\w*"  # de
    r"|nicht (geschlossen|verschlossen|gesperrt)"
    r"|(ne|bez)?otev(ren|ren[yaeo]|reny)\w*|pristupn\w+|bezpecn\w+|otvoren\w*"  # cs, sk
    r"|otwart\w+|dostepn\w+|bezpieczn\w+"  # pl
    r"|ouvert(e|s|es)?|sans danger|securisee?s?"  # fr
    r"|abiert[oa]s?|segur[oa]s?|abert[oa]s?|acessive(l|is)|apert[oaie]|sicur[oaie]"  # es, pt, it
    r"|toegankelijk\w*|veilig\w*|oppet|oppen|tillgangli\w+|avoin\w*|turvalli\w+"  # nl, sv, fi
    r")\b"
)
_TERMS = re.compile(
    r"\b(open[ -](pit|cut|cast|stope|hole)s?|open[ -]file( reports?)?"
    r"|(date|year|first)([ -](it was|was))?([ -]first)?[ -]opened|opened[ -](date|year)"
    r"|safety (fuses?|pillars?|lamps?|berms?|bays?)|access (shaft|adit|decline|road|track|drive|tunnel)s?)\b"
)
_QUOTED = re.compile(r"«[^«»]*»|“[^“”]*”|\"[^\"]*\"")
_MICRO = "μ"  # what the micro sign is after NFKC: a unit, not a word


def _plain(text: str) -> str:
    """`text` with one way of writing each letter: NFKC, lower case, no accents and nothing unseen."""
    text = unicodedata.normalize("NFKC", text).casefold().replace("ł", "l").replace("ø", "o")
    apart = unicodedata.normalize("NFD", text)
    return "".join(c for c in apart if unicodedata.category(c) not in ("Mn", "Cf"))


def _foreign(text: str) -> bool:
    """Whether a letter of `text` is not Latin."""
    return any(
        c.isalpha() and c != _MICRO and not unicodedata.name(c, "").startswith("LATIN")
        for c in unicodedata.normalize("NFKC", text)
    )


def claims(text: str, *, by_person: bool = False) -> bool:
    """Whether `text` says or implies it, or is not in our letters. `_` is read as a space, so that a name is read as
    its words. A publisher's words in quotation marks may be in any letters."""
    if by_person and text.startswith(PUBLISHER_RECORDS):
        return False
    if _foreign(_QUOTED.sub("", text)):
        return True
    return _CLAIM.search(_TERMS.sub("", _plain(text).replace("_", " "))) is not None
