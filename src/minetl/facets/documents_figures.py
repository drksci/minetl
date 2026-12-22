"""`rule:document_figures`: every page of a staged document tagged as a figure or not, procedurally, for any site.

The cheap half of reading plans, cheap enough to run over every document the documents stream stages; the model and
the expensive digitising run only on demand (the dossier's `plan_digitise`). For each page of each file, from its row
in `dossier/page_text` (the page rendered once and read by OCR, keyed by the file's SHA-256):

1. `figure_kind` (catalog/ontology/figure_kind.yaml) is decided by ordered rules (`facets/rules.py`), first on the
   publisher's own file name ("FIGURE 4: COMPOSITE CROSS SECTION"), then on the OCR text, then on the image measures;
2. `plan_feature` terms (catalog/ontology/plan_feature.yaml: a stated scale, grid coordinates, reduced levels, level
   labels, a north point...) are tagged by pattern on the same text.

Each row carries the rule that decided it (`kind_basis`), a confidence by that rule's standing, the content box as
fractions of the page (`crop`), and `needs_model` when no rule was sure, so the model is a tagged fallback and never
the first reader. Version 1 tags whole pages: a figure set into a text page is found as a text page with figure
words, not cut out on its own.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any, cast

import pyarrow as pa

from minetl.facets.executors import executor
from minetl.facets.ports import RunContext
from minetl.facets.rules import RuleSet

COLUMNS = ("site_id", "document_urn", "file_urn", "name", "page", "pages", "kind", "kind_basis", "confidence",
           "features", "scale_text", "ocr_chars", "ocr_text", "ink", "midtone", "colour", "crop", "needs_model",
           "engine")  # fmt: skip
STANDING = {"name_rule": 0.85, "ocr_rule": 0.7, "image_rule": 0.55, "default": 0.3}
SCALE = re.compile(r"(1\s*[:\"”]\s*[\d,]{2,})|(scale[^\n]{0,12}\d)|(\d+\s*(?:ft|feet|')\s*(?:=|to)\s*1)", re.I)


def _uses(p: Mapping[str, Any]) -> list[str]:
    return [str(p.get("files") or "files"), str(p.get("pages") or "pages")]


@executor("rule", "document_figures", uses=_uses)
def document_figures(ctx: RunContext, inputs: Mapping[str, pa.Table]) -> pa.Table:
    p = ctx.params
    kinds = RuleSet.model_validate(p["figure_kind"])
    features = cast("Mapping[str, str]", p["plan_feature"])
    read: dict[str, list[dict[str, Any]]] = {}
    for r in inputs[str(p.get("pages") or "pages")].to_pylist():
        if int(r["page"]) < 1:  # page_text's record of a file with no pages: nothing to tag
            continue
        read.setdefault(str(r["sha256"]), []).append(r)
    out: dict[str, list[Any]] = {c: [] for c in COLUMNS}
    for f in inputs[str(p.get("files") or "files")].to_pylist():
        n = int(f.get("pages") or 1)
        for pg in sorted(read.get(str(f.get("sha256")), []), key=lambda r: int(r["page"])):
            text = str(pg["text"] or "")
            ink, midtone, colour = float(pg["ink"]), float(pg["midtone"]), float(pg["colour"])
            facts = {
                "name": str(f.get("name") or ""),
                "single_page": "yes" if n == 1 else "no",
                "ocr": text,
                "wordy": "yes" if len(text) > 900 else "no",
                "photo": "yes" if midtone > 0.45 and ink < 0.6 else "no",
                "drawing": "yes" if ink < 0.12 and midtone < 0.2 else "no",
                "colour": "yes" if colour > 25 else "no",
                "text_lines": "yes" if int(pg["text_runs"]) >= 40 and ink < 0.15 else "no",
            }
            kind, basis = kinds.decide(facts)
            haystack = f"{facts['name']}\n{text}"
            tags = sorted(term for term, pattern in features.items() if re.search(pattern, haystack, re.I))
            scale = SCALE.search(haystack)
            confidence = STANDING.get(basis, 0.5)
            unsure = kind == "OTHER" or confidence < 0.5
            row = {"site_id": f.get("site_id"), "document_urn": f.get("document_urn"), "file_urn": f.get("file_urn"),
                   "name": f.get("name"), "page": pg["page"], "pages": n, "kind": kind, "kind_basis": basis,
                   "confidence": confidence, "features": tags, "scale_text": scale.group(0) if scale else None,
                   "ocr_chars": len(text), "ocr_text": text[:4000], "ink": ink, "midtone": midtone, "colour": colour,
                   "crop": pg["crop"], "needs_model": unsure, "engine": pg["engine"]}  # fmt: skip
            for c in COLUMNS:
                out[c].append(row[c])
    return pa.Table.from_pydict(out)
