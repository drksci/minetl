"""SSSOM crosswalks and ontology vocabularies: the publisher's value to our term (ported from AMA's `model/crosswalk`).

A crosswalk is a TSV with a YAML header in `#` lines. The publisher's value, trimmed, is matched against
`subject_label` exactly (case kept). A vocabulary is `catalog/ontology/<name>.yaml`; its `terms` keys are the codes.
Both are read from the catalogue folder passed in, never from a global.
"""

from __future__ import annotations

# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportUnknownParameterType=false, reportUnknownLambdaType=false, reportMissingTypeStubs=false
# (pyarrow ships partial types)
import csv
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, NamedTuple, cast

import yaml

_Loader: Any = getattr(yaml, "CSafeLoader", yaml.SafeLoader)

PREDICATES = {
    "skos:exactMatch": "exact",
    "skos:closeMatch": "close",
    "skos:broadMatch": "broad",
    "skos:narrowMatch": "narrow",
    "skos:relatedMatch": "related",
}
NO_TERM = "sssom:NoTermFound"


class Match(NamedTuple):
    vocabulary: str | None
    code: str | None  # None: the value names no term (`sssom:NoTermFound`), a stated non-value
    predicate: str  # exact | close | broad | narrow | related | none
    confidence: float


@dataclass
class Vocabulary:
    name: str
    codes: dict[str, str] = field(default_factory=lambda: {})  # lower-case code -> the vocabulary's own spelling
    names: dict[str, str] = field(default_factory=lambda: {})  # upper-case name or alias -> code

    def code(self, text: str) -> str | None:
        return self.codes.get(text.strip().lower())

    def by_name(self, text: str) -> str | None:
        key = text.strip().upper()
        return self.names.get(key) or self.codes.get(key.lower())


def load_vocabulary(catalog_dir: Path, name: str) -> Vocabulary:
    data = cast("dict[str, Any]", yaml.load((catalog_dir / "ontology" / f"{name}.yaml").read_text(), Loader=_Loader))
    terms = cast("dict[Any, Any]", data.get("terms") or {})
    vocab = Vocabulary(name)
    for raw_code, body in terms.items():
        code = str(raw_code)
        vocab.codes[code.lower()] = code
        if isinstance(body, dict):
            term = cast("dict[str, Any]", body)
            for label in [term.get("name"), term.get("label"), *cast("list[Any]", term.get("aliases") or [])]:
                if label:
                    vocab.names.setdefault(str(label).strip().upper(), code)
    return vocab


class Crosswalk:
    def __init__(self, stem: str, rows: list[dict[str, str]]) -> None:
        self.stem = stem
        self.by_label: dict[str, dict[str, str]] = {}
        for r in rows:
            self.by_label.setdefault(r["subject_label"], r)

    def lookup(self, value: object, vocabularies: Vocabularies) -> Match | None:
        """The match of `value`, or None when it has no row (drift: the caller counts it)."""
        if value is None:
            return None
        row = self.by_label.get(str(value).strip())
        if row is None:
            return None
        object_id = row["object_id"]
        confidence = float(row["confidence"] or 1.0)
        if object_id in ("", NO_TERM):
            return Match(None, None, "none", confidence)
        if not object_id.startswith("amaterm:"):
            raise ValueError(f"{self.stem}: object_id {object_id!r} is not an amaterm: curie")
        vocab, _, code = object_id[len("amaterm:") :].partition("/")
        own = vocabularies.get(vocab).code(code)
        return Match(
            vocab, own if own is not None else None, PREDICATES.get(row["predicate_id"], "related"), confidence
        )


def load_crosswalk(catalog_dir: Path, stem: str) -> Crosswalk:
    lines = (catalog_dir / "crosswalks" / f"{stem}.sssom.tsv").read_text(encoding="utf-8").splitlines()
    body = [ln for ln in lines if ln and not ln.startswith("#")]
    reader = csv.reader(body, delimiter="\t", quoting=csv.QUOTE_NONE)
    cols = next(reader)
    return Crosswalk(stem, [dict(zip(cols, r + [""] * (len(cols) - len(r)), strict=False)) for r in reader])


class Vocabularies:
    """Lazy, cached loaders for one catalogue folder."""

    def __init__(self, catalog_dir: Path) -> None:
        self.catalog_dir = catalog_dir
        self._vocab: dict[str, Vocabulary] = {}
        self._cross: dict[str, Crosswalk] = {}

    def get(self, name: str) -> Vocabulary:
        if name not in self._vocab:
            self._vocab[name] = load_vocabulary(self.catalog_dir, name)
        return self._vocab[name]

    def crosswalk(self, stem: str) -> Crosswalk:
        if stem not in self._cross:
            self._cross[stem] = load_crosswalk(self.catalog_dir, stem)
        return self._cross[stem]
