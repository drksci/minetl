"""SSSOM crosswalks (SPEC-MODEL 5.2): the publisher's value to our term.

The files are TSV with a YAML header in `#` lines. The layout is read with the `csv` module: `sssom-py` needs a curie
map expansion and pandas for what is a lookup table here, so it is not used. The engine matches the publisher's value,
trimmed, against `subject_label` exactly (case kept).
"""

from __future__ import annotations

import csv
import functools
import pathlib
from typing import NamedTuple

import yaml

from .registry import CROSSWALK_DIR, Registry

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
    code: str | None  # None: the value names no term (`sssom:NoTermFound`): a stated non-value, not a drift
    predicate: str  # exact | close | broad | narrow | related | none
    confidence: float


class _Unmapped:
    def __repr__(self):
        return "UNMAPPED"

    def __bool__(self):
        return False


UNMAPPED = _Unmapped()


class Crosswalk:
    def __init__(self, stem: str, header: dict, rows: list[dict]):
        self.stem = stem
        self.header = header
        self.rows = rows
        self.by_label: dict[str, dict] = {}
        for r in rows:
            self.by_label.setdefault(r["subject_label"], r)


def _object(object_id: str) -> tuple[str | None, str | None]:
    if object_id == NO_TERM or not object_id:
        return None, None
    if not object_id.startswith("amaterm:"):
        raise ValueError(f"object_id {object_id!r}: not an amaterm: curie")
    vocab, _, code = object_id[len("amaterm:") :].partition("/")
    return vocab, code


@functools.lru_cache(maxsize=None)
def load(stem: str, root: str | None = None) -> Crosswalk:
    path = (pathlib.Path(root) if root else CROSSWALK_DIR) / f"{stem}.sssom.tsv"
    lines = path.read_text(encoding="utf-8").splitlines()
    head = [ln[2:] if ln.startswith("# ") else ln[1:] for ln in lines if ln.startswith("#")]
    body = [ln for ln in lines if not ln.startswith("#") and ln != ""]
    header = yaml.safe_load("\n".join(head)) or {}
    rd = csv.reader(body, delimiter="\t", quoting=csv.QUOTE_NONE)
    cols = next(rd)
    rows = [dict(zip(cols, r + [""] * (len(cols) - len(r)))) for r in rd]
    return Crosswalk(stem, header, rows)


def _code(reg: Registry, vocab: str, code: str) -> str:
    """The vocabulary's own spelling of a code (object ids are lower case)."""
    terms = reg.vocabulary(vocab).get("terms") or {}
    for k in terms:
        if str(k).lower() == code.lower():
            return str(k)
    return code.upper()


def lookup(stem: str, value, reg: Registry | None = None):
    """(vocabulary, code | None, predicate, confidence), or UNMAPPED when the value has no row."""
    if value is None:
        return UNMAPPED
    cw = load(stem)
    row = cw.by_label.get(str(value).strip())
    if row is None:
        return UNMAPPED
    vocab, code = _object(row["object_id"])
    conf = float(row["confidence"] or 1.0)
    if code is None:
        return Match(None, None, "none", conf)
    if reg is not None:
        code = _code(reg, vocab, code)
    else:
        from . import registry

        code = _code(registry.load(), vocab, code)
    return Match(vocab, code, PREDICATES.get(row["predicate_id"], "related"), conf)


def validate(reg: Registry) -> list[str]:
    """Every object term exists in its vocabulary (SPEC-MODEL 5.2)."""
    out = []
    for stem in reg.crosswalk_files():
        for r in load(stem).rows:
            vocab, code = _object(r["object_id"])
            if code is None:
                continue
            if not reg.has_vocabulary(vocab):
                out.append(f"{stem}: vocabulary {vocab!r} does not exist")
            elif not any(str(k).lower() == code.lower() for k in (reg.vocabulary(vocab).get("terms") or {})):
                out.append(f"{stem}: {r['object_id']} is not a term")
    return out


def drift(stem: str, values) -> dict[str, int]:
    """Values (with counts) that have no row: a crosswalk that no longer covers its column."""
    cw = load(stem)
    out: dict[str, int] = {}
    for v in values:
        if v is None or str(v).strip() == "":
            continue
        k = str(v).strip()
        if k not in cw.by_label:
            out[k] = out.get(k, 0) + 1
    return out
