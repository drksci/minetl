"""What we may not say in our own words: that a mine is open, safe or accessible (spec "No judgement of access or
safety"). The names of types of working and of equipment are not such a claim."""

from __future__ import annotations

import re

# how a sentence that only reports the publisher begins; taken from a person alone
PUBLISHER_RECORDS = "The publisher records "

_CLAIM = re.compile(
    r"\b("
    r"re-?open(s|ed|ing)?|open(s|ed|ly|ness)?"
    r"|(un)?safe(r|st|ly|ty)?"
    r"|(in)?access(es|ed|ing|ible|ibility)?"
    r"|(hazard|risk|danger)[ -]free|harmless"
    r"|visit(s|able|ors?)?|enterable|(can|may) (be )?enter(ed)?"
    r")\b",
    re.IGNORECASE,
)
_TERMS = re.compile(r"\b(open[ -](pit|cut|cast|stope)s?|safety fuses?|access (shaft|adit|decline)s?)\b", re.IGNORECASE)


def claims(text: str, *, by_person: bool = False) -> bool:
    """Whether `text` says or implies it. `_` is read as a space, so that a name is read as its words."""
    if by_person and text.startswith(PUBLISHER_RECORDS):
        return False
    return _CLAIM.search(_TERMS.sub("", text.replace("_", " "))) is not None
