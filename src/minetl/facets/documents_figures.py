"""`rule:document_figures`: every page of a staged document tagged as a figure or not, procedurally, for any site.

The cheap half of reading plans, cheap enough to run over every document the documents stream stages; the model and
the expensive digitising run only on demand (the dossier's `plan_digitise`). For each page of each file:

1. the page is rendered (`dossier/pages.py`, PDF or multi-page TIFF or image) at `max_px`;
2. its text is read by OCR (RapidOCR over ONNX Runtime, a maintained open model, when installed; otherwise no OCR and
   the row says so in `engine`);
3. image measures are taken (ink share, mid-tone share, colourfulness, the content box);
4. `figure_kind` (catalog/ontology/figure_kind.yaml) is decided by ordered rules (`facets/rules.py`), first on the
   publisher's own file name ("FIGURE 4: COMPOSITE CROSS SECTION"), then on the OCR text, then on the image measures;
5. `plan_feature` terms (catalog/ontology/plan_feature.yaml: a stated scale, grid coordinates, reduced levels, level
   labels, a north point...) are tagged by pattern on the same text.

Each row carries the rule that decided it (`kind_basis`), a confidence by that rule's standing, the content box as
fractions of the page (`crop`), and `needs_model` when no rule was sure, so the model is a tagged fallback and never
the first reader. Version 1 tags whole pages: a figure set into a text page is found as a text page with figure
words, not cut out on its own.
"""

from __future__ import annotations

import io
import re
from collections.abc import Mapping, Sequence
from typing import Any, cast

import numpy as np
import pyarrow as pa
from PIL import Image

from minetl.facets.executors import executor
from minetl.facets.ports import RunContext
from minetl.facets.rules import RuleSet

COLUMNS = ("site_id", "document_urn", "file_urn", "name", "page", "pages", "kind", "kind_basis", "confidence",
           "features", "scale_text", "ocr_chars", "ocr_text", "ink", "midtone", "colour", "crop", "needs_model",
           "engine")  # fmt: skip
STANDING = {"name_rule": 0.85, "ocr_rule": 0.7, "image_rule": 0.55, "default": 0.3}
SCALE = re.compile(r"(1\s*[:\"”]\s*[\d,]{2,})|(scale[^\n]{0,12}\d)|(\d+\s*(?:ft|feet|')\s*(?:=|to)\s*1)", re.I)


def _uses(p: Mapping[str, Any]) -> list[str]:
    return [str(p.get("files") or "files")]


_ocr: Any = None


def _ocr_engine() -> Any:
    global _ocr
    if _ocr is None:
        try:
            from rapidocr_onnxruntime import RapidOCR  # pyright: ignore[reportMissingImports, reportMissingTypeStubs]

            engine: Any = RapidOCR()
            _ocr = engine
        except ImportError:
            _ocr = False
    return _ocr


def _measures(png: bytes) -> dict[str, Any]:
    with Image.open(io.BytesIO(png)) as im:
        rgb = np.asarray(im.convert("RGB"), dtype=np.float32)
    grey = rgb.mean(axis=2)
    ink = grey < 128
    rg, yb = rgb[..., 0] - rgb[..., 1], (rgb[..., 0] + rgb[..., 1]) / 2 - rgb[..., 2]
    colour = float(np.sqrt(rg.std() ** 2 + yb.std() ** 2) + 0.3 * np.sqrt(rg.mean() ** 2 + yb.mean() ** 2))
    h, w = grey.shape
    # lines of type: the row profile of a text page alternates between inked and blank rows many times, evenly
    inked = (grey < 160).mean(axis=1) > 0.01
    runs = int(np.count_nonzero(inked[1:] != inked[:-1]))
    rows, cols = np.where(grey < 200)
    if len(rows):
        crop = [float(cols.min() / w), float(rows.min() / h), float((cols.max() + 1) / w), float((rows.max() + 1) / h)]
    else:
        crop = [0.0, 0.0, 1.0, 1.0]
    return {
        "ink": float(ink.mean()),
        "text_runs": runs,
        "midtone": float(((grey > 60) & (grey < 200)).mean()),
        "colour": colour,
        "crop": [round(v, 4) for v in crop],
    }


def _text(png: bytes) -> tuple[str, str]:
    engine: Any = _ocr_engine()
    if not engine:
        return "", "none"
    result, _ = engine(png)
    found = cast("list[Sequence[Any]]", result or [])
    lines = [str(r[1]) for r in found if float(r[2]) >= 0.5]
    return "\n".join(lines), "rapidocr"


@executor("rule", "document_figures", uses=_uses)
def document_figures(ctx: RunContext, inputs: Mapping[str, pa.Table]) -> pa.Table:
    from minetl.facets.dossier.pages import render_pages

    p = ctx.params
    kinds = RuleSet.model_validate(p["figure_kind"])
    features = cast("Mapping[str, str]", p["plan_feature"])
    max_px = int(cast("int", p.get("max_px") or 1400))
    max_pages = int(cast("int", p.get("max_pages") or 60))
    path_of = str(p.get("path") or "originals/sha256/{sha256}")
    out: dict[str, list[Any]] = {c: [] for c in COLUMNS}
    if ctx.objects is None:
        raise ValueError("document_figures reads originals: the runner gives it no object store")
    for f in inputs[str(p.get("files") or "files")].to_pylist():
        data = ctx.objects.get(path_of.format(**f))
        if data is None:
            continue
        n = int(f.get("pages") or 1)
        for page in render_pages(data, list(range(1, min(n, max_pages) + 1)), max_px=max_px):
            m = _measures(page.png)
            text, engine = _text(page.png)
            facts = {
                "name": str(f.get("name") or ""),
                "single_page": "yes" if n == 1 else "no",
                "ocr": text,
                "wordy": "yes" if len(text) > 900 else "no",
                "photo": "yes" if m["midtone"] > 0.45 and m["ink"] < 0.6 else "no",
                "drawing": "yes" if m["ink"] < 0.12 and m["midtone"] < 0.2 else "no",
                "colour": "yes" if m["colour"] > 25 else "no",
                "text_lines": "yes" if m["text_runs"] >= 40 and m["ink"] < 0.15 else "no",
            }
            kind, basis = kinds.decide(facts)
            haystack = f"{facts['name']}\n{text}"
            tags = sorted(term for term, pattern in features.items() if re.search(pattern, haystack, re.I))
            scale = SCALE.search(haystack)
            confidence = STANDING.get(basis, 0.5)
            row = {"site_id": f.get("site_id"), "document_urn": f.get("document_urn"), "file_urn": f.get("file_urn"),
                   "name": f.get("name"), "page": page.page, "pages": n, "kind": kind, "kind_basis": basis,
                   "confidence": confidence, "features": tags, "scale_text": scale.group(0) if scale else None,
                   "ocr_chars": len(text), "ocr_text": text[:4000], "ink": round(m["ink"], 4),
                   "midtone": round(m["midtone"], 4), "colour": round(m["colour"], 2), "crop": m["crop"],
                   "needs_model": kind == "OTHER" or confidence < 0.5, "engine": engine}  # fmt: skip
            for c in COLUMNS:
                out[c].append(row[c])
    return pa.Table.from_pydict(out)
