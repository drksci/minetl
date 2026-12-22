"""The prints facets' executors (docs/minetl/PRINTS.md).

* `library:print_traces`: each eligible sheet's original vectorised once. The table accumulates, keyed by the
  original's SHA-256, page and vectoriser version, so nothing is traced twice.
* `rule:print_vectors`: one row a sheet: its vector, the preview and the facts and styles a model is asked about.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from typing import Any, cast

import pyarrow as pa

from minetl.core.errors import FacetFailedError
from minetl.facets.dossier import print_vectorise
from minetl.facets.dossier.print_recipe import load_recipe
from minetl.facets.executors import executor
from minetl.facets.ports import RunContext

ORIGINAL = "originals/sha256/{sha256}"
TRACE_COLUMNS = ("source_sha256", "page", "vectoriser_version", "vector_sha256", "vector_svg", "drawing_svg",
                 "preview_png", "width", "height", "note")  # fmt: skip
SHEET_COLUMNS = ("site_id", "sheet_id", "vector_sha256", "orientation", "preview_png", "title", "plan", "date",
                 "place", "commodity", "kind", "scale", "drawn", "credit", "styles", "style_version")  # fmt: skip


def _eligible(table: pa.Table) -> list[dict[str, Any]]:
    return [r for r in table.to_pylist() if r.get("eligible")]


def _trace_uses(p: Mapping[str, Any]) -> list[str]:
    return [str(p.get("sheets") or "sites")]


@executor("library", "print_traces", uses=_trace_uses)
def print_traces(ctx: RunContext, inputs: Mapping[str, pa.Table]) -> pa.Table:
    p = ctx.params
    if ctx.objects is None:
        raise FacetFailedError("print_traces reads originals: the runner gives it no object store")
    potrace = str(p.get("potrace") or "potrace")
    version = print_vectorise.VECTORISER_VERSION
    done: set[tuple[str, int]] = set()
    if ctx.prior is not None:
        rows = ctx.prior.select(["source_sha256", "page", "vectoriser_version"]).to_pylist()
        done = {(r["source_sha256"], r["page"]) for r in rows if r["vectoriser_version"] == version}
    out: dict[str, list[Any]] = {c: [] for c in TRACE_COLUMNS}
    for sheet in _eligible(inputs[str(p.get("sheets") or "sites")]):
        sha, page = str(sheet["source_sha256"]), int(sheet.get("page") or 1)
        if (sha, page) in done:
            continue
        done.add((sha, page))
        print_vectorise.find_potrace(potrace)  # a missing tracer fails the facet, not one sheet
        data = ctx.objects.get(str(p.get("path") or ORIGINAL).format(sha256=sha))
        if data is None:
            continue
        row: dict[str, Any] = dict.fromkeys(TRACE_COLUMNS)
        row |= {"source_sha256": sha, "page": page, "vectoriser_version": version}
        try:
            got = print_vectorise.vectorise(data, page, potrace=potrace)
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
    return [str(p[k]) for k in ("sheets", "traces", "registry", "recipe", "styles")]


def _plain(value: Any) -> str | None:
    if isinstance(value, list):
        return ", ".join(str(v) for v in cast("list[Any]", value)) or None
    return None if value is None else str(value)


@executor("rule", "print_vectors", uses=_vector_uses)
def print_vectors(ctx: RunContext, inputs: Mapping[str, pa.Table]) -> pa.Table:
    p = ctx.params
    recipe = load_recipe(inputs[str(p["recipe"])], inputs[str(p["styles"])])
    styles = json.dumps(recipe.asked(), sort_keys=True, ensure_ascii=False)
    traces = {
        (r["source_sha256"], r["page"]): r
        for r in inputs[str(p["traces"])].to_pylist()
        if r["vector_sha256"] is not None and r["vectoriser_version"] == print_vectorise.VECTORISER_VERSION
    }
    sheets = _eligible(inputs[str(p["sheets"])])
    wanted = {str(s["site_id"]) for s in sheets}
    registry = {
        str(r["site_id"]): r for r in inputs[str(p["registry"])].to_pylist() if str(r["site_id"]) in wanted
    }
    from_site = cast("Mapping[str, str]", p.get("site_facts") or {})  # sheet fact -> registry column
    out: dict[str, list[Any]] = {c: [] for c in SHEET_COLUMNS}
    for sheet in sheets:
        trace = traces.get((sheet["source_sha256"], int(sheet.get("page") or 1)))
        if trace is None:
            continue
        site = registry.get(str(sheet["site_id"]), {})
        row: dict[str, Any] = {c: sheet.get(c) for c in SHEET_COLUMNS}
        row |= {fact: _plain(site.get(column)) for fact, column in from_site.items()}
        row |= {
            "vector_sha256": trace["vector_sha256"],
            "orientation": "landscape" if trace["width"] >= trace["height"] else "portrait",
            "preview_png": trace["preview_png"],
            "styles": styles,
            "style_version": recipe.style_version,
        }
        for c in SHEET_COLUMNS:
            out[c].append(row[c])
    return pa.Table.from_pydict(out)
