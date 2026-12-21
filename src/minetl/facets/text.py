"""Name normalisation shared by every matching executor."""

from __future__ import annotations

import re
import unicodedata
from pathlib import Path
from typing import Any, cast

import yaml

_NON_ALNUM = re.compile(r"[^a-z0-9]+")
UNNAMED = re.compile(r"^unnamed\b")


def normalise(text: object) -> str:
    """Lower-case, accents removed, every run of other characters one space: `Mt. Morgan's` -> `mt morgan s`."""
    if text is None:
        return ""
    folded = unicodedata.normalize("NFKD", str(text)).encode("ascii", "ignore").decode().casefold()
    return _NON_ALNUM.sub(" ", folded).strip()


def load_stopwords(catalog_dir: Path, file: str, groups: list[str] | None = None) -> frozenset[str]:
    data = cast("dict[str, Any]", yaml.safe_load((catalog_dir / "minetl" / "lexicon" / file).read_text()))
    words = cast("dict[str, list[str]]", data["words"])
    chosen = groups or list(words)
    return frozenset(normalise(w) for g in chosen for w in words[g])


def stem(name: object, stop: frozenset[str], *, min_chars: int = 4) -> tuple[str, ...]:
    """The words of a site name that identify it, in order; empty when the name is unnamed or has none long enough."""
    norm = normalise(name)
    if not norm or UNNAMED.match(norm):
        return ()
    tokens = tuple(t for t in norm.split() if t not in stop and not t.isdigit())
    return tokens if any(len(t) >= min_chars for t in tokens) else ()


def has_phrase(haystack: str, phrase: str) -> bool:
    """Whole-word containment of an already normalised phrase."""
    return f" {phrase} " in f" {haystack} "


_AREA_SUFFIX = re.compile(r"\b(shire|regional|city|council|of|aboriginal|island)\b")


def area_name(text: object) -> str:
    """`Mareeba Shire` -> `mareeba`; `Tablelands Regional` -> `tablelands`."""
    return " ".join(_AREA_SUFFIX.sub(" ", normalise(text)).split())
