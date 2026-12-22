"""The prints facets' executors (docs/minetl/PRINTS.md).

* `library:print_traces`: each eligible sheet's original vectorised once. The table accumulates, keyed by the
  original's SHA-256, page, crop and vectoriser version, so nothing is traced twice.
* `rule:print_vectors`: one row a sheet: its vector, the preview and the facts and styles a model is asked about.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from typing import Any

import pyarrow as pa

from minetl.core.errors import FacetFailedError
from minetl.facets.dossier import print_vectorise
from minetl.facets.dossier.print_recipe import load_recipe
from minetl.facets.executors import executor
from minetl.facets.ports import RunContext

ORIGINAL = "originals/sha256/{sha256}"
TRACE_COLUMNS = ("source_sha256", "page", "crop", "vectoriser_version", "vector_sha256", "vector_svg", "drawing_svg",
                 "preview_png", "width", "height", "note")  # fmt: skip
SHEET_COLUMNS = ("site_id", "sheet_id", "vector_sha256", "orientation", "preview_png", "title", "plan", "date",
                 "place", "commodity", "kind", "scale", "drawn", "credit", "labels", "styles", "style_version")  # fmt: skip


def _eligible(table: pa.Table) -> list[dict[str, Any]]:
    return [r for r in table.to_pylist() if r.get("eligible")]


def _key(sheet: Mapping[str, Any]) -> tuple[str, int, str]:
    """What one trace is a function of: the original, the page and the crop."""
    crop = sheet.get("crop")
    if isinstance(crop, str):
        text = crop
    else:
        text = json.dumps([round(float(v), 5) for v in crop]) if crop else ""
    return str(sheet["source_sha256"]), int(sheet.get("page") or 1), text


def _trace_uses(p: Mapping[str, Any]) -> list[str]:
    return [str(p.get("sheets") or "sites")]


@executor("library", "print_traces", uses=_trace_uses)
def print_traces(ctx: RunContext, inputs: Mapping[str, pa.Table]) -> pa.Table:
    p = ctx.params
    if ctx.objects is None:
        raise FacetFailedError("print_traces reads originals: the runner gives it no object store")
    potrace = str(p.get("potrace") or "potrace")
    version = print_vectorise.VECTORISER_VERSION
    done: set[tuple[str, int, str]] = set()
    if ctx.prior is not None:
        rows = ctx.prior.select(["source_sha256", "page", "crop", "vectoriser_version"]).to_pylist()
        done = {_key(r) for r in rows if r["vectoriser_version"] == version}
    out: dict[str, list[Any]] = {c: [] for c in TRACE_COLUMNS}
    for sheet in _eligible(inputs[str(p.get("sheets") or "sites")]):
        sha, page, crop = key = _key(sheet)
        if key in done:
            continue
        done.add(key)
        print_vectorise.find_potrace(potrace)  # a missing tracer fails the facet, not one sheet
        data = ctx.objects.get(str(p.get("path") or ORIGINAL).format(sha256=sha))
        if data is None:
            continue
        row: dict[str, Any] = dict.fromkeys(TRACE_COLUMNS)
        row |= {"source_sha256": sha, "page": page, "crop": crop, "vectoriser_version": version}
        try:
            got = print_vectorise.vectorise(data, page, crop=sheet.get("crop"), potrace=potrace)
        except FacetFailedError as exc:  # this sheet has nothing to trace: recorded with why, not tried again
            row["note"] = str(exc)
        else:
            body = got.svg.encode()
            row |= {"vector_sha256": hashlib.sha256(body).hexdigest(), "vector_svg": body,
                    "drawing_svg": got.drawing.encode(), "preview_png": got.preview, "width": got.width,
                    "height": got.height}  # fmt: skip
        for c in TRACE_COLUMNS:
            out[c].append(row[c])
    return pa.Table.from_pydict(out)


def _vector_uses(p: Mapping[str, Any]) -> list[str]:
    return [str(p[k]) for k in ("sheets", "traces", "recipe", "styles")]


@executor("rule", "print_vectors", uses=_vector_uses)
def print_vectors(ctx: RunContext, inputs: Mapping[str, pa.Table]) -> pa.Table:
    p = ctx.params
    recipe = load_recipe(inputs[str(p["recipe"])], inputs[str(p["styles"])])
    styles = json.dumps(recipe.asked(), sort_keys=True, ensure_ascii=False)
    traces = {
        _key(r): r
        for r in inputs[str(p["traces"])].to_pylist()
        if r["vector_sha256"] is not None and r["vectoriser_version"] == print_vectorise.VECTORISER_VERSION
    }
    out: dict[str, list[Any]] = {c: [] for c in SHEET_COLUMNS}
    for sheet in _eligible(inputs[str(p["sheets"])]):
        trace = traces.get(_key(sheet))
        if trace is None:
            continue
        row: dict[str, Any] = {c: sheet.get(c) for c in SHEET_COLUMNS}
        row |= {
            "vector_sha256": trace["vector_sha256"],
            "orientation": "landscape" if trace["width"] >= trace["height"] else "portrait",
            "preview_png": trace["preview_png"],
            "labels": "[]",  # the numbered lettering boxes drawn on the preview: none until the vectoriser gives them
            "styles": styles,
            "style_version": recipe.style_version,
        }
        for c in SHEET_COLUMNS:
            out[c].append(row[c])
    return pa.Table.from_pydict(out)
